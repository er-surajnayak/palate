"""Unit tests for the menu ingestion pipeline with mocked Gemini responses."""

from decimal import Decimal
from pathlib import Path
from PIL import Image
import pytest

from backend.app.providers.gemini_client import PageExtractionOutput
from backend.app.schemas.extraction import PageExtractionResult
from backend.app.schemas.menu import (
    AmbiguityFlag,
    AmbiguityType,
    DietaryType,
    FieldProvenance,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    SourceReference,
)
from backend.app.services.ingestion.cache import ExtractionCache
from backend.app.services.ingestion.image_validator import (
    ImageValidationError,
    validate_menu_image,
)
from backend.app.services.ingestion.pipeline import MenuIngestionPipeline


class MockMenuExtractor:
    """Mock multimodal extractor that avoids real Gemini API calls."""

    model_name = "mock-gemini-2.5-flash"

    def __init__(
        self,
        responses_by_page: dict[int, PageExtractionResult],
        prompt_version: str = "v2",
        fail_pages: set[int] | None = None,
    ) -> None:
        self.responses_by_page = responses_by_page
        self.prompt_version = prompt_version
        self.fail_pages = fail_pages or set()
        self.calls: list[int] = []

    def extract_page(
        self,
        image_path: Path,
        page_number: int,
        mime_type: str,
    ) -> PageExtractionOutput:
        self.calls.append(page_number)
        if page_number in self.fail_pages:
            raise RuntimeError(f"Simulated failure on page {page_number}")
        return PageExtractionOutput(
            result=self.responses_by_page[page_number],
            attempts=1,
            input_tokens=100,
            output_tokens=50,
            total_tokens=150,
        )


def _create_dummy_image(path: Path, color: str = "white") -> Path:
    img = Image.new("RGB", (100, 100), color=color)
    img.save(path, format="JPEG")
    return path


def test_image_validation_errors(tmp_path: Path) -> None:
    """Validate format, missing, empty, and corrupt image checks."""
    missing = tmp_path / "missing.jpg"
    with pytest.raises(ImageValidationError, match="not found"):
        validate_menu_image(missing)

    txt = tmp_path / "notes.txt"
    txt.write_text("not an image", encoding="utf-8")
    with pytest.raises(ImageValidationError, match="Unsupported image format"):
        validate_menu_image(txt)

    corrupt = tmp_path / "corrupt.jpg"
    corrupt.write_bytes(b"not-a-real-jpeg")
    with pytest.raises(ImageValidationError, match="Corrupt or unreadable"):
        validate_menu_image(corrupt)


def test_pipeline_merges_caches_and_preserves_remapped_ambiguity_ids(tmp_path: Path) -> None:
    """Run full pipeline with mocked extractor, verify caching, ID remapping, and prompt invalidation."""
    img1 = _create_dummy_image(tmp_path / "menu_1.jpg", color="white")
    img2 = _create_dummy_image(tmp_path / "menu_2.jpg", color="blue")

    page1 = PageExtractionResult(
        page_number=1,
        image_filename="menu_1.jpg",
        detected_currency="INR",
        categories=[
            MenuCategory(
                category_id="cat_starters",
                original_name="Starters",
                normalised_name="Starters",
                source=SourceReference(image_filename="menu_1.jpg", page_number=1),
                items=[
                    MenuItem(
                        item_id="hot_wings",
                        original_name="Hot Wings",
                        normalised_name="Hot Wings",
                        base_price=Decimal("149.00"),
                        dietary_type=DietaryType.NON_VEG,
                        source=SourceReference(image_filename="menu_1.jpg", page_number=1),
                        field_provenance={
                            "base_price": FieldProvenance(
                                source=SourceReference(image_filename="menu_1.jpg", page_number=1)
                            )
                        },
                    )
                ],
            )
        ],
    )

    # Page 2 has a colliding item_id AND an ambiguity referencing that colliding item_id
    page2 = PageExtractionResult(
        page_number=2,
        image_filename="menu_2.jpg",
        detected_currency="INR",
        categories=[
            MenuCategory(
                category_id="cat_starters",
                original_name="Starters",
                normalised_name="Starters",
                items=[
                    MenuItem(
                        item_id="hot_wings",
                        original_name="Hot Wing",
                        normalised_name="Hot Wing",
                        base_price=Decimal("159.00"),
                        dietary_type=DietaryType.NON_VEG,
                        source=SourceReference(image_filename="menu_2.jpg", page_number=2),
                    ),
                    MenuItem(
                        item_id="mystery_item",
                        original_name="Chef Special",
                        normalised_name="Chef Special",
                        base_price=None,
                        source=SourceReference(image_filename="menu_2.jpg", page_number=2),
                    ),
                ],
            )
        ],
        ambiguities=[
            AmbiguityFlag(
                flag_id="blur_wings",
                item_id="hot_wings",
                field_path="original_name",
                issue_type=AmbiguityType.UNCLEAR_TEXT,
                description="Slightly smudged text",
                source=SourceReference(image_filename="menu_2.jpg", page_number=2),
            )
        ],
    )

    extractor = MockMenuExtractor({1: page1, 2: page2})
    cache = ExtractionCache(tmp_path / "cache")
    pipeline = MenuIngestionPipeline(extractor=extractor, cache=cache)
    output_dir = tmp_path / "out"

    menu, report = pipeline.run(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        image_paths=[img1, img2],
        output_dir=output_dir,
    )

    assert extractor.calls == [1, 2]
    assert menu.review_status == MenuReviewStatus.DRAFT
    assert menu.extraction_complete is True
    assert report.api_calls == 2
    assert report.total_tokens == 300
    assert report.total_items == 3

    # Verify ambiguity item_id was remapped from 'hot_wings' to 'hot_wings_p2'
    blur_flag = next(f for f in menu.ambiguities if f.flag_id == "blur_wings")
    assert blur_flag.item_id == "hot_wings_p2"

    # Re-run with reordered/renamed image -> cache hit should rebind nested sources!
    reordered = tmp_path / "reordered_1.jpg"
    reordered.write_bytes(img1.read_bytes())
    extractor.calls.clear()
    menu_reordered, report_cached = pipeline.run(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        image_paths=[img2, reordered],
        output_dir=output_dir,
    )
    assert extractor.calls == []
    assert report_cached.cache_hits == 2
    rebound_item = next(i for i in menu_reordered.all_items() if i.original_name == "Hot Wings")
    assert rebound_item.source.page_number == 2
    assert rebound_item.source.image_filename == "reordered_1.jpg"
    assert rebound_item.field_provenance["base_price"].source.page_number == 2

    # Prompt version change should invalidate cache
    extractor_v3 = MockMenuExtractor({1: page1, 2: page2}, prompt_version="v3")
    pipeline_v3 = MenuIngestionPipeline(extractor=extractor_v3, cache=cache)
    _, report_v3 = pipeline_v3.run(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        image_paths=[img1, img2],
        output_dir=output_dir,
    )
    assert extractor_v3.calls == [1, 2]
    assert report_v3.cache_hits == 0


def test_failed_page_marks_extraction_incomplete(tmp_path: Path) -> None:
    img1 = _create_dummy_image(tmp_path / "p1.jpg", color="white")
    img2 = _create_dummy_image(tmp_path / "p2.jpg", color="red")

    page1 = PageExtractionResult(page_number=1, image_filename="p1.jpg")
    extractor = MockMenuExtractor({1: page1}, fail_pages={2})
    pipeline = MenuIngestionPipeline(extractor=extractor)

    menu, report = pipeline.run(
        restaurant_id="r1",
        restaurant_name="Test",
        image_paths=[img1, img2],
        output_dir=tmp_path / "out",
    )
    assert report.pages_failed == 1
    assert report.extraction_complete is False
    assert menu.extraction_complete is False
    assert menu.failed_pages == [2]
    assert menu.is_eligible_for_publication is False
