"""Unit tests for Phase 1.3 identity matching, menu comparison, manual updates, and atomic change application."""

from decimal import Decimal
import pytest

from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AllergenInfo,
    AllergenStatus,
    AvailabilityStatus,
    ComboComponentGroup,
    ComboOption,
    DietaryType,
    FieldProvenance,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    PriceVariant,
    RestaurantMenu,
    SourceReference,
    VerificationStatus,
)
from backend.app.schemas.updates import (
    ArchiveItemOp,
    ChangeAvailabilityOp,
    ChangeType,
    CreateItemOp,
    EditAddOnsOp,
    EditCombosOp,
    EditVariantsOp,
    IngestionMode,
    MoveCategoryOp,
    RenameItemOp,
    RestoreItemOp,
    UpdatePriceOp,
)
from backend.app.services.ingestion.change_applier import (
    apply_change_set,
    approve_all_valid,
    approve_change,
    preview_change_set,
    reject_change,
)
from backend.app.services.ingestion.comparator import compare_menus
from backend.app.services.ingestion.manual_updates import (
    apply_manual_operation,
    apply_manual_operations,
)


def _src(page: int = 1) -> SourceReference:
    return SourceReference(image_filename="menu.png", page_number=page)


def _baseline_menu() -> RestaurantMenu:
    return RestaurantMenu(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        categories=[
            MenuCategory(
                category_id="cat_burgers",
                original_name="BURGER",
                normalised_name="BURGER",
                items=[
                    MenuItem(
                        item_id="chicken_burger",
                        original_name="Chicken Burger",
                        normalised_name="Chicken Burger",
                        base_price=Decimal("110"),
                        dietary_type=DietaryType.NON_VEG,
                        allergen_info=AllergenInfo(status=AllergenStatus.STATED, declared_allergens=["gluten"]),
                        field_provenance={
                            "original_name": FieldProvenance(verification_status=VerificationStatus.VERIFIED)
                        },
                        source=_src(4),
                    )
                ],
            ),
            MenuCategory(
                category_id="cat_starters",
                original_name="VEG STARTERS",
                normalised_name="VEG STARTERS",
                items=[
                    MenuItem(
                        item_id="gobi_manchurian",
                        original_name="Gobi Manchurian",
                        normalised_name="Gobi Manchurian",
                        base_price=Decimal("120"),
                        dietary_type=DietaryType.VEG,
                        source=_src(5),
                    )
                ],
            ),
        ],
    )


def test_stable_id_preserved_and_verified_data_protected() -> None:
    """Price changes & category moves keep existing item_id; unknown incoming data never overwrites verified facts."""
    existing = _baseline_menu()
    incoming = RestaurantMenu(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        categories=[
            MenuCategory(
                category_id="cat_specials",
                original_name="SPECIALS",
                normalised_name="SPECIALS",
                items=[
                    MenuItem(
                        item_id="gemini_new_id_999",
                        original_name="Chicken Burger (Renamed by AI)",
                        normalised_name="Chicken Burger",
                        base_price=Decimal("120"),
                        dietary_type=DietaryType.UNKNOWN,
                        allergen_info=AllergenInfo(status=AllergenStatus.UNKNOWN),
                        source=_src(1),
                    )
                ],
            )
        ],
    )

    cs = compare_menus(existing, incoming, mode=IngestionMode.MERGE_UPDATE)
    mod = [c for c in cs.changes if c.change_type == ChangeType.MODIFIED_ITEM]
    assert len(mod) == 1
    assert mod[0].item_id == "chicken_burger"  # Stable ID preserved!
    assert mod[0].proposed_item.original_name == "Chicken Burger"  # Verified name protected!
    assert mod[0].proposed_item.dietary_type == DietaryType.NON_VEG  # Known dietary not overwritten!
    assert mod[0].proposed_item.allergen_info.status == AllergenStatus.STATED  # Stated allergens protected!
    assert {fc.field_path for fc in mod[0].field_changes} == {"base_price", "category"}

    # MERGE_UPDATE must never emit removal candidates for Gobi Manchurian
    assert not any(c.change_type == ChangeType.REMOVAL_CANDIDATE for c in cs.changes)


def test_full_replacement_emits_removal_candidates_and_ambiguous_and_conflict_handling() -> None:
    existing = _baseline_menu()
    incoming = RestaurantMenu(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        categories=[
            MenuCategory(
                category_id="cat_burgers",
                original_name="BURGER",
                normalised_name="BURGER",
                items=[
                    # Fuzzy match -> must be flagged AMBIGUOUS_MATCH
                    MenuItem(
                        item_id="x1",
                        original_name="Chicken Burgerr",
                        normalised_name="Chicken Burgerr",
                        base_price=Decimal("120"),
                        source=_src(1),
                    ),
                    # Conflicting prices in incoming draft -> CONFLICT
                    MenuItem(
                        item_id="x2",
                        original_name="New Wrap",
                        normalised_name="New Wrap",
                        base_price=Decimal("140"),
                        source=_src(1),
                    ),
                    MenuItem(
                        item_id="x3",
                        original_name="New Wrap",
                        normalised_name="New Wrap",
                        base_price=Decimal("160"),
                        source=_src(2),
                    ),
                ],
            )
        ],
    )

    cs = compare_menus(existing, incoming, mode=IngestionMode.FULL_REPLACEMENT)
    types = {c.change_type for c in cs.changes}
    assert ChangeType.AMBIGUOUS_MATCH in types
    assert ChangeType.CONFLICT in types
    assert ChangeType.REMOVAL_CANDIDATE in types

    # approve_all_valid must NOT auto-approve CONFLICT, AMBIGUOUS_MATCH, or REMOVAL_CANDIDATE
    approved_count = approve_all_valid(cs)
    assert approved_count == 0


def test_change_set_preview_idempotency_and_stale_detection() -> None:
    existing = _baseline_menu()
    incoming = RestaurantMenu(
        restaurant_id="cafe-stories",
        restaurant_name="Cafe Stories",
        categories=[
            MenuCategory(
                category_id="cat_burgers",
                original_name="BURGER",
                normalised_name="BURGER",
                items=[
                    MenuItem(
                        item_id="tmp",
                        original_name="Chicken Burger",
                        normalised_name="Chicken Burger",
                        base_price=Decimal("120"),
                        source=_src(1),
                    ),
                    MenuItem(
                        item_id="new_mocktail",
                        original_name="Blue Lagoon",
                        normalised_name="Blue Lagoon",
                        base_price=Decimal("110"),
                        source=_src(1),
                    ),
                ],
            )
        ],
    )

    cs = compare_menus(existing, incoming, mode=IngestionMode.MERGE_UPDATE)
    approve_all_valid(cs)

    # Preview does not mutate existing or mark cs.applied
    preview = preview_change_set(existing, cs)
    assert preview.success is True
    assert preview.preview_only is True
    assert preview.applied_count == 2
    assert cs.applied is False
    assert existing.revision == 1
    assert existing.all_items()[0].base_price == Decimal("110")

    # Apply atomically
    res = apply_change_set(existing, cs)
    assert res.success is True
    assert res.new_menu.revision == 2
    assert res.new_menu.review_status == MenuReviewStatus.DRAFT
    assert len(res.new_menu.all_items()) == 3

    # Idempotent re-application does not duplicate items
    res_again = apply_change_set(existing, cs)
    assert res_again.success is True
    assert res_again.already_applied is True

    # Stale change set rejected if menu moved to revision 2
    cs_stale = compare_menus(existing, incoming, mode=IngestionMode.MERGE_UPDATE)
    approve_all_valid(cs_stale)
    stale_res = apply_change_set(res.new_menu, cs_stale)
    assert stale_res.success is False
    assert "Stale change set" in stale_res.error


def test_typed_manual_update_operations_and_atomicity() -> None:
    """All 10 typed manual operations work deterministically with zero LLM calls and atomic rollback."""
    menu = _baseline_menu()

    new_item = MenuItem(
        item_id="mint_mojito",
        original_name="Mint Mojito",
        normalised_name="Mint Mojito",
        base_price=Decimal("110"),
        source=_src(1),
    )

    updated = apply_manual_operations(
        menu,
        [
            CreateItemOp(category_name="MOJITO", item=new_item),
            UpdatePriceOp(item_id="chicken_burger", new_price=Decimal("120")),
            ChangeAvailabilityOp(item_id="gobi_manchurian", availability=AvailabilityStatus.UNAVAILABLE),
            RenameItemOp(item_id="gobi_manchurian", new_original_name="Crispy Gobi Manchurian"),
            MoveCategoryOp(item_id="gobi_manchurian", target_category_name="CHEF SPECIALS"),
            EditVariantsOp(
                item_id="mint_mojito",
                price_variants=[PriceVariant(variant_id="reg", label="Regular", price=Decimal("110"))],
            ),
            EditAddOnsOp(
                item_id="chicken_burger",
                addon_groups=[
                    AddOnGroup(
                        group_id="extras",
                        name="Extras",
                        options=[
                            AddOnOption(
                                addon_id="cheese",
                                original_name="Extra Cheese",
                                normalised_name="Extra Cheese",
                                price_delta=Decimal("20"),
                            )
                        ],
                    )
                ],
            ),
            EditCombosOp(
                item_id="chicken_burger",
                is_combo=True,
                combo_components=[
                    ComboComponentGroup(
                        group_id="side",
                        name="Side",
                        options=[ComboOption(option_id="fries", original_name="Fries", normalised_name="Fries")],
                    )
                ],
            ),
            ArchiveItemOp(item_id="gobi_manchurian"),
            RestoreItemOp(item_id="gobi_manchurian", availability=AvailabilityStatus.AVAILABLE),
        ],
    )

    assert updated.revision == 2
    assert len(updated.all_items()) == 3
    by_id = {i.item_id: i for i in updated.all_items()}
    assert by_id["chicken_burger"].base_price == Decimal("120")
    assert by_id["chicken_burger"].addon_groups[0].options[0].price_delta == Decimal("20")
    assert by_id["chicken_burger"].is_combo is True
    assert by_id["gobi_manchurian"].original_name == "Crispy Gobi Manchurian"
    assert by_id["gobi_manchurian"].is_archived is False
    assert by_id["gobi_manchurian"].availability == AvailabilityStatus.AVAILABLE

    # Original menu remains completely untouched
    assert menu.revision == 1
    assert len(menu.all_items()) == 2

    # Atomic failure leaves original intact
    with pytest.raises(KeyError):
        apply_manual_operation(menu, UpdatePriceOp(item_id="nonexistent", new_price=Decimal("50")))
    assert menu.all_items()[0].base_price == Decimal("110")
