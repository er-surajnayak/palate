"""Restaurant-specific Phase 1.2 quality corrections for Cafe Stories.

Kept strictly separate from generic extraction logic in backend/app/services/ingestion/.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path

from backend.app.schemas.menu import (
    AddOnGroup,
    AddOnOption,
    AllergenStatus,
    AmbiguityFlag,
    AmbiguityType,
    AvailabilityStatus,
    ComboComponentGroup,
    ComboOption,
    DietaryType,
    FieldProvenance,
    MenuItem,
    MenuReviewStatus,
    RestaurantMenu,
    VerificationStatus,
)
from backend.app.services.ingestion.merger import (
    _normalise_key,
    detect_potential_duplicates,
)


def _fixed_component(group_id: str, name: str, option_id: str, option_name: str, dietary: DietaryType) -> ComboComponentGroup:
    return ComboComponentGroup(
        group_id=group_id,
        name=name,
        min_selections=1,
        max_selections=1,
        options=[
            ComboOption(
                option_id=option_id,
                original_name=option_name,
                normalised_name=option_name,
                price_delta=Decimal("0"),
                dietary_type=dietary,
            )
        ],
    )


def _record_prov(item: MenuItem, field_path: str, note: str) -> None:
    item.field_provenance[field_path] = FieldProvenance(
        source=item.source,
        verification_status=VerificationStatus.CORRECTED,
        inferred_by_ai=False,
        notes=note,
    )


def apply_cafe_stories_corrections(menu: RestaurantMenu) -> tuple[RestaurantMenu, dict]:
    """Apply Phase 1.2 quality corrections to Cafe Stories menu without altering generic logic."""
    corrections_applied: list[str] = []

    # 1. Remove redundant unpriced duplicate "Death by chocolate small"
    removed_ids: set[str] = set()
    for cat in menu.categories:
        kept: list[MenuItem] = []
        for item in cat.items:
            if item.item_id == "item_death_by_chocolate_small" and item.base_price is None:
                removed_ids.add(item.item_id)
                corrections_applied.append(
                    "Removed redundant unpriced duplicate 'item_death_by_chocolate_small'; retained 'item_death_by_chocolate_small_val' (INR 150.0)."
                )
                continue
            kept.append(item)
        cat.items = kept

    # Remove ambiguity flags tied to removed redundant record
    menu.ambiguities = [
        flag
        for flag in menu.ambiguities
        if flag.item_id not in removed_ids
        and not (
            flag.issue_type == AmbiguityType.POTENTIAL_DUPLICATE
            and any(rid in flag.flag_id for rid in removed_ids)
        )
    ]

    # 2. Correct combo classification and fixed/selectable components for all 19 combo items
    combo_updates: dict[str, list[ComboComponentGroup]] = {
        "vb-combo-1": [
            _fixed_component("burger", "Burger", "popular_veg_burger", "Popular Veg Burger", DietaryType.VEG),
            _fixed_component("sides", "Sides", "fries_peri_peri", "French Fries Peri-Peri", DietaryType.VEG),
            _fixed_component("beverage", "Beverage", "lemon_juice", "Lemon Juice", DietaryType.VEG),
        ],
        "vb-combo-2": [
            _fixed_component("burger", "Burger", "popular_veg_burger", "Popular Veg Burger", DietaryType.VEG),
            _fixed_component("sides", "Sides", "fries_peri_peri", "French Fries Peri-Peri", DietaryType.VEG),
            ComboComponentGroup(
                group_id="mocktail_choice",
                name="Mocktail",
                min_selections=1,
                max_selections=1,
                options=[
                    ComboOption(
                        option_id="any_mocktails",
                        original_name="Any Mocktails",
                        normalised_name="Any Mocktails",
                        price_delta=Decimal("0"),
                        dietary_type=DietaryType.VEG,
                    )
                ],
            ),
        ],
        "vb-combo-3": [
            _fixed_component("burger", "Burger", "popular_veg_burger", "Popular Veg Burger", DietaryType.VEG),
            _fixed_component("sides", "Sides", "fries_peri_peri", "French Fries Peri-Peri", DietaryType.VEG),
            ComboComponentGroup(
                group_id="milkshake_flavor",
                name="Milkshake Flavor",
                min_selections=1,
                max_selections=1,
                options=[
                    ComboOption(option_id="vanilla", original_name="Vanilla", normalised_name="Vanilla", price_delta=Decimal("0"), dietary_type=DietaryType.VEG),
                    ComboOption(option_id="pista", original_name="Pista", normalised_name="Pista", price_delta=Decimal("0"), dietary_type=DietaryType.VEG),
                    ComboOption(option_id="strawberry", original_name="Strawberry", normalised_name="Strawberry", price_delta=Decimal("0"), dietary_type=DietaryType.VEG),
                ],
            ),
        ],
        "nvb-combo-1": [
            _fixed_component("burger", "Burger", "chicken_burger", "Chicken Burger", DietaryType.NON_VEG),
            _fixed_component("sides", "Sides", "fries_peri_peri", "French Fries Peri-Peri", DietaryType.VEG),
            _fixed_component("beverage", "Beverage", "lemon_juice", "Lemon Juice", DietaryType.VEG),
        ],
        "nvb-combo-2": [
            _fixed_component("burger", "Burger", "chicken_burger", "Chicken Burger", DietaryType.NON_VEG),
            _fixed_component("sides", "Sides", "fries_peri_peri", "French Fries Peri-Peri", DietaryType.VEG),
            ComboComponentGroup(
                group_id="mocktail_choice",
                name="Mocktail",
                min_selections=1,
                max_selections=1,
                options=[
                    ComboOption(
                        option_id="any_mocktails",
                        original_name="Any Mocktails",
                        normalised_name="Any Mocktails",
                        price_delta=Decimal("0"),
                        dietary_type=DietaryType.VEG,
                    )
                ],
            ),
        ],
        "nvb-combo-3": [
            _fixed_component("burger", "Burger", "chicken_burger", "Chicken Burger", DietaryType.NON_VEG),
            _fixed_component("sides", "Sides", "fries_peri_peri", "French Fries Peri-Peri", DietaryType.VEG),
            ComboComponentGroup(
                group_id="milkshake_flavor",
                name="Milkshake Flavor",
                min_selections=1,
                max_selections=1,
                options=[
                    ComboOption(option_id="vanilla", original_name="Vanilla", normalised_name="Vanilla", price_delta=Decimal("0"), dietary_type=DietaryType.VEG),
                    ComboOption(option_id="pista", original_name="Pista", normalised_name="Pista", price_delta=Decimal("0"), dietary_type=DietaryType.VEG),
                    ComboOption(option_id="strawberry", original_name="Strawberry", normalised_name="Strawberry", price_delta=Decimal("0"), dietary_type=DietaryType.VEG),
                ],
            ),
        ],
        "sr-combo-1": [
            _fixed_component("main", "Spring Roll", "veg_spring_roll", "Veg Spring Roll", DietaryType.VEG),
            _fixed_component("sides", "Sides", "fries_peri_peri", "French Fries Peri-Peri", DietaryType.VEG),
            _fixed_component("beverage", "Beverage", "lime_juice", "Lime Juice", DietaryType.VEG),
        ],
        "sr-combo-2": [
            _fixed_component("main", "Spring Roll", "paneer_spring_roll", "Paneer Spring Roll", DietaryType.VEG),
            _fixed_component("sides", "Sides", "fries_peri_peri", "French Fries Peri-Peri", DietaryType.VEG),
            _fixed_component("beverage", "Beverage", "lime_juice", "Lime Juice", DietaryType.VEG),
        ],
        "sr-combo-3": [
            _fixed_component("main", "Spring Roll", "chicken_spring_roll", "Chicken Spring Roll", DietaryType.NON_VEG),
            _fixed_component("sides", "Sides", "fries_peri_peri", "French Fries Peri-Peri", DietaryType.VEG),
            _fixed_component("beverage", "Beverage", "lime_juice", "Lime Juice", DietaryType.VEG),
        ],
    }

    rice_combo_mains: dict[str, tuple[str, DietaryType]] = {
        "nv-combo-1": ("CHICKEN MANCHURIAN", DietaryType.NON_VEG),
        "nv-combo-2": ("CHILLI CHICKEN", DietaryType.NON_VEG),
        "nv-combo-3": ("CHICKEN HOT GARLIC", DietaryType.NON_VEG),
        "nv-combo-4": ("CHICKEN 65", DietaryType.NON_VEG),
        "nv-combo-5": ("CRISPY CHICKEN", DietaryType.NON_VEG),
        "nv-combo-6": ("CHICKEN HOT PEPPERDRY", DietaryType.NON_VEG),
        "v-rice-combo-1": ("GOBI MANCHURIAN", DietaryType.VEG),
        "v-rice-combo-2": ("MUSHROOM MANCHURIAN", DietaryType.VEG),
        "v-rice-combo-3": ("BABYCORN MANCHURIAN", DietaryType.VEG),
        "v-rice-combo-4": ("PANEER MANCHURIAN", DietaryType.VEG),
    }

    for item in menu.all_items():
        if item.item_id in combo_updates:
            was_combo = item.is_combo
            item.is_combo = True
            item.combo_components = combo_updates[item.item_id]
            _record_prov(item, "combo_components", "Phase 1.2 structured fixed/selectable combo components")
            if not was_combo:
                corrections_applied.append(
                    f"Set is_combo=True and structured combo_components for '{item.item_id}' ({item.original_name})."
                )
        elif item.item_id in rice_combo_mains:
            main_name, main_diet = rice_combo_mains[item.item_id]
            if not any(g.group_id == "main_dish" for g in item.combo_components):
                item.combo_components.append(
                    _fixed_component(
                        "main_dish",
                        "Main Dish",
                        _normalise_key(main_name).replace(" ", "_"),
                        main_name,
                        main_diet,
                    )
                )
                _record_prov(item, "combo_components", "Phase 1.2 added fixed main dish component")

        # 3. Iced Tea ₹20 flavour surcharge as structured add-on
        if item.item_id == "iced_tea":
            item.base_price = Decimal("80.0")
            item.description = None
            item.addon_groups = [
                AddOnGroup(
                    group_id="flavour_surcharge",
                    name="Flavour Surcharge",
                    min_selections=0,
                    max_selections=1,
                    options=[
                        AddOnOption(
                            addon_id="any_flavour",
                            original_name="Any Flavour",
                            normalised_name="Any Flavour",
                            price_delta=Decimal("20.0"),
                            dietary_type=DietaryType.VEG,
                            availability=AvailabilityStatus.UNKNOWN,
                        )
                    ],
                )
            ]
            _record_prov(item, "addon_groups", "Phase 1.2 structured ₹20 Iced Tea flavour surcharge without inventing flavours")
            corrections_applied.append(
                "Structured ₹20 Iced Tea flavour surcharge as AddOnGroup on 'iced_tea' while preserving ₹80 base price."
            )

    # 4. Recompute category-aware & qualifier-aware duplicate detection
    all_items = menu.all_items()
    item_category_keys: dict[str, str] = {}
    for cat in menu.categories:
        cat_key = _normalise_key(cat.normalised_name) or cat.category_id
        for item in cat.items:
            item_category_keys[item.item_id] = cat_key
        for sub in cat.subcategories:
            for item in sub.items:
                item_category_keys[item.item_id] = cat_key

    menu.potential_duplicates = detect_potential_duplicates(all_items, category_keys=item_category_keys)
    # Remove stale POTENTIAL_DUPLICATE flags and keep only current ones
    menu.ambiguities = [
        flag
        for flag in menu.ambiguities
        if flag.issue_type != AmbiguityType.POTENTIAL_DUPLICATE
    ]
    for dup in menu.potential_duplicates:
        menu.ambiguities.append(
            AmbiguityFlag(
                flag_id=f"dup_{dup.item_id_a}_{dup.item_id_b}",
                item_id=dup.item_id_a,
                field_path="normalised_name",
                issue_type=AmbiguityType.POTENTIAL_DUPLICATE,
                description=f"Potential duplicate with '{dup.item_id_b}': {dup.reason}",
            )
        )

    # Keep menu in draft status and validate full schema
    menu.review_status = MenuReviewStatus.DRAFT
    validated = RestaurantMenu.model_validate(menu.model_dump())

    items_after = validated.all_items()
    combo_items = [i for i in items_after if i.is_combo]
    report = {
        "restaurant_id": validated.restaurant_id,
        "restaurant_name": validated.restaurant_name,
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "review_status": validated.review_status.value,
        "extraction_complete": validated.extraction_complete,
        "total_categories": len(validated.categories),
        "total_subcategories": sum(len(c.subcategories) for c in validated.categories),
        "total_items": len(items_after),
        "total_price_variants": sum(len(i.price_variants) for i in items_after),
        "total_combo_meals": len(combo_items),
        "total_addon_options": sum(len(o) for i in items_after for g in i.addon_groups for o in [g.options]),
        "items_missing_price": sum(1 for i in items_after if i.base_price is None and not i.price_variants),
        "items_unknown_allergens": sum(1 for i in items_after if i.allergen_info.status == AllergenStatus.UNKNOWN),
        "items_unknown_availability": sum(1 for i in items_after if i.availability == AvailabilityStatus.UNKNOWN),
        "potential_duplicates_count": len(validated.potential_duplicates),
        "unresolved_ambiguities_count": sum(1 for f in validated.ambiguities if not f.resolved),
        "corrections_applied": corrections_applied,
    }
    return validated, report


def main() -> int:
    menu_path = Path("datasets/processed/cafe-stories/menu.json")
    report_path = Path("datasets/processed/cafe-stories/quality_validation_report.json")

    menu = RestaurantMenu.model_validate_json(menu_path.read_text(encoding="utf-8"))
    validated, report = apply_cafe_stories_corrections(menu)

    menu_path.write_text(validated.model_dump_json(indent=2), encoding="utf-8")
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
