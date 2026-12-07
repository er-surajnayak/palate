"""Unit tests for the local menu review and correction utility."""

from decimal import Decimal
from pathlib import Path
import pytest

from backend.app.schemas.menu import (
    AmbiguityFlag,
    AmbiguityType,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    RestaurantMenu,
    SourceReference,
    VerificationStatus,
)
from backend.app.services.ingestion.reviewer import (
    apply_item_correction,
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
    assert "flag_1" in summary

    # Cannot mark reviewed while unresolved ambiguity exists
    with pytest.raises(ValueError, match="unresolved ambiguity"):
        mark_menu_reviewed(menu, reviewer="suraj")

    # Apply manual correction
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
    assert menu.review_status == MenuReviewStatus.IN_REVIEW

    resolve_ambiguity(menu, "flag_1", "Set price to 99.00 INR")
    mark_menu_reviewed(menu, reviewer="suraj")
    assert menu.review_status == MenuReviewStatus.REVIEWED
    assert menu.reviewed_by == "suraj"

    out_path = tmp_path / "menu.json"
    save_menu(menu, out_path)
    reloaded = load_menu(out_path)
    assert reloaded.review_status == MenuReviewStatus.REVIEWED
    assert reloaded.all_items()[0].base_price == Decimal("99.00")
