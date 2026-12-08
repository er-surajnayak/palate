"""Deterministic, typed manual and partial menu update engine (zero LLM calls)."""

from __future__ import annotations

import hashlib
import re

from backend.app.schemas.menu import (
    AllergenInfo,
    AllergenStatus,
    AvailabilityStatus,
    FieldProvenance,
    IdOrigin,
    MenuCategory,
    MenuItem,
    MenuReviewStatus,
    MenuSubcategory,
    RestaurantMenu,
    SourceReference,
    VerificationStatus,
)
from backend.app.services.ingestion.merger import _normalise_key
from backend.app.schemas.updates import (
    ArchiveItemOp,
    ChangeAvailabilityOp,
    CreateItemOp,
    EditAddOnsOp,
    EditCombosOp,
    EditVariantsOp,
    ManualUpdateOp,
    MoveCategoryOp,
    RenameItemOp,
    RestoreItemOp,
    UpdateItemDetailsOp,
    UpdatePriceOp,
)


def _slug(text: str) -> str:
    """Generate a deterministic, collision-free ID slug supporting Unicode category/subcategory names."""
    norm = _normalise_key(text)
    ascii_part = re.sub(r"[^a-z0-9]+", "_", norm).strip("_")
    if ascii_part:
        return ascii_part
    if norm:
        return f"u_{hashlib.sha1(norm.encode('utf-8')).hexdigest()[:10]}"
    return "cat"


def _find_item_location(
    menu: RestaurantMenu, item_id: str
) -> tuple[MenuCategory, MenuSubcategory | None, int, MenuItem]:
    for cat in menu.categories:
        for idx, item in enumerate(cat.items):
            if item.item_id == item_id:
                return cat, None, idx, item
        for sub in cat.subcategories:
            for idx, item in enumerate(sub.items):
                if item.item_id == item_id:
                    return cat, sub, idx, item
    raise KeyError(f"Item '{item_id}' not found in menu.")


def _get_or_create_category(menu: RestaurantMenu, category_name: str) -> MenuCategory:
    target_norm = _normalise_key(category_name)
    for cat in menu.categories:
        if _normalise_key(cat.normalised_name) == target_norm or _normalise_key(cat.original_name) == target_norm:
            return cat
    new_cat = MenuCategory(
        category_id=f"cat_{_slug(category_name)}",
        original_name=category_name,
        normalised_name=category_name,
        display_order=len(menu.categories),
        source=SourceReference(image_filename="manual_update", page_number=1),
    )
    menu.categories.append(new_cat)
    return new_cat


def _mark_prov(item: MenuItem, field_path: str, note: str | None) -> None:
    item.field_provenance[field_path] = FieldProvenance(
        source=item.source,
        verification_status=VerificationStatus.CORRECTED,
        inferred_by_ai=False,
        notes=note or "Manual update",
    )


def apply_manual_operations(
    existing_menu: RestaurantMenu,
    operations: list[ManualUpdateOp],
) -> RestaurantMenu:
    """Atomically apply one or more typed manual operations to a copy of existing_menu."""
    if not operations:
        raise ValueError("At least one manual operation is required.")

    updated = existing_menu.model_copy(deep=True)

    for op in operations:
        if isinstance(op, CreateItemOp):
            cat = _get_or_create_category(updated, op.category_name)
            if op.subcategory_name:
                sub_norm = _normalise_key(op.subcategory_name)
                sub = next(
                    (s for s in cat.subcategories if _normalise_key(s.normalised_name) == sub_norm),
                    None,
                )
                if sub is None:
                    sub = MenuSubcategory(
                        subcategory_id=f"{cat.category_id}_{_slug(op.subcategory_name)}",
                        original_name=op.subcategory_name,
                        normalised_name=op.subcategory_name,
                        display_order=len(cat.subcategories),
                    )
                    cat.subcategories.append(sub)
                sub.items.append(op.item.model_copy(deep=True, update={"id_origin": IdOrigin.PERSISTENT}))
            else:
                cat.items.append(op.item.model_copy(deep=True, update={"id_origin": IdOrigin.PERSISTENT}))

        elif isinstance(op, UpdatePriceOp):
            _, _, _, item = _find_item_location(updated, op.item_id)
            if op.variant_id:
                var = next((v for v in item.price_variants if v.variant_id == op.variant_id), None)
                if var is None:
                    raise KeyError(f"Variant '{op.variant_id}' not found on item '{op.item_id}'.")
                var.price = op.new_price
                _mark_prov(item, f"price_variants.{op.variant_id}", op.note)
            else:
                item.base_price = op.new_price
                _mark_prov(item, "base_price", op.note)

        elif isinstance(op, ChangeAvailabilityOp):
            _, _, _, item = _find_item_location(updated, op.item_id)
            item.availability = op.availability
            _mark_prov(item, "availability", op.note)

        elif isinstance(op, RenameItemOp):
            _, _, _, item = _find_item_location(updated, op.item_id)
            item.original_name = op.new_original_name
            item.normalised_name = op.new_normalised_name or op.new_original_name
            _mark_prov(item, "original_name", op.note)
            _mark_prov(item, "normalised_name", op.note)

        elif isinstance(op, MoveCategoryOp):
            src_cat, src_sub, idx, item = _find_item_location(updated, op.item_id)
            if src_sub is not None:
                src_sub.items.pop(idx)
            else:
                src_cat.items.pop(idx)

            dst_cat = _get_or_create_category(updated, op.target_category_name)
            if op.target_subcategory_name:
                sub_norm = _normalise_key(op.target_subcategory_name)
                dst_sub = next(
                    (s for s in dst_cat.subcategories if _normalise_key(s.normalised_name) == sub_norm),
                    None,
                )
                if dst_sub is None:
                    dst_sub = MenuSubcategory(
                        subcategory_id=f"{dst_cat.category_id}_{_slug(op.target_subcategory_name)}",
                        original_name=op.target_subcategory_name,
                        normalised_name=op.target_subcategory_name,
                        display_order=len(dst_cat.subcategories),
                    )
                    dst_cat.subcategories.append(dst_sub)
                dst_sub.items.append(item)
            else:
                dst_cat.items.append(item)
            _mark_prov(item, "category", op.note)

        elif isinstance(op, EditVariantsOp):
            _, _, _, item = _find_item_location(updated, op.item_id)
            item.price_variants = [v.model_copy(deep=True) for v in op.price_variants]
            _mark_prov(item, "price_variants", op.note)

        elif isinstance(op, EditAddOnsOp):
            _, _, _, item = _find_item_location(updated, op.item_id)
            item.addon_groups = [g.model_copy(deep=True) for g in op.addon_groups]
            _mark_prov(item, "addon_groups", op.note)

        elif isinstance(op, EditCombosOp):
            _, _, _, item = _find_item_location(updated, op.item_id)
            item.is_combo = op.is_combo
            item.combo_components = [g.model_copy(deep=True) for g in op.combo_components]
            _mark_prov(item, "combo_components", op.note)

        elif isinstance(op, ArchiveItemOp):
            _, _, _, item = _find_item_location(updated, op.item_id)
            item.is_archived = True
            item.availability = AvailabilityStatus.UNAVAILABLE
            _mark_prov(item, "is_archived", op.note)

        elif isinstance(op, RestoreItemOp):
            _, _, _, item = _find_item_location(updated, op.item_id)
            item.is_archived = False
            if op.availability is not None:
                item.availability = op.availability
            _mark_prov(item, "is_archived", op.note)

        elif isinstance(op, UpdateItemDetailsOp):
            _, _, _, item = _find_item_location(updated, op.item_id)
            cleared = set(op.explicitly_cleared_fields)
            if "description" in cleared:
                item.description = None
                _mark_prov(item, "description", op.note)
            elif op.description is not None:
                item.description = op.description
                _mark_prov(item, "description", op.note)

            if "portion_size" in cleared:
                item.portion_size = None
                _mark_prov(item, "portion_size", op.note)
            elif op.portion_size is not None:
                item.portion_size = op.portion_size
                _mark_prov(item, "portion_size", op.note)

            if op.dietary_type is not None:
                item.dietary_type = op.dietary_type
                _mark_prov(item, "dietary_type", op.note)

            if "ingredients" in cleared:
                item.ingredients = []
                _mark_prov(item, "ingredients", op.note)
            elif op.ingredients is not None:
                item.ingredients = op.ingredients
                _mark_prov(item, "ingredients", op.note)

            if "allergen_info" in cleared:
                item.allergen_info = AllergenInfo(status=AllergenStatus.UNKNOWN, declared_allergens=[])
                _mark_prov(item, "allergen_info", op.note)
            elif op.allergen_info is not None:
                item.allergen_info = op.allergen_info
                _mark_prov(item, "allergen_info", op.note)

    updated.revision = existing_menu.revision + 1
    updated.review_status = MenuReviewStatus.DRAFT
    return RestaurantMenu.model_validate(updated.model_dump())


def apply_manual_operation(
    existing_menu: RestaurantMenu,
    operation: ManualUpdateOp,
) -> RestaurantMenu:
    """Apply a single typed manual operation atomically."""
    return apply_manual_operations(existing_menu, [operation])
