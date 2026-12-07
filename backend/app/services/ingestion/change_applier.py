"""Change-set preview, approval, and atomic/idempotent application service."""

from __future__ import annotations

from datetime import datetime, timezone

from backend.app.schemas.menu import MenuReviewStatus, RestaurantMenu
from backend.app.schemas.updates import (
    ApprovalStatus,
    ChangeApplicationResult,
    ChangeType,
    MenuChangeSet,
)
from backend.app.services.ingestion.manual_updates import (
    _find_item_location,
    _get_or_create_category,
)


def approve_change(change_set: MenuChangeSet, change_id: str) -> None:
    """Approve a single change item by change_id."""
    for chg in change_set.changes:
        if chg.change_id == change_id:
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


def approve_all_valid(change_set: MenuChangeSet) -> int:
    """Approve all non-conflicting, non-ambiguous NEW_ITEM and MODIFIED_ITEM changes.

    CONFLICT, AMBIGUOUS_MATCH, and REMOVAL_CANDIDATE always require explicit human approval.
    """
    approved = 0
    for chg in change_set.changes:
        if chg.change_type in {ChangeType.NEW_ITEM, ChangeType.MODIFIED_ITEM}:
            if chg.approval_status == ApprovalStatus.PENDING:
                chg.approval_status = ApprovalStatus.APPROVED
                approved += 1
    return approved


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
        if chg.change_type in {ChangeType.CONFLICT, ChangeType.AMBIGUOUS_MATCH} and chg.proposed_item is None:
            raise ValueError(f"Cannot apply '{chg.change_id}': missing proposed_item.")

        if chg.change_type == ChangeType.NEW_ITEM:
            if chg.proposed_item is None:
                raise ValueError(f"NEW_ITEM '{chg.change_id}' missing proposed_item.")
            cat = _get_or_create_category(updated, chg.target_category_name or "Uncategorised")
            cat.items.append(chg.proposed_item.model_copy(deep=True))
            applied_count += 1

        elif chg.change_type in {ChangeType.MODIFIED_ITEM, ChangeType.AMBIGUOUS_MATCH, ChangeType.CONFLICT}:
            if chg.existing_item_id and chg.proposed_item is not None:
                src_cat, src_sub, idx, _ = _find_item_location(updated, chg.existing_item_id)
                cat_moved = any(fc.field_path == "category" for fc in chg.field_changes)
                if cat_moved and chg.target_category_name:
                    if src_sub is not None:
                        src_sub.items.pop(idx)
                    else:
                        src_cat.items.pop(idx)
                    dst_cat = _get_or_create_category(updated, chg.target_category_name)
                    dst_cat.items.append(chg.proposed_item.model_copy(deep=True))
                else:
                    if src_sub is not None:
                        src_sub.items[idx] = chg.proposed_item.model_copy(deep=True)
                    else:
                        src_cat.items[idx] = chg.proposed_item.model_copy(deep=True)
                applied_count += 1
            elif chg.proposed_item is not None:
                cat = _get_or_create_category(updated, chg.target_category_name or "Uncategorised")
                cat.items.append(chg.proposed_item.model_copy(deep=True))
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
    if (
        existing_menu.revision != change_set.base_revision
        or existing_menu.compute_content_hash() != change_set.base_content_hash
    ):
        return ChangeApplicationResult(
            success=False,
            preview_only=True,
            error="Stale change set: menu revision or content hash has changed since comparison.",
        )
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
        return ChangeApplicationResult(
            success=False,
            preview_only=True,
            error=str(exc),
        )


def apply_change_set(
    existing_menu: RestaurantMenu,
    change_set: MenuChangeSet,
) -> ChangeApplicationResult:
    """Atomically and idempotently apply approved changes, producing a new draft revision."""
    if change_set.applied:
        return ChangeApplicationResult(
            success=True,
            already_applied=True,
            new_menu=None,
        )

    if (
        existing_menu.revision != change_set.base_revision
        or existing_menu.compute_content_hash() != change_set.base_content_hash
    ):
        return ChangeApplicationResult(
            success=False,
            error="Stale change set: menu revision or content hash has changed since comparison.",
        )

    try:
        new_menu, applied_count, rejected_count, skipped_count = _execute_approved_changes(
            existing_menu, change_set
        )
    except Exception as exc:
        return ChangeApplicationResult(
            success=False,
            error=f"Atomic application failed; original menu preserved: {exc}",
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
