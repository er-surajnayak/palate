"""Phase 1.2 regression tests for combos, duplicates, surcharges, currency, wire schema, and API retry counting."""

from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from PIL import Image
import pytest

from backend.app.providers.gemini_client import (
    GeminiMenuExtractor,
    PageExtractionOutput,
    _WireMenuCategory,
    _WireMenuItem,
    _WirePageExtractionResult,
)
from backend.app.schemas.extraction import PageExtractionResult
from backend.app.schemas.menu import (
    AmbiguityFlag,
    AmbiguityType,
    DietaryType,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    RestaurantMenu,
    SourceReference,
)
from backend.app.services.ingestion.merger import detect_potential_duplicates
from backend.app.services.ingestion.pipeline import MenuIngestionPipeline
from experiments.cafe_stories_quality_curation import apply_cafe_stories_corrections


def _src(page: int = 1) -> SourceReference:
    return SourceReference(image_filename=f"p{page}.png", page_number=page)


def test_currency_normalization_aliases() -> None:
    """Common currency symbols and abbreviations normalize to 3-letter ISO 4217 codes."""
    for raw, expected in [("Rs", "INR"), ("Rs.", "INR"), ("₹", "INR"), ("inr", "INR"), ("$", "USD")]:
        res = PageExtractionResult(page_number=1, image_filename="p1.png", detected_currency=raw)
        assert res.detected_currency == expected


def test_gemini_wire_schema_conversion_and_no_additional_properties(tmp_path: Path) -> None:
    """Wire schema has no additionalProperties and converts float prices to Decimal."""
    schema_json = json.dumps(_WirePageExtractionResult.model_json_schema())
    assert '"additionalProperties":' not in schema_json

    img_path = tmp_path / "p1.png"
    Image.new("RGB", (40, 40), color="white").save(img_path, format="PNG")

    wire_payload = _WirePageExtractionResult(
        page_number=1,
        image_filename="p1.png",
        detected_currency="Rs",
        categories=[
            _WireMenuCategory(
                category_id="cat_tea",
                original_name="Tea",
                normalised_name="Tea",
                items=[
                    _WireMenuItem(
                        item_id="iced_tea",
                        original_name="Iced Tea",
                        normalised_name="Iced Tea",
                        base_price=80.0,
                        source=SourceReference(image_filename="p1.png", page_number=1),
                    )
                ],
            )
        ],
    )
    ok_resp = SimpleNamespace(parsed=wire_payload, text=None, usage_metadata=None)
    extractor = GeminiMenuExtractor(api_key="test-key")
    extractor._client = SimpleNamespace(
        models=SimpleNamespace(generate_content=MagicMock(return_value=ok_resp))
    )

    out = extractor.extract_page(img_path, page_number=1, mime_type="image/png")
    assert out.result.detected_currency == "INR"
    item = out.result.categories[0].items[0]
    assert item.base_price == Decimal("80.0")


def test_api_request_counting_includes_retry_attempts(tmp_path: Path) -> None:
    """ExtractionReport.api_calls must sum all attempt counts, including retries."""
    img_path = tmp_path / "p1.png"
    Image.new("RGB", (40, 40), color="white").save(img_path, format="PNG")

    class RetryMockExtractor:
        model_name = "mock-gemini"
        prompt_version = "v3"

        def extract_page(self, image_path: Path, page_number: int, mime_type: str) -> PageExtractionOutput:
            return PageExtractionOutput(
                result=PageExtractionResult(page_number=page_number, image_filename=image_path.name),
                attempts=3,
                input_tokens=10,
                output_tokens=20,
                total_tokens=30,
            )

    pipeline = MenuIngestionPipeline(extractor=RetryMockExtractor())
    _, report = pipeline.run("r1", "Test", [img_path], tmp_path / "out")
    assert report.api_calls == 3


def test_category_and_qualifier_aware_duplicate_detection() -> None:
    """Distinct flavours, preparations, dietary variants, and cross-category prices are not falsely flagged."""
    shake_straw = MenuItem(
        item_id="ms_straw",
        original_name="Strawberry",
        normalised_name="Strawberry",
        base_price=Decimal("90"),
        source=_src(1),
    )
    cold_straw = MenuItem(
        item_id="cm_straw",
        original_name="Strawberry",
        normalised_name="Strawberry",
        base_price=Decimal("70"),
        source=_src(1),
    )
    veg_rice = MenuItem(
        item_id="veg_rice",
        original_name="Veg fried rice",
        normalised_name="Veg fried rice",
        base_price=Decimal("110"),
        source=_src(5),
    )
    egg_rice = MenuItem(
        item_id="egg_rice",
        original_name="Egg fried rice",
        normalised_name="Egg fried rice",
        base_price=Decimal("120"),
        source=_src(5),
    )
    walnut = MenuItem(
        item_id="walnut",
        original_name="Walnut brownie with ice cream",
        normalised_name="Walnut brownie with ice cream",
        base_price=Decimal("160"),
        source=_src(3),
    )
    hazelnut = MenuItem(
        item_id="hazelnut",
        original_name="Hazelnut brownie with ice cream",
        normalised_name="Hazelnut brownie with ice cream",
        base_price=Decimal("180"),
        source=_src(3),
    )
    dup_a = MenuItem(
        item_id="dbc_1",
        original_name="Death by chocolate small",
        normalised_name="Death by chocolate small",
        base_price=None,
        source=_src(3),
    )
    dup_b = MenuItem(
        item_id="dbc_2",
        original_name="Death by chocolate small",
        normalised_name="Death by chocolate small",
        base_price=Decimal("150"),
        source=_src(3),
    )

    cat_keys = {
        "ms_straw": "milk shakes",
        "cm_straw": "cold milk",
        "veg_rice": "fried rice",
        "egg_rice": "fried rice",
        "walnut": "brownie",
        "hazelnut": "brownie",
        "dbc_1": "ice cream sundae",
        "dbc_2": "ice cream sundae",
    }

    dups = detect_potential_duplicates(
        [shake_straw, cold_straw, veg_rice, egg_rice, walnut, hazelnut, dup_a, dup_b],
        category_keys=cat_keys,
    )
    assert len(dups) == 1
    assert {dups[0].item_id_a, dups[0].item_id_b} == {"dbc_1", "dbc_2"}


def test_cafe_stories_curation_fixes_combos_iced_tea_and_duplicate_dessert() -> None:
    """Verify fixed combos, selectable mocktail combos, iced tea surcharge, and duplicate removal."""
    menu = RestaurantMenu(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        categories=[
            MenuCategory(
                category_id="cat_tea",
                original_name="ICED TEA / BOBA TEA",
                normalised_name="Iced Tea / Boba Tea",
                items=[
                    MenuItem(
                        item_id="iced_tea",
                        original_name="Iced Tea",
                        normalised_name="Iced Tea",
                        description="Ice Tea with any Flavour 20 Extra",
                        base_price=Decimal("80"),
                        dietary_type=DietaryType.VEG,
                        source=_src(1),
                    )
                ],
            ),
            MenuCategory(
                category_id="cat_combo",
                original_name="VEG BURGER COMBO",
                normalised_name="Veg Burger Combo",
                items=[
                    MenuItem(
                        item_id="vb-combo-1",
                        original_name="Popular Veg Burger, French Fries Peri-Peri, Lemon Juice",
                        normalised_name="Popular Veg Burger, French Fries Peri-Peri, Lemon Juice",
                        base_price=Decimal("150"),
                        is_combo=False,
                        source=_src(2),
                    ),
                    MenuItem(
                        item_id="vb-combo-2",
                        original_name="Popular Veg Burger, French Fries Peri-Peri Any Mocktails",
                        normalised_name="Popular Veg Burger, French Fries Peri-Peri Any Mocktails",
                        base_price=Decimal("190"),
                        is_combo=False,
                        source=_src(2),
                    ),
                ],
            ),
            MenuCategory(
                category_id="cat_sundae",
                original_name="ICE CREAM SUNDAE",
                normalised_name="Ice Cream Sundae",
                items=[
                    MenuItem(
                        item_id="item_death_by_chocolate_small",
                        original_name="Death by chocolate small",
                        normalised_name="Death by chocolate small",
                        base_price=None,
                        source=_src(3),
                    ),
                    MenuItem(
                        item_id="item_death_by_chocolate_small_val",
                        original_name="Death by chocolate small",
                        normalised_name="Death by chocolate small",
                        base_price=Decimal("150"),
                        source=_src(3),
                    ),
                ],
            ),
        ],
        ambiguities=[
            AmbiguityFlag(
                flag_id="missing_price_item_death_by_chocolate_small",
                item_id="item_death_by_chocolate_small",
                field_path="base_price",
                issue_type=AmbiguityType.AMBIGUOUS_PRICE,
                description="Missing price",
            )
        ],
    )

    curated, report = apply_cafe_stories_corrections(menu)
    assert curated.review_status == MenuReviewStatus.DRAFT
    assert report["items_missing_price"] == 0
    assert report["total_combo_meals"] == 2
    assert report["potential_duplicates_count"] == 0

    items_by_id = {i.item_id: i for i in curated.all_items()}
    assert "item_death_by_chocolate_small" not in items_by_id
    assert items_by_id["item_death_by_chocolate_small_val"].base_price == Decimal("150")

    iced_tea = items_by_id["iced_tea"]
    assert iced_tea.base_price == Decimal("80.0")
    assert iced_tea.addon_groups[0].options[0].original_name == "Any Flavour"
    assert iced_tea.addon_groups[0].options[0].price_delta == Decimal("20.0")

    vb1 = items_by_id["vb-combo-1"]
    assert vb1.is_combo is True
    assert len(vb1.combo_components) == 3

    vb2 = items_by_id["vb-combo-2"]
    assert vb2.is_combo is True
    assert vb2.combo_components[2].options[0].original_name == "Any Mocktails"
