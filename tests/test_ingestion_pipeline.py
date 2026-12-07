"""Unit tests for the menu ingestion pipeline with mocked Gemini responses."""

from decimal import Decimal
from pathlib import Path
from PIL import Image
import pytest

from backend.app.schemas.extraction import PageExtractionResult
from backend.app.schemas.menu import (
    AmbiguityType,
    DietaryType,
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

    def __init__(self, responses_by_page: dict[int, PageExtractionResult]) -> None:
        self.responses_by_page = responses_by_page
        self.calls: list[int] = []

    def extract_page(
        self,
        image_path: Path,
        page_number: int,
        mime_type: str,
    ) -> tuple[PageExtractionResult, int]:
        self.calls.append(page_number)
        return self.responses_by_page[page_number], 1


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


def test_pipeline_merges_caches_and_flags_duplicates_and_missing_data(tmp_path: Path) -> None:
    """Run full pipeline with mocked extractor, verify caching, duplicate detection, and outputs."""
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
                items=[
                    MenuItem(
                        item_id="hot_wings",
                        original_name="Hot Wings",
                        normalised_name="Hot Wings",
                        base_price=Decimal("149.00"),
                        dietary_type=DietaryType.NON_VEG,
                        source=SourceReference(image_filename="menu_1.jpg", page_number=1),
                    )
                ],
            )
        ],
    )

    # Page 2 has a colliding item_id AND a near-duplicate name, plus an item missing price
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
    assert report.total_pages == 2
    assert report.pages_succeeded == 2
    assert report.total_items == 3
    assert report.items_missing_price == 1
    assert report.items_missing_allergens == 3
    assert len(menu.potential_duplicates) == 1
    assert any(f.issue_type == AmbiguityType.AMBIGUOUS_PRICE for f in menu.ambiguities)
    assert (output_dir / "menu.json").exists()
    assert (output_dir / "extraction_report.json").exists()

    # Second run should hit local cache and make zero extractor calls
    extractor.calls.clear()
    _, report_cached = pipeline.run(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        image_paths=[img1, img2],
        output_dir=output_dir,
    )
    assert extractor.calls == []
    assert report_cached.cache_hits == 2
