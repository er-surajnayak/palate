"""Change-set preview, explicit conflict resolution, approval, and atomic/idempotent application."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from backend.app.schemas.menu import (
    IdOrigin,
    MenuCategory,
    MenuReviewStatus,
    MenuSubcategory,
    RestaurantMenu,
    SourceReference,
)
from backend.app.schemas.updates import (
    ApprovalStatus,
    ChangeApplicationResult,
    ChangeType,
    MenuChangeSet,
    ResolutionAction,
)
from backend.app.services.ingestion.comparator import _diff_items
from backend.app.services.ingestion.identity import IndexedExistingItem
from backend.app.services.ingestion.manual_updates import (
    _find_item_location,
    _get_or_create_category,
    _slug,
)
from backend.app.services.ingestion.merger import _normalise_key


def _get_or_create_subcategory(
    cat: MenuCategory, subcategory_name: str
) -> MenuSubcategory:
    sub_norm = _normalise_key(subcategory_name)
    for sub in cat.subcategories:
        if _normalise_key(sub.normalised_name) == sub_norm or _normalise_key(sub.original_name) == sub_norm:
            return sub
    new_sub = MenuSubcategory(
        subcategory_id=f"{cat.category_id}_{_slug(subcategory_name)}",
        original_name=subcategory_name,
        normalised_name=subcategory_name,
        display_order=len(cat.subcategories),
        source=SourceReference(image_filename="change_set", page_number=1),
    )
    cat.subcategories.append(new_sub)
    return new_sub


def approve_change(change_set: MenuChangeSet, change_id: str) -> None:
    """Approve a single non-conflicting, non-ambiguous change item by change_id."""
    for chg in change_set.changes:
        if chg.change_id == change_id:
            if chg.change_type in {ChangeType.CONFLICT, ChangeType.AMBIGUOUS_MATCH} and chg.resolution_action is None:
                raise ValueError(
                    f"Change '{change_id}' ({chg.change_type.value}) requires explicit resolution via resolve_change_conflict() before approval."
                )
            chg.approval_status = ApprovalStatus.APPROVED
            return
    raise KeyError(f"Change '{change_id}' not found in change set.")


def reject_change(change_set: MenuChangeSet, change_id: str) -> None:
    """Reject a single change item by change_id."""
    for chg in change_set.changes:
        if chg.change_id == change_id:
            chg.approval_status = ApprovalStatus.REJECTED
            return
    raise KeyError(f"Change '{change_id}' not found in change set.")


def resolve_change_conflict(
    change_set: MenuChangeSet,
    change_id: str,
    action: ResolutionAction,
    selected_existing_item_id: str | None = None,
) -> None:
    """Explicitly resolve a CONFLICT or AMBIGUOUS_MATCH before application."""
    for chg in change_set.changes:
        if chg.change_id == change_id:
            if action == ResolutionAction.REJECT:
                chg.resolution_action = ResolutionAction.REJECT
                chg.approval_status = ApprovalStatus.REJECTED
                return
            if action == ResolutionAction.SELECT_EXISTING:
                target_id = selected_existing_item_id or chg.existing_item_id
                if not target_id:
                    raise ValueError("SELECT_EXISTING resolution requires selected_existing_item_id.")
                chg.resolution_action = ResolutionAction.SELECT_EXISTING
                chg.resolved_existing_item_id = target_id
                chg.approval_status = ApprovalStatus.APPROVED
                return
            if action == ResolutionAction.CREATE_DISTINCT:
                if chg.proposed_item is None:
                    raise ValueError("CREATE_DISTINCT resolution requires proposed_item.")
                chg.resolution_action = ResolutionAction.CREATE_DISTINCT
                chg.approval_status = ApprovalStatus.APPROVED
                return
    raise KeyError(f"Change '{change_id}' not found in change set.")


def approve_all_valid(change_set: MenuChangeSet) -> int:
    """Approve all non-conflicting, non-ambiguous NEW_ITEM and MODIFIED_ITEM changes."""
    approved = 0
    for chg in change_set.changes:
        if chg.change_type in {ChangeType.NEW_ITEM, ChangeType.MODIFIED_ITEM}:
            if chg.approval_status == ApprovalStatus.PENDING:
                chg.approval_status = ApprovalStatus.APPROVED
                approved += 1
    return approved


def _place_item(
    menu: RestaurantMenu,
    item,
    category_name: str,
    subcategory_name: str | None,
) -> None:
    cat = _get_or_create_category(menu, category_name)
    if subcategory_name:
        sub = _get_or_create_subcategory(cat, subcategory_name)
        sub.items.append(item)
    else:
        cat.items.append(item)


def _validate_menu_compatibility(
    existing_menu: RestaurantMenu,
    change_set: MenuChangeSet,
) -> str | None:
    if existing_menu.restaurant_id != change_set.restaurant_id:
        return (
            f"Restaurant ID mismatch: menu '{existing_menu.restaurant_id}' "
            f"vs change set '{change_set.restaurant_id}'."
        )
    if existing_menu.currency != change_set.base_currency:
        return (
            f"Currency mismatch: menu '{existing_menu.currency}' "
            f"vs change set '{change_set.base_currency}'."
        )
    if (
        existing_menu.revision != change_set.base_revision
        or existing_menu.compute_content_hash() != change_set.base_content_hash
    ):
        return "Stale change set: menu revision or content hash has changed since comparison."
    return None


def _execute_approved_changes(
    existing_menu: RestaurantMenu,
    change_set: MenuChangeSet,
) -> tuple[RestaurantMenu, int, int, int]:
    """Apply approved changes onto a deep copy of existing_menu and validate."""
    updated = existing_menu.model_copy(deep=True)
    applied_count = 0
    rejected_count = 0
    skipped_count = 0

    for chg in change_set.changes:
        if chg.approval_status == ApprovalStatus.REJECTED:
            rejected_count += 1
            continue
        if chg.approval_status != ApprovalStatus.APPROVED:
            skipped_count += 1
            continue
        if chg.change_type == ChangeType.UNCHANGED_ITEM:
            skipped_count += 1
            continue

        if chg.change_type in {ChangeType.CONFLICT, ChangeType.AMBIGUOUS_MATCH}:
            if chg.resolution_action is None:
                raise ValueError(
                    f"Change '{chg.change_id}' ({chg.change_type.value}) cannot be applied without explicit resolution_action."
                )
            if chg.resolution_action == ResolutionAction.SELECT_EXISTING:
                target_id = chg.resolved_existing_item_id
                if not target_id or chg.proposed_item is None:
                    raise ValueError(f"SELECT_EXISTING '{chg.change_id}' missing target ID or proposed_item.")
                src_cat, src_sub, idx, existing_item = _find_item_location(updated, target_id)
                indexed_existing = IndexedExistingItem(
                    item=existing_item,
                    category_id=src_cat.category_id,
                    category_name=src_cat.normalised_name,
                    subcategory_id=src_sub.subcategory_id if src_sub else None,
                    subcategory_name=src_sub.normalised_name if src_sub else None,
                )
                merged_item, field_changes = _diff_items(
                    indexed_existing,
                    chg.proposed_item,
                    chg.target_category_name or src_cat.normalised_name,
                    chg.target_subcategory_name or (src_sub.normalised_name if src_sub else None),
                )
                persisted = merged_item.model_copy(
                    deep=True,
                    update={"item_id": existing_item.item_id, "id_origin": IdOrigin.PERSISTENT},
                )
                moved = any(fc.field_path in {"category", "subcategory"} for fc in field_changes)
                if moved and chg.target_category_name:
                    if src_sub is not None:
                        src_sub.items.pop(idx)
                    else:
                        src_cat.items.pop(idx)
                    _place_item(
                        updated,
                        persisted,
                        chg.target_category_name,
                        chg.target_subcategory_name,
                    )
                else:
                    if src_sub is not None:
                        src_sub.items[idx] = persisted
                    else:
                        src_cat.items[idx] = persisted
                applied_count += 1
                continue
            if chg.resolution_action == ResolutionAction.CREATE_DISTINCT:
                if chg.proposed_item is None:
                    raise ValueError(f"CREATE_DISTINCT '{chg.change_id}' missing proposed_item.")
                existing_ids = {i.item_id for i in updated.all_items()}
                new_id = chg.proposed_item.item_id
                if new_id in existing_ids:
                    new_id = f"{new_id}_{uuid.uuid4().hex[:6]}"
                distinct_item = chg.proposed_item.model_copy(
                    deep=True,
                    update={"item_id": new_id, "id_origin": IdOrigin.PERSISTENT},
                )
                _place_item(
                    updated,
                    distinct_item,
                    chg.target_category_name or "Uncategorised",
                    chg.target_subcategory_name,
                )
                applied_count += 1
                continue

        if chg.change_type == ChangeType.NEW_ITEM:
            if chg.proposed_item is None:
                raise ValueError(f"NEW_ITEM '{chg.change_id}' missing proposed_item.")
            new_item = chg.proposed_item.model_copy(
                deep=True, update={"id_origin": IdOrigin.PERSISTENT}
            )
            _place_item(
                updated,
                new_item,
                chg.target_category_name or "Uncategorised",
                chg.target_subcategory_name,
            )
            applied_count += 1

        elif chg.change_type == ChangeType.MODIFIED_ITEM:
            if not chg.existing_item_id or chg.proposed_item is None:
                raise ValueError(f"MODIFIED_ITEM '{chg.change_id}' missing existing_item_id or proposed_item.")
            src_cat, src_sub, idx, _ = _find_item_location(updated, chg.existing_item_id)
            moved = any(fc.field_path in {"category", "subcategory"} for fc in chg.field_changes)
            persisted_item = chg.proposed_item.model_copy(
                deep=True, update={"id_origin": IdOrigin.PERSISTENT}
            )
            if moved and chg.target_category_name:
                if src_sub is not None:
                    src_sub.items.pop(idx)
                else:
                    src_cat.items.pop(idx)
                _place_item(
                    updated,
                    persisted_item,
                    chg.target_category_name,
                    chg.target_subcategory_name,
                )
            else:
                if src_sub is not None:
                    src_sub.items[idx] = persisted_item
                else:
                    src_cat.items[idx] = persisted_item
            applied_count += 1

        elif chg.change_type == ChangeType.REMOVAL_CANDIDATE:
            if not chg.existing_item_id:
                raise ValueError(f"REMOVAL_CANDIDATE '{chg.change_id}' missing existing_item_id.")
            src_cat, src_sub, idx, _ = _find_item_location(updated, chg.existing_item_id)
            if src_sub is not None:
                src_sub.items.pop(idx)
            else:
                src_cat.items.pop(idx)
            applied_count += 1

    updated.revision = existing_menu.revision + 1
    updated.review_status = MenuReviewStatus.DRAFT
    validated = RestaurantMenu.model_validate(updated.model_dump())
    return validated, applied_count, rejected_count, skipped_count


def preview_change_set(
    existing_menu: RestaurantMenu,
    change_set: MenuChangeSet,
) -> ChangeApplicationResult:
    """Preview approved changes without mutating existing_menu or marking change_set applied."""
    if err := _validate_menu_compatibility(existing_menu, change_set):
        return ChangeApplicationResult(success=False, preview_only=True, error=err)
    try:
        new_menu, applied_count, rejected_count, skipped_count = _execute_approved_changes(
            existing_menu, change_set
        )
        return ChangeApplicationResult(
            success=True,
            preview_only=True,
            applied_count=applied_count,
            rejected_count=rejected_count,
            skipped_count=skipped_count,
            new_menu=new_menu,
        )
    except Exception as exc:
        return ChangeApplicationResult(success=False, preview_only=True, error=str(exc))


def apply_change_set(
    existing_menu: RestaurantMenu,
    change_set: MenuChangeSet,
) -> ChangeApplicationResult:
    """Atomically and idempotently apply approved changes, producing a new draft revision."""
    if change_set.applied:
        return ChangeApplicationResult(success=True, already_applied=True, new_menu=None)

    if err := _validate_menu_compatibility(existing_menu, change_set):
        return ChangeApplicationResult(success=False, error=err)

    try:
        new_menu, applied_count, rejected_count, skipped_count = _execute_approved_changes(
            existing_menu, change_set
        )
    except Exception as exc:
        return ChangeApplicationResult(
            success=False,
            error=f"Atomic application failed; original menu preserved: {exc}",
        )

    if applied_count == 0:
        return ChangeApplicationResult(
            success=False,
            applied_count=0,
            rejected_count=rejected_count,
            skipped_count=skipped_count,
            error="No approved changes to apply. Approve at least one change before applying.",
        )

    change_set.applied = True
    change_set.applied_at = datetime.now(timezone.utc)
    change_set.applied_result_hash = new_menu.compute_content_hash()

    return ChangeApplicationResult(
        success=True,
        applied_count=applied_count,
        rejected_count=rejected_count,
        skipped_count=skipped_count,
        new_menu=new_menu,
    )
