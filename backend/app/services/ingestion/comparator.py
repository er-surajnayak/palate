"""Deterministic menu comparison engine producing structured MenuChangeSets."""

from __future__ import annotations

import uuid

from backend.app.schemas.menu import (
    AddOnGroup,
    AllergenInfo,
    AllergenStatus,
    AvailabilityStatus,
    ComboComponentGroup,
    DietaryType,
    FieldProvenance,
    MenuItem,
    PriceVariant,
    RestaurantMenu,
    VerificationStatus,
)
from backend.app.schemas.updates import (
    ChangeType,
    FieldChange,
    IngestionMode,
    MenuChangeItem,
    MenuChangeSet,
)
from backend.app.services.ingestion.identity import (
    IndexedExistingItem,
    MenuIdentityMatcher,
    merge_addon_groups,
    merge_combo_components,
    merge_price_variants,
    normalise_name,
)


def _is_verified_field(item: MenuItem, field_path: str) -> bool:
    prov = item.field_provenance.get(field_path)
    return prov is not None and prov.verification_status in {
        VerificationStatus.VERIFIED,
        VerificationStatus.CORRECTED,
    }


def _mark_unverified_provenance(item: MenuItem, field_path: str, incoming: MenuItem) -> None:
    """Ensure changed values never retain stale VERIFIED provenance metadata."""
    item.field_provenance[field_path] = FieldProvenance(
        source=incoming.source,
        verification_status=VerificationStatus.UNVERIFIED,
        inferred_by_ai=False,
        notes="Updated by menu comparison; requires re-verification",
    )


def _serialize_variants(variants: list[PriceVariant]) -> list[dict]:
    return [
        {
            "variant_id": v.variant_id,
            "label": v.label,
            "price": str(v.price),
            "portion_size": v.portion_size,
            "preparation": v.preparation,
            "dietary_type": v.dietary_type.value if v.dietary_type else None,
        }
        for v in variants
    ]


def _serialize_addons(groups: list[AddOnGroup]) -> list[dict]:
    return [
        {
            "group_id": g.group_id,
            "name": g.name,
            "options": [
                {
                    "addon_id": o.addon_id,
                    "name": o.original_name,
                    "price_delta": str(o.price_delta) if o.price_delta is not None else None,
                }
                for o in g.options
            ],
        }
        for g in groups
    ]


def _serialize_combos(groups: list[ComboComponentGroup]) -> list[dict]:
    return [
        {
            "group_id": g.group_id,
            "name": g.name,
            "min_selections": g.min_selections,
            "max_selections": g.max_selections,
            "options": [
                {
                    "option_id": o.option_id,
                    "name": o.original_name,
                    "price_delta": str(o.price_delta) if o.price_delta is not None else None,
                }
                for o in g.options
            ],
        }
        for g in groups
    ]


def _find_incoming_conflicts(
    incoming_draft: RestaurantMenu,
) -> dict[tuple[str, str], list[MenuItem]]:
    """Detect conflicting definitions of the same item within the incoming draft."""
    grouped: dict[tuple[str, str], list[MenuItem]] = {}
    for cat in incoming_draft.categories:
        cat_key = normalise_name(cat.normalised_name)
        for item in cat.items:
            grouped.setdefault((cat_key, normalise_name(item.normalised_name)), []).append(item)
        for sub in cat.subcategories:
            for item in sub.items:
                grouped.setdefault((cat_key, normalise_name(item.normalised_name)), []).append(item)

    conflicts: dict[tuple[str, str], list[MenuItem]] = {}
    for key, items in grouped.items():
        if len(items) <= 1:
            continue
        prices = {i.base_price for i in items if i.base_price is not None}
        if len(prices) > 1:
            conflicts[key] = items
    return conflicts


def _diff_items(
    existing_entry: IndexedExistingItem,
    incoming: MenuItem,
    incoming_category_name: str,
    incoming_subcategory_name: str | None = None,
) -> tuple[MenuItem, list[FieldChange]]:
    """Compute field-level changes non-destructively while protecting verified facts."""
    existing = existing_entry.item
    changes: list[FieldChange] = []
    cleared = set(incoming.explicitly_cleared_fields)

    merged = existing.model_copy(deep=True)
    merged.explicitly_cleared_fields = []

    # 1. Names
    if incoming.original_name != existing.original_name and not _is_verified_field(existing, "original_name"):
        changes.append(
            FieldChange(
                field_path="original_name",
                previous_value=existing.original_name,
                proposed_value=incoming.original_name,
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        merged.original_name = incoming.original_name
        _mark_unverified_provenance(merged, "original_name", incoming)

    if incoming.normalised_name != existing.normalised_name and not _is_verified_field(existing, "normalised_name"):
        changes.append(
            FieldChange(
                field_path="normalised_name",
                previous_value=existing.normalised_name,
                proposed_value=incoming.normalised_name,
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        merged.normalised_name = incoming.normalised_name
        _mark_unverified_provenance(merged, "normalised_name", incoming)

    # 2. Description (omitted vs explicitly cleared)
    if "description" in cleared and existing.description is not None and not _is_verified_field(existing, "description"):
        changes.append(
            FieldChange(
                field_path="description",
                previous_value=existing.description,
                proposed_value=None,
                affected_item_id=existing.item_id,
                source=incoming.source,
                explicitly_cleared=True,
            )
        )
        merged.description = None
        _mark_unverified_provenance(merged, "description", incoming)
    elif incoming.description is not None and incoming.description != existing.description:
        changes.append(
            FieldChange(
                field_path="description",
                previous_value=existing.description,
                proposed_value=incoming.description,
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        merged.description = incoming.description
        _mark_unverified_provenance(merged, "description", incoming)

    # 3. Base Price
    if incoming.base_price is not None and incoming.base_price != existing.base_price and not _is_verified_field(existing, "base_price"):
        changes.append(
            FieldChange(
                field_path="base_price",
                previous_value=str(existing.base_price) if existing.base_price is not None else None,
                proposed_value=str(incoming.base_price),
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        merged.base_price = incoming.base_price
        _mark_unverified_provenance(merged, "base_price", incoming)

    # 4. Category & Subcategory hierarchy movements
    if normalise_name(incoming_category_name) != normalise_name(existing_entry.category_name):
        changes.append(
            FieldChange(
                field_path="category",
                previous_value=existing_entry.category_name,
                proposed_value=incoming_category_name,
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        _mark_unverified_provenance(merged, "category", incoming)

    if incoming_subcategory_name is not None and (
        existing_entry.subcategory_name is None
        or normalise_name(incoming_subcategory_name) != normalise_name(existing_entry.subcategory_name)
    ):
        changes.append(
            FieldChange(
                field_path="subcategory",
                previous_value=existing_entry.subcategory_name,
                proposed_value=incoming_subcategory_name,
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        _mark_unverified_provenance(merged, "subcategory", incoming)

    # 5. Dietary type (protect verified dietary info; never overwrite known with UNKNOWN)
    if (
        incoming.dietary_type != DietaryType.UNKNOWN
        and incoming.dietary_type != existing.dietary_type
        and not _is_verified_field(existing, "dietary_type")
    ):
        changes.append(
            FieldChange(
                field_path="dietary_type",
                previous_value=existing.dietary_type.value,
                proposed_value=incoming.dietary_type.value,
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        merged.dietary_type = incoming.dietary_type
        _mark_unverified_provenance(merged, "dietary_type", incoming)

    # 6. Availability
    if incoming.availability != AvailabilityStatus.UNKNOWN and incoming.availability != existing.availability:
        changes.append(
            FieldChange(
                field_path="availability",
                previous_value=existing.availability.value,
                proposed_value=incoming.availability.value,
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        merged.availability = incoming.availability
        _mark_unverified_provenance(merged, "availability", incoming)

    # 7. Portion size (omitted vs explicitly cleared)
    if "portion_size" in cleared and existing.portion_size is not None:
        changes.append(
            FieldChange(
                field_path="portion_size",
                previous_value=existing.portion_size,
                proposed_value=None,
                affected_item_id=existing.item_id,
                source=incoming.source,
                explicitly_cleared=True,
            )
        )
        merged.portion_size = None
        _mark_unverified_provenance(merged, "portion_size", incoming)
    elif incoming.portion_size is not None and incoming.portion_size != existing.portion_size:
        changes.append(
            FieldChange(
                field_path="portion_size",
                previous_value=existing.portion_size,
                proposed_value=incoming.portion_size,
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        merged.portion_size = incoming.portion_size
        _mark_unverified_provenance(merged, "portion_size", incoming)

    # 8. Non-destructive Price Variants merge (preserves omitted existing variants)
    if incoming.price_variants:
        merged_vars = merge_price_variants(existing.price_variants, incoming.price_variants)
        if _serialize_variants(merged_vars) != _serialize_variants(existing.price_variants):
            changes.append(
                FieldChange(
                    field_path="price_variants",
                    previous_value=_serialize_variants(existing.price_variants),
                    proposed_value=_serialize_variants(merged_vars),
                    affected_item_id=existing.item_id,
                    source=incoming.source,
                )
            )
            merged.price_variants = merged_vars
            _mark_unverified_provenance(merged, "price_variants", incoming)

    # 9. Non-destructive Add-ons merge (actual previous/proposed values, not counts)
    if incoming.addon_groups:
        merged_addons = merge_addon_groups(existing.addon_groups, incoming.addon_groups)
        if _serialize_addons(merged_addons) != _serialize_addons(existing.addon_groups):
            changes.append(
                FieldChange(
                    field_path="addon_groups",
                    previous_value=_serialize_addons(existing.addon_groups),
                    proposed_value=_serialize_addons(merged_addons),
                    affected_item_id=existing.item_id,
                    source=incoming.source,
                )
            )
            merged.addon_groups = merged_addons
            _mark_unverified_provenance(merged, "addon_groups", incoming)

    # 10. Non-destructive Combos merge (actual previous/proposed values, not counts)
    if incoming.combo_components:
        merged_combos = merge_combo_components(existing.combo_components, incoming.combo_components)
        if _serialize_combos(merged_combos) != _serialize_combos(existing.combo_components):
            changes.append(
                FieldChange(
                    field_path="combo_components",
                    previous_value=_serialize_combos(existing.combo_components),
                    proposed_value=_serialize_combos(merged_combos),
                    affected_item_id=existing.item_id,
                    source=incoming.source,
                )
            )
            merged.is_combo = True
            merged.combo_components = merged_combos
            _mark_unverified_provenance(merged, "combo_components", incoming)

    # 11. Ingredients (omitted vs explicitly cleared)
    if "ingredients" in cleared and existing.ingredients:
        changes.append(
            FieldChange(
                field_path="ingredients",
                previous_value=existing.ingredients,
                proposed_value=[],
                affected_item_id=existing.item_id,
                source=incoming.source,
                explicitly_cleared=True,
            )
        )
        merged.ingredients = []
        _mark_unverified_provenance(merged, "ingredients", incoming)
    elif incoming.ingredients and incoming.ingredients != existing.ingredients:
        changes.append(
            FieldChange(
                field_path="ingredients",
                previous_value=existing.ingredients,
                proposed_value=incoming.ingredients,
                affected_item_id=existing.item_id,
                source=incoming.source,
            )
        )
        merged.ingredients = incoming.ingredients
        _mark_unverified_provenance(merged, "ingredients", incoming)

    # 12. Allergens (protect verified allergen info; never overwrite stated with unknown)
    if not _is_verified_field(existing, "allergen_info"):
        if "allergen_info" in cleared and existing.allergen_info.status != AllergenStatus.UNKNOWN:
            cleared_info = AllergenInfo(status=AllergenStatus.UNKNOWN, declared_allergens=[])
            changes.append(
                FieldChange(
                    field_path="allergen_info",
                    previous_value=existing.allergen_info.model_dump(),
                    proposed_value=cleared_info.model_dump(),
                    affected_item_id=existing.item_id,
                    source=incoming.source,
                    explicitly_cleared=True,
                )
            )
            merged.allergen_info = cleared_info
            _mark_unverified_provenance(merged, "allergen_info", incoming)
        elif (
            incoming.allergen_info.status != AllergenStatus.UNKNOWN
            and incoming.allergen_info.model_dump() != existing.allergen_info.model_dump()
        ):
            changes.append(
                FieldChange(
                    field_path="allergen_info",
                    previous_value=existing.allergen_info.model_dump(),
                    proposed_value=incoming.allergen_info.model_dump(),
                    affected_item_id=existing.item_id,
                    source=incoming.source,
                )
            )
            merged.allergen_info = incoming.allergen_info
            _mark_unverified_provenance(merged, "allergen_info", incoming)

    return merged, changes


def compare_menus(
    existing_menu: RestaurantMenu,
    incoming_draft: RestaurantMenu,
    mode: IngestionMode = IngestionMode.MERGE_UPDATE,
) -> MenuChangeSet:
    """Compare an existing menu against an incoming draft and emit a structured MenuChangeSet."""
    if existing_menu.restaurant_id != incoming_draft.restaurant_id:
        raise ValueError(
            f"Restaurant ID mismatch: existing '{existing_menu.restaurant_id}' vs incoming '{incoming_draft.restaurant_id}'."
        )
    if existing_menu.currency != incoming_draft.currency:
        raise ValueError(
            f"Currency mismatch: existing '{existing_menu.currency}' vs incoming '{incoming_draft.currency}'."
        )
    if mode == IngestionMode.FULL_REPLACEMENT and not incoming_draft.extraction_complete:
        raise ValueError(
            "Cannot compute FULL_REPLACEMENT change set from an incomplete extraction."
        )

    matcher = MenuIdentityMatcher(existing_menu)
    conflicts = _find_incoming_conflicts(incoming_draft)
    seen_conflict_keys: set[tuple[str, str]] = set()
    claimed_existing_items: dict[str, int] = {}  # existing_item_id -> index in changes
    changes: list[MenuChangeItem] = []

    def _process_incoming(
        item: MenuItem,
        category_name: str,
        subcategory_name: str | None = None,
    ) -> None:
        key = (normalise_name(category_name), normalise_name(item.normalised_name))
        if key in conflicts:
            if key not in seen_conflict_keys:
                seen_conflict_keys.add(key)
                conflicting_items = conflicts[key]
                prices = [str(ci.base_price) for ci in conflicting_items if ci.base_price is not None]
                changes.append(
                    MenuChangeItem(
                        change_id=f"chg_conflict_{len(changes)+1}",
                        change_type=ChangeType.CONFLICT,
                        item_id=item.item_id,
                        proposed_item=item,
                        target_category_name=category_name,
                        target_subcategory_name=subcategory_name,
                        reason=f"Conflicting prices in uploaded inputs for '{item.original_name}': {', '.join(prices)}",
                        source=item.source,
                    )
                )
            return

        decision = matcher.match_item(item, category_name, subcategory_name)
        if decision.status == "matched" and decision.matched is not None:
            ex_entry = decision.matched
            ex_id = ex_entry.item.item_id

            # Enforce 1-to-1 identity matching: flag multiple incoming records targeting same existing item
            if ex_id in claimed_existing_items:
                prev_idx = claimed_existing_items[ex_id]
                prev_chg = changes[prev_idx]
                if prev_chg.change_type != ChangeType.CONFLICT:
                    changes[prev_idx] = prev_chg.model_copy(
                        update={
                            "change_type": ChangeType.CONFLICT,
                            "candidate_item_ids": [ex_id],
                            "reason": f"Multiple incoming items matched existing item '{ex_id}'",
                        }
                    )
                changes.append(
                    MenuChangeItem(
                        change_id=f"chg_conflict_dup_{ex_id}_{len(changes)+1}",
                        change_type=ChangeType.CONFLICT,
                        item_id=item.item_id,
                        existing_item_id=ex_id,
                        proposed_item=item,
                        target_category_name=category_name,
                        target_subcategory_name=subcategory_name,
                        candidate_item_ids=[ex_id],
                        reason=f"Multiple incoming items matched existing item '{ex_id}'",
                        source=item.source,
                    )
                )
                return

            merged_item, field_changes = _diff_items(
                ex_entry, item, category_name, subcategory_name
            )
            if field_changes:
                chg = MenuChangeItem(
                    change_id=f"chg_mod_{ex_id}_{len(changes)+1}",
                    change_type=ChangeType.MODIFIED_ITEM,
                    item_id=ex_id,
                    existing_item_id=ex_id,
                    proposed_item=merged_item,
                    target_category_name=category_name,
                    target_subcategory_name=subcategory_name,
                    field_changes=field_changes,
                    reason=decision.reason,
                    source=item.source,
                )
            else:
                chg = MenuChangeItem(
                    change_id=f"chg_unch_{ex_id}_{len(changes)+1}",
                    change_type=ChangeType.UNCHANGED_ITEM,
                    item_id=ex_id,
                    existing_item_id=ex_id,
                    target_category_name=category_name,
                    target_subcategory_name=subcategory_name,
                    reason=decision.reason,
                    source=item.source,
                )
            claimed_existing_items[ex_id] = len(changes)
            changes.append(chg)

        elif decision.status == "ambiguous":
            changes.append(
                MenuChangeItem(
                    change_id=f"chg_amb_{item.item_id}_{len(changes)+1}",
                    change_type=ChangeType.AMBIGUOUS_MATCH,
                    item_id=item.item_id,
                    proposed_item=item,
                    target_category_name=category_name,
                    target_subcategory_name=subcategory_name,
                    candidate_item_ids=[c.item.item_id for c in decision.candidates],
                    reason=decision.reason,
                    source=item.source,
                )
            )
        else:
            changes.append(
                MenuChangeItem(
                    change_id=f"chg_new_{item.item_id}_{len(changes)+1}",
                    change_type=ChangeType.NEW_ITEM,
                    item_id=item.item_id,
                    proposed_item=item,
                    target_category_name=category_name,
                    target_subcategory_name=subcategory_name,
                    reason="New menu item not present in existing menu",
                    source=item.source,
                )
            )

    for cat in incoming_draft.categories:
        for item in cat.items:
            _process_incoming(item, cat.normalised_name, None)
        for sub in cat.subcategories:
            for item in sub.items:
                _process_incoming(item, cat.normalised_name, sub.normalised_name)

    if mode == IngestionMode.FULL_REPLACEMENT:
        for entry in matcher.indexed:
            if entry.item.item_id not in claimed_existing_items and not entry.item.is_archived:
                changes.append(
                    MenuChangeItem(
                        change_id=f"chg_rem_{entry.item.item_id}_{len(changes)+1}",
                        change_type=ChangeType.REMOVAL_CANDIDATE,
                        item_id=entry.item.item_id,
                        existing_item_id=entry.item.item_id,
                        target_category_name=entry.category_name,
                        target_subcategory_name=entry.subcategory_name,
                        reason="Item present in existing menu but missing from full replacement upload",
                    )
                )

    return MenuChangeSet(
        change_set_id=f"cs_{uuid.uuid4().hex[:12]}",
        restaurant_id=existing_menu.restaurant_id,
        base_currency=existing_menu.currency,
        mode=mode,
        base_revision=existing_menu.revision,
        base_content_hash=existing_menu.compute_content_hash(),
        changes=changes,
    )
