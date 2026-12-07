"""Phase 1.4 regression tests for update engine hardening."""

from decimal import Decimal
from pathlib import Path
import pytest

from backend.app.schemas.extraction import PageExtractionResult
from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AllergenInfo,
    AllergenStatus,
    ComboComponentGroup,
    ComboOption,
    DietaryType,
    FieldProvenance,
    IdOrigin,
    MenuCategory,
    MenuItem,
    MenuSubcategory,
    PriceVariant,
    RestaurantMenu,
    SourceReference,
    VerificationStatus,
)
from backend.app.schemas.updates import (
    ApprovalStatus,
    ChangeType,
    IngestionMode,
    ResolutionAction,
)
from backend.app.services.ingestion.change_applier import (
    apply_change_set,
    approve_all_valid,
    approve_change,
    resolve_change_conflict,
)
from backend.app.services.ingestion.comparator import compare_menus
from backend.app.services.ingestion.identity import normalise_name
from backend.app.services.ingestion.merger import merge_page_results
from backend.app.services.ingestion.universal_ingestor import UniversalMenuIngestor


def _src(p: int = 1) -> SourceReference:
    return SourceReference(image_filename=f"p{p}.png", page_number=p)


def test_non_destructive_nested_updates_and_actual_diff_values() -> None:
    """Partial variant, add-on, and combo updates preserve omitted options and record actual values."""
    existing = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Wings & Combos",
                normalised_name="Wings & Combos",
                items=[
                    MenuItem(
                        item_id="wings",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Hot Wings",
                        normalised_name="Hot Wings",
                        price_variants=[
                            PriceVariant(variant_id="3pc", label="3pc", price=Decimal("120")),
                            PriceVariant(variant_id="6pc", label="6pc", price=Decimal("200")),
                        ],
                        addon_groups=[
                            AddOnGroup(
                                group_id="sauces",
                                name="Sauces",
                                options=[
                                    AddOnOption(addon_id="cheese", original_name="Extra Cheese", normalised_name="Extra Cheese", price_delta=Decimal("20")),
                                    AddOnOption(addon_id="dip", original_name="Garlic Dip", normalised_name="Garlic Dip", price_delta=Decimal("15")),
                                ],
                            )
                        ],
                        is_combo=True,
                        combo_components=[
                            ComboComponentGroup(
                                group_id="shake",
                                name="Milkshake",
                                options=[
                                    ComboOption(option_id="van", original_name="Vanilla", normalised_name="Vanilla"),
                                    ComboOption(option_id="choc", original_name="Chocolate", normalised_name="Chocolate"),
                                ],
                            )
                        ],
                        source=_src(1),
                    )
                ],
            )
        ],
    )

    # Incoming updates ONLY 3pc price, adds one add-on, updates Vanilla combo option
    incoming = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Wings & Combos",
                normalised_name="Wings & Combos",
                items=[
                    MenuItem(
                        item_id="wings",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Hot Wings",
                        normalised_name="Hot Wings",
                        price_variants=[
                            PriceVariant(variant_id="new_v", label="3pc", price=Decimal("135")),
                        ],
                        addon_groups=[
                            AddOnGroup(
                                group_id="g_new",
                                name="Sauces",
                                options=[
                                    AddOnOption(addon_id="a_new", original_name="Peri Peri Dust", normalised_name="Peri Peri Dust", price_delta=Decimal("10")),
                                ],
                            )
                        ],
                        is_combo=True,
                        combo_components=[
                            ComboComponentGroup(
                                group_id="cg_new",
                                name="Milkshake",
                                options=[
                                    ComboOption(option_id="o_new", original_name="Strawberry", normalised_name="Strawberry"),
                                ],
                            )
                        ],
                        source=_src(1),
                    )
                ],
            )
        ],
    )

    cs = compare_menus(existing, incoming, mode=IngestionMode.MERGE_UPDATE)
    mod = next(c for c in cs.changes if c.change_type == ChangeType.MODIFIED_ITEM)
    merged = mod.proposed_item

    # Omitted 6pc variant, Garlic Dip add-on, Vanilla & Chocolate combo options MUST be preserved!
    assert len(merged.price_variants) == 2
    assert {v.label: v.price for v in merged.price_variants} == {"3pc": Decimal("135"), "6pc": Decimal("200")}
    assert len(merged.addon_groups[0].options) == 3
    assert len(merged.combo_components[0].options) == 3

    # FieldChanges must hold actual structured values, not integer counts
    addon_fc = next(fc for fc in mod.field_changes if fc.field_path == "addon_groups")
    assert isinstance(addon_fc.previous_value, list)
    assert isinstance(addon_fc.proposed_value, list)


def test_extraction_generated_id_collision_does_not_overwrite_unrelated_item() -> None:
    """Extraction-generated ID colliding with an existing item of a different name must not overwrite it."""
    existing = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Starters",
                normalised_name="Starters",
                items=[
                    MenuItem(
                        item_id="item_1",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Gobi Manchurian",
                        normalised_name="Gobi Manchurian",
                        base_price=Decimal("120"),
                        source=_src(1),
                    )
                ],
            )
        ],
    )
    incoming = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Starters",
                normalised_name="Starters",
                items=[
                    MenuItem(
                        item_id="item_1",
                        id_origin=IdOrigin.EXTRACTION_GENERATED,
                        original_name="Paneer Tikka",
                        normalised_name="Paneer Tikka",
                        base_price=Decimal("180"),
                        source=_src(1),
                    )
                ],
            )
        ],
    )

    cs = compare_menus(existing, incoming, mode=IngestionMode.MERGE_UPDATE)
    assert cs.changes[0].change_type == ChangeType.NEW_ITEM


def test_one_to_one_matching_and_explicit_conflict_resolution() -> None:
    """Multiple incoming items matching the same existing item become CONFLICT and require explicit resolution."""
    existing = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Burgers",
                normalised_name="Burgers",
                items=[
                    MenuItem(
                        item_id="burger_1",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Chicken Burger",
                        normalised_name="Chicken Burger",
                        base_price=Decimal("110"),
                        source=_src(1),
                    )
                ],
            )
        ],
    )
    incoming = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Burgers",
                normalised_name="Burgers",
                items=[
                    MenuItem(
                        item_id="burger_1",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Grilled Chicken Burger",
                        normalised_name="Grilled Chicken Burger",
                        base_price=Decimal("120"),
                        source=_src(1),
                    ),
                    MenuItem(
                        item_id="tmp_gen_2",
                        id_origin=IdOrigin.EXTRACTION_GENERATED,
                        original_name="Chicken Burger",
                        normalised_name="Chicken Burger",
                        base_price=Decimal("125"),
                        source=_src(2),
                    ),
                ],
            )
        ],
    )

    cs = compare_menus(existing, incoming, mode=IngestionMode.MERGE_UPDATE)
    assert all(c.change_type == ChangeType.CONFLICT for c in cs.changes)

    # Cannot approve conflict without explicit resolution
    with pytest.raises(ValueError, match="requires explicit resolution"):
        approve_change(cs, cs.changes[0].change_id)

    # Resolve first as SELECT_EXISTING, reject second
    resolve_change_conflict(cs, cs.changes[0].change_id, ResolutionAction.SELECT_EXISTING, selected_existing_item_id="burger_1")
    resolve_change_conflict(cs, cs.changes[1].change_id, ResolutionAction.REJECT)

    res = apply_change_set(existing, cs)
    assert res.success is True
    assert len(res.new_menu.all_items()) == 1
    assert res.new_menu.all_items()[0].base_price == Decimal("120")


def test_stale_provenance_reset_verified_protection_and_explicit_clear() -> None:
    """Changed fields reset stale VERIFIED provenance; verified dietary/allergens stay protected; explicit clear works."""
    existing = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Main",
                normalised_name="Main",
                items=[
                    MenuItem(
                        item_id="pasta_1",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Red Sauce Pasta",
                        normalised_name="Red Sauce Pasta",
                        description="Classic penne",
                        base_price=Decimal("230"),
                        dietary_type=DietaryType.VEG,
                        allergen_info=AllergenInfo(status=AllergenStatus.STATED, declared_allergens=["gluten"]),
                        field_provenance={
                            "base_price": FieldProvenance(verification_status=VerificationStatus.VERIFIED),
                            "dietary_type": FieldProvenance(verification_status=VerificationStatus.VERIFIED),
                            "allergen_info": FieldProvenance(verification_status=VerificationStatus.VERIFIED),
                        },
                        source=_src(1),
                    )
                ],
            )
        ],
    )

    # Note: base_price is verified so it's protected; if an unverified field (like availability) changes, its provenance is UNVERIFIED.
    # Also test explicitly clearing description while leaving portion_size omitted.
    incoming = RestaurantMenu(
        restaurant_id="r1",
        restaurant_name="Test",
        categories=[
            MenuCategory(
                category_id="c1",
                original_name="Main",
                normalised_name="Main",
                items=[
                    MenuItem(
                        item_id="pasta_1",
                        id_origin=IdOrigin.PERSISTENT,
                        original_name="Red Sauce Pasta",
                        normalised_name="Red Sauce Pasta",
                        description=None,
                        explicitly_cleared_fields=["description"],
                        base_price=Decimal("250"),
                        dietary_type=DietaryType.NON_VEG,
                        allergen_info=AllergenInfo(status=AllergenStatus.NONE_DECLARED),
                        ingredients=["tomato", "penne"],
                        source=_src(2),
                    )
                ],
            )
        ],
    )

    cs = compare_menus(existing, incoming, mode=IngestionMode.MERGE_UPDATE)
    mod = cs.changes[0]
    merged = mod.proposed_item
    # Verified fields protected!
    assert merged.base_price == Decimal("230")
    assert merged.dietary_type == DietaryType.VEG
    assert merged.allergen_info.declared_allergens == ["gluten"]
    # Explicitly cleared description cleared!
    assert merged.description is None
    assert any(fc.field_path == "description" and fc.explicitly_cleared for fc in mod.field_changes)
    # Newly changed ingredients have UNVERIFIED provenance
    assert merged.field_provenance["ingredients"].verification_status == VerificationStatus.UNVERIFIED


def test_multilingual_unicode_normalization_and_subcategory_preservation() -> None:
    """Unicode multilingual dish names normalize properly and subcategories are preserved across merges."""
    assert normalise_name("Café Crème") == "cafe creme"
    assert normalise_name("मसाला चाय") == "मसाला चाय"
    assert normalise_name("ラーメン (Shoyu)") == "ラーメン shoyu"

    p1 = PageExtractionResult(
        page_number=1,
        image_filename="p1.png",
        categories=[
            MenuCategory(
                category_id="cat_s",
                original_name="SANDWICH",
                normalised_name="SANDWICH",
                subcategories=[
                    MenuSubcategory(
                        subcategory_id="sub_veg",
                        original_name="VEG SANDWICH",
                        normalised_name="VEG SANDWICH",
                        items=[
                            MenuItem(
                                item_id="s1",
                                original_name="Café Grill Sandwich",
                                normalised_name="Café Grill Sandwich",
                                base_price=Decimal("70"),
                                source=_src(1),
                            )
                        ],
                    )
                ],
            )
        ],
    )
    p2 = PageExtractionResult(
        page_number=2,
        image_filename="p2.png",
        categories=[
            MenuCategory(
                category_id="cat_s_2",
                original_name="SANDWICH",
                normalised_name="SANDWICH",
                subcategories=[
                    MenuSubcategory(
                        subcategory_id="sub_veg_2",
                        original_name="VEG SANDWICH",
                        normalised_name="VEG SANDWICH",
                        items=[
                            MenuItem(
                                item_id="s2",
                                original_name="मसाला चाय",
                                normalised_name="मसाला चाय",
                                base_price=Decimal("25"),
                                source=_src(2),
                            )
                        ],
                    )
                ],
            )
        ],
    )

    merged = merge_page_results("r1", "Test", [p1, p2])
    assert len(merged.categories) == 1
    assert len(merged.categories[0].subcategories) == 1
    assert len(merged.categories[0].subcategories[0].items) == 2


def test_unresolved_mapping_blocks_full_replacement_and_currency_restaurant_guards(tmp_path: Path) -> None:
    """Unresolved CSV column mappings block FULL_REPLACEMENT; restaurant_id/currency mismatches fail comparison."""
    amb_csv = tmp_path / "amb.csv"
    amb_csv.write_text("Dish Name,Price,Rate\nTea,20,25\n", encoding="utf-8")

    ingestor = UniversalMenuIngestor()
    with pytest.raises(ValueError, match="unresolved column mappings"):
        ingestor.ingest("r1", "Test", file_paths=[amb_csv], mode=IngestionMode.FULL_REPLACEMENT)

    m1 = RestaurantMenu(restaurant_id="r1", restaurant_name="A", currency="INR")
    m2 = RestaurantMenu(restaurant_id="r2", restaurant_name="B", currency="INR")
    m3 = RestaurantMenu(restaurant_id="r1", restaurant_name="A", currency="USD")

    with pytest.raises(ValueError, match="Restaurant ID mismatch"):
        compare_menus(m1, m2)
    with pytest.raises(ValueError, match="Currency mismatch"):
        compare_menus(m1, m3)
