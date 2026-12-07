"""Deterministic menu comparison engine producing structured MenuChangeSets."""

from __future__ import annotations

import uuid

from backend.app.schemas.menu import (
    AllergenStatus,
    AvailabilityStatus,
    DietaryType,
    MenuItem,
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
    normalise_name,
    preserve_addon_identities,
    preserve_combo_option_identities,
    preserve_variant_identities,
)


def _is_verified_field(item: MenuItem, field_path: str) -> bool:
    prov = item.field_provenance.get(field_path)
    return prov is not None and prov.verification_status in {
        VerificationStatus.VERIFIED,
        VerificationStatus.CORRECTED,
    }


def _find_incoming_conflicts(incoming_draft: RestaurantMenu) -> dict[tuple[str, str], list[MenuItem]]:
    """Detect conflicting definitions of the same item within the incoming draft (e.g., two files with different prices)."""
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
) -> tuple[MenuItem, list[FieldChange]]:
    """Compute field-level changes while preserving verified facts and stable IDs."""
    existing = existing_entry.item
    changes: list[FieldChange] = []

    # Preserve existing stable item_id
    merged = existing.model_copy(deep=True)

    # 1. Names
    if incoming.original_name != existing.original_name:
        if not _is_verified_field(existing, "original_name"):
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

    if incoming.normalised_name != existing.normalised_name:
        if not _is_verified_field(existing, "normalised_name"):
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

    # 2. Description (do not overwrite existing with None/omitted)
    if incoming.description is not None and incoming.description != existing.description:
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

    # 3. Base Price (do not overwrite existing price with None)
    if incoming.base_price is not None and incoming.base_price != existing.base_price:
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

    # 4. Category movement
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

    # 5. Dietary type (never overwrite known with UNKNOWN)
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

    # 6. Availability (never overwrite known with UNKNOWN)
    if (
        incoming.availability != AvailabilityStatus.UNKNOWN
        and incoming.availability != existing.availability
    ):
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

    # 7. Portion size
    if incoming.portion_size is not None and incoming.portion_size != existing.portion_size:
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

    # 8. Price variants (with stable variant_id preservation)
    if incoming.price_variants:
        aligned_vars = preserve_variant_identities(existing.price_variants, incoming.price_variants)
        if [v.model_dump() for v in aligned_vars] != [v.model_dump() for v in existing.price_variants]:
            changes.append(
                FieldChange(
                    field_path="price_variants",
                    previous_value=[{"id": v.variant_id, "label": v.label, "price": str(v.price)} for v in existing.price_variants],
                    proposed_value=[{"id": v.variant_id, "label": v.label, "price": str(v.price)} for v in aligned_vars],
                    affected_item_id=existing.item_id,
                    source=incoming.source,
                )
            )
            merged.price_variants = aligned_vars

    # 9. Add-ons (with stable addon_id preservation)
    if incoming.addon_groups:
        existing_addons = [o for g in existing.addon_groups for o in g.options]
        aligned_groups = [
            g.model_copy(update={"options": preserve_addon_identities(existing_addons, g.options)})
            for g in incoming.addon_groups
        ]
        if [g.model_dump() for g in aligned_groups] != [g.model_dump() for g in existing.addon_groups]:
            changes.append(
                FieldChange(
                    field_path="addon_groups",
                    previous_value=len(existing_addons),
                    proposed_value=sum(len(g.options) for g in aligned_groups),
                    affected_item_id=existing.item_id,
                    source=incoming.source,
                )
            )
            merged.addon_groups = aligned_groups

    # 10. Combos (with stable option_id preservation)
    if incoming.combo_components:
        existing_opts = [o for g in existing.combo_components for o in g.options]
        aligned_combos = [
            g.model_copy(update={"options": preserve_combo_option_identities(existing_opts, g.options)})
            for g in incoming.combo_components
        ]
        if [g.model_dump() for g in aligned_combos] != [g.model_dump() for g in existing.combo_components]:
            changes.append(
                FieldChange(
                    field_path="combo_components",
                    previous_value=len(existing.combo_components),
                    proposed_value=len(aligned_combos),
                    affected_item_id=existing.item_id,
                    source=incoming.source,
                )
            )
            merged.is_combo = True
            merged.combo_components = aligned_combos

    # 11. Ingredients & Allergens (never overwrite stated allergens with unknown)
    if incoming.ingredients and incoming.ingredients != existing.ingredients:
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

    if (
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

    return merged, changes


def compare_menus(
    existing_menu: RestaurantMenu,
    incoming_draft: RestaurantMenu,
    mode: IngestionMode = IngestionMode.MERGE_UPDATE,
) -> MenuChangeSet:
    """Compare an existing menu against an incoming draft and emit a structured MenuChangeSet."""
    if mode == IngestionMode.FULL_REPLACEMENT and not incoming_draft.extraction_complete:
        raise ValueError(
            "Cannot compute FULL_REPLACEMENT change set from an incomplete extraction."
        )

    matcher = MenuIdentityMatcher(existing_menu)
    conflicts = _find_incoming_conflicts(incoming_draft)
    seen_conflict_keys: set[tuple[str, str]] = set()
    matched_existing_ids: set[str] = set()
    changes: list[MenuChangeItem] = []

    def _process_incoming(item: MenuItem, category_name: str) -> None:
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
                        reason=f"Conflicting prices in uploaded inputs for '{item.original_name}': {', '.join(prices)}",
                        source=item.source,
                    )
                )
            return

        decision = matcher.match_item(item, category_name)
        if decision.status == "matched" and decision.matched is not None:
            ex_entry = decision.matched
            matched_existing_ids.add(ex_entry.item.item_id)
            merged_item, field_changes = _diff_items(ex_entry, item, category_name)
            if field_changes:
                changes.append(
                    MenuChangeItem(
                        change_id=f"chg_mod_{ex_entry.item.item_id}_{len(changes)+1}",
                        change_type=ChangeType.MODIFIED_ITEM,
                        item_id=ex_entry.item.item_id,
                        existing_item_id=ex_entry.item.item_id,
                        proposed_item=merged_item,
                        target_category_name=category_name,
                        field_changes=field_changes,
                        reason=decision.reason,
                        source=item.source,
                    )
                )
            else:
                changes.append(
                    MenuChangeItem(
                        change_id=f"chg_unch_{ex_entry.item.item_id}_{len(changes)+1}",
                        change_type=ChangeType.UNCHANGED_ITEM,
                        item_id=ex_entry.item.item_id,
                        existing_item_id=ex_entry.item.item_id,
                        target_category_name=category_name,
                        reason=decision.reason,
                        source=item.source,
                    )
                )
        elif decision.status == "ambiguous":
            changes.append(
                MenuChangeItem(
                    change_id=f"chg_amb_{item.item_id}_{len(changes)+1}",
                    change_type=ChangeType.AMBIGUOUS_MATCH,
                    item_id=item.item_id,
                    proposed_item=item,
                    target_category_name=category_name,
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
                    reason="New menu item not present in existing menu",
                    source=item.source,
                )
            )

    for cat in incoming_draft.categories:
        for item in cat.items:
            _process_incoming(item, cat.normalised_name)
        for sub in cat.subcategories:
            for item in sub.items:
                _process_incoming(item, cat.normalised_name)

    # In FULL_REPLACEMENT mode, missing existing items become removal candidates (never auto-deleted!)
    if mode == IngestionMode.FULL_REPLACEMENT:
        for entry in matcher.indexed:
            if entry.item.item_id not in matched_existing_ids and not entry.item.is_archived:
                changes.append(
                    MenuChangeItem(
                        change_id=f"chg_rem_{entry.item.item_id}_{len(changes)+1}",
                        change_type=ChangeType.REMOVAL_CANDIDATE,
                        item_id=entry.item.item_id,
                        existing_item_id=entry.item.item_id,
                        target_category_name=entry.category_name,
                        reason="Item present in existing menu but missing from full replacement upload",
                    )
                )

    return MenuChangeSet(
        change_set_id=f"cs_{uuid.uuid4().hex[:12]}",
        restaurant_id=existing_menu.restaurant_id,
        mode=mode,
        base_revision=existing_menu.revision,
        base_content_hash=existing_menu.compute_content_hash(),
        changes=changes,
    )
