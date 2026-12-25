"""Change-set review, conflict resolution, preview, and atomic application routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.schemas import (
    ChangeSetRecordResponse,
    ResolveConflictRequest,
    RevisionSummaryResponse,
)
from backend.app.auth.dependencies import (
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_restaurant_role,
)
from backend.app.db.models import MenuChangeSetRecord
from backend.app.schemas.menu import RestaurantMenu
from backend.app.schemas.updates import ChangeApplicationResult, MenuChangeSet
from backend.app.services.ingestion.change_applier import (
    approve_all_valid,
    approve_change,
    preview_change_set,
    reject_change,
    resolve_change_conflict,
)
from backend.app.services.persistence import MenuLifecycleService

router = APIRouter(
    prefix="/restaurants/{restaurant_id}/menus/{menu_id}/change-sets",
    tags=["change-sets"],
)


def _to_response(rec) -> ChangeSetRecordResponse:
    return ChangeSetRecordResponse(
        id=rec.id,
        restaurant_id=rec.restaurant_id,
        menu_id=rec.menu_id,
        base_revision_number=rec.base_revision_number,
        base_content_hash=rec.base_content_hash,
        mode=rec.mode,
        applied=rec.applied,
        resulting_revision_id=rec.resulting_revision_id,
        change_set=MenuChangeSet.model_validate(rec.payload),
    )


@router.get("", response_model=list[ChangeSetRecordResponse])
def list_change_sets(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    rows = session.scalars(
        select(MenuChangeSetRecord)
        .where(
            MenuChangeSetRecord.restaurant_id == restaurant_id,
            MenuChangeSetRecord.menu_id == menu_id,
        )
        .order_by(MenuChangeSetRecord.created_at.desc())
        .limit(50)
    )
    return [_to_response(r) for r in rows]


@router.get("/{change_set_id}", response_model=ChangeSetRecordResponse)
def get_change_set(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    change_set_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    rec = svc.change_sets.get(restaurant_id=restaurant_id, menu_id=menu_id, change_set_id=change_set_id)
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change set not found.")
    return _to_response(rec)


@router.get("/{change_set_id}/preview", response_model=ChangeApplicationResult)
def preview(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    change_set_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    menu = svc.menus.get(restaurant_id=restaurant_id, menu_id=menu_id)
    rec = svc.change_sets.get(restaurant_id=restaurant_id, menu_id=menu_id, change_set_id=change_set_id)
    if menu is None or menu.current_draft_revision_id is None or rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft menu or change set not found.")
    draft_rev = svc.revisions.get_by_id(
        restaurant_id=restaurant_id, menu_id=menu_id, revision_id=menu.current_draft_revision_id
    )
    existing = RestaurantMenu.model_validate(draft_rev.snapshot)
    cs = MenuChangeSet.model_validate(rec.payload)
    return preview_change_set(existing, cs)


@router.post("/{change_set_id}/approve-all", response_model=ChangeSetRecordResponse)
def approve_all(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    change_set_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    rec = svc.change_sets.get(
        restaurant_id=restaurant_id, menu_id=menu_id, change_set_id=change_set_id, for_update=True
    )
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change set not found.")
    if rec.applied:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Change set has already been applied.")
    cs = MenuChangeSet.model_validate(rec.payload)
    approve_all_valid(cs)
    rec.payload = cs.model_dump(mode="json")
    session.flush()
    return _to_response(rec)


@router.post("/{change_set_id}/changes/{change_id}/approve", response_model=ChangeSetRecordResponse)
def approve_one(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    change_set_id: uuid.UUID,
    change_id: str,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    rec = svc.change_sets.get(
        restaurant_id=restaurant_id, menu_id=menu_id, change_set_id=change_set_id, for_update=True
    )
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change set not found.")
    if rec.applied:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Change set has already been applied.")
    cs = MenuChangeSet.model_validate(rec.payload)
    approve_change(cs, change_id)
    rec.payload = cs.model_dump(mode="json")
    session.flush()
    return _to_response(rec)


@router.post("/{change_set_id}/changes/{change_id}/reject", response_model=ChangeSetRecordResponse)
def reject_one(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    change_set_id: uuid.UUID,
    change_id: str,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    rec = svc.change_sets.get(
        restaurant_id=restaurant_id, menu_id=menu_id, change_set_id=change_set_id, for_update=True
    )
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change set not found.")
    if rec.applied:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Change set has already been applied.")
    cs = MenuChangeSet.model_validate(rec.payload)
    reject_change(cs, change_id)
    rec.payload = cs.model_dump(mode="json")
    session.flush()
    return _to_response(rec)


@router.post("/{change_set_id}/changes/{change_id}/resolve", response_model=ChangeSetRecordResponse)
def resolve_one(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    change_set_id: uuid.UUID,
    change_id: str,
    body: ResolveConflictRequest,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    rec = svc.change_sets.get(
        restaurant_id=restaurant_id, menu_id=menu_id, change_set_id=change_set_id, for_update=True
    )
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Change set not found.")
    if rec.applied:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Change set has already been applied.")
    cs = MenuChangeSet.model_validate(rec.payload)
    resolve_change_conflict(cs, change_id, body.action, body.selected_existing_item_id)
    rec.payload = cs.model_dump(mode="json")
    session.flush()
    return _to_response(rec)


@router.post("/{change_set_id}/apply", response_model=RevisionSummaryResponse)
def apply_one(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    change_set_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    try:
        rev, _ = svc.apply_persisted_change_set(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            change_set_record_id=change_set_id,
            actor=access.user.email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return RevisionSummaryResponse(
        id=rev.id,
        menu_id=rev.menu_id,
        revision_number=rev.revision_number,
        parent_revision_id=rev.parent_revision_id,
        content_hash=rev.content_hash,
        review_status=rev.review_status,
        change_reason=rev.change_reason,
        created_at=rev.created_at,
    )
