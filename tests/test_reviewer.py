"""Unit tests for the local menu review and correction utility."""

from decimal import Decimal
from pathlib import Path
import pytest
from pydantic import ValidationError

from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AmbiguityFlag,
    AmbiguityType,
    ComboComponentGroup,
    ComboOption,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    PriceVariant,
    RestaurantMenu,
    SourceReference,
    VerificationStatus,
)
from backend.app.services.ingestion.reviewer import (
    apply_addon_correction,
    apply_combo_option_correction,
    apply_item_correction,
    apply_variant_correction,
    format_review_summary,
    load_menu,
    mark_menu_reviewed,
    resolve_ambiguity,
    save_menu,
)


def _sample_menu() -> RestaurantMenu:
    src = SourceReference(image_filename="page1.jpg", page_number=1)
    return RestaurantMenu(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        categories=[
            MenuCategory(
                category_id="cat_1",
                original_name="Snacks",
                normalised_name="Snacks",
                items=[
                    MenuItem(
                        item_id="fries",
                        original_name="Frenh Fries",
                        normalised_name="French Fries",
                        base_price=None,
                        price_variants=[
                            PriceVariant(variant_id="reg", label="Regular", price=Decimal("90"))
                        ],
                        addon_groups=[
                            AddOnGroup(
                                group_id="extras",
                                name="Extras",
                                options=[
                                    AddOnOption(
                                        addon_id="cheese",
                                        original_name="Extra Cheese",
                                        normalised_name="Extra Cheese",
                                        price_delta=None,
                                    )
                                ],
                            )
                        ],
                        combo_components=[
                            ComboComponentGroup(
                                group_id="shake",
                                name="Milkshake",
                                options=[
                                    ComboOption(
                                        option_id="oreo",
                                        original_name="Oreo",
                                        normalised_name="Oreo",
                                        price_delta=Decimal("0"),
                                    )
                                ],
                            )
                        ],
                        source=src,
                    )
                ],
            )
        ],
        ambiguities=[
            AmbiguityFlag(
                flag_id="flag_1",
                item_id="fries",
                field_path="base_price",
                issue_type=AmbiguityType.AMBIGUOUS_PRICE,
                description="Price was blurred on page 1.",
                source=src,
            )
        ],
    )


def test_review_workflow_correction_and_status_transition(tmp_path: Path) -> None:
    menu = _sample_menu()
    summary = format_review_summary(menu)
    assert "Cafe Stories" in summary
    assert "Frenh Fries" in summary
    assert "charge unknown" in summary

    # Cannot mark reviewed while unresolved ambiguity exists
    with pytest.raises(ValueError, match="unresolved ambiguity"):
        mark_menu_reviewed(menu, reviewer="suraj")

    # Apply manual corrections (item, variant, addon, combo option)
    corrected = apply_item_correction(
        menu,
        "fries",
        original_name="French Fries",
        base_price=Decimal("99.00"),
        note="Confirmed from physical menu",
    )
    assert corrected.original_name == "French Fries"
    assert corrected.base_price == Decimal("99.00")
    assert corrected.field_provenance["base_price"].verification_status == VerificationStatus.CORRECTED

    var = apply_variant_correction(menu, "fries", "reg", price=Decimal("99.00"))
    assert var.price == Decimal("99.00")

    addon = apply_addon_correction(menu, "fries", "cheese", price_delta=Decimal("35.00"))
    assert addon.price_delta == Decimal("35.00")

    combo_opt = apply_combo_option_correction(menu, "fries", "oreo", price_delta=Decimal("20.00"))
    assert combo_opt.price_delta == Decimal("20.00")

    # Invalid negative price correction must fail schema validation
    with pytest.raises(ValidationError):
        apply_variant_correction(menu, "fries", "reg", price=Decimal("-5.00"))

    resolve_ambiguity(menu, "flag_1", "Set price to 99.00 INR")
    mark_menu_reviewed(menu, reviewer="suraj")
    assert menu.review_status == MenuReviewStatus.REVIEWED
    assert menu.is_eligible_for_publication is True

    out_path = tmp_path / "menu.json"
    save_menu(menu, out_path)
    reloaded = load_menu(out_path)
    assert reloaded.review_status == MenuReviewStatus.REVIEWED


def test_incomplete_extraction_cannot_be_marked_reviewed() -> None:
    menu = _sample_menu()
    menu.ambiguities.clear()
    menu.extraction_complete = False
    menu.failed_pages = [3]

    with pytest.raises(ValueError, match="extraction is incomplete"):
        mark_menu_reviewed(menu, reviewer="suraj")
