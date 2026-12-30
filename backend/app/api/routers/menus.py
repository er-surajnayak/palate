"""Authenticated menu management, revision, review, publication, and rollback routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.schemas import (
    AuditLogResponse,
    ChefMenuItemResponse,
    ManualUpdateRequest,
    MenuCreateRequest,
    MenuResponse,
    ReviewApproveRequest,
    RevisionDetailResponse,
    RevisionSummaryResponse,
    RollbackRequest,
    ScopedAvailabilityPublishRequest,
)
from backend.app.auth.dependencies import (
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_chef_restaurant_access,
    require_restaurant_role,
)
from backend.app.db.models import EmbeddingSyncJob, Menu, MenuRevision
from backend.app.schemas.menu import AvailabilityStatus, RestaurantMenu
from backend.app.schemas.updates import ChangeAvailabilityOp
from backend.app.services.intelligence.embedding_sync import (
    enqueue_embedding_sync_job,
    get_embedding_observability,
    run_embedding_sync_background,
)
from backend.app.services.persistence import MenuLifecycleService
from backend.app.services.subscriptions import EntitlementContext, require_entitlement


def _schedule_active_embedding_job(
    *,
    session: Session,
    menu_id: uuid.UUID,
    revision_id: uuid.UUID | None,
    request: Request,
    background_tasks: BackgroundTasks,
) -> None:
    if revision_id is None:
        return
    job = session.scalar(
        select(EmbeddingSyncJob).where(
            EmbeddingSyncJob.menu_id == menu_id,
            EmbeddingSyncJob.revision_id == revision_id,
            EmbeddingSyncJob.status == "queued",
        )
    )
    if job is not None:
        session_factory = getattr(request.app.state, "session_factory", None)
        settings = getattr(request.app.state, "settings", None)
        if session_factory is not None and settings is not None:
            background_tasks.add_task(run_embedding_sync_background, session_factory, job.id, settings)

router = APIRouter(prefix="/restaurants/{restaurant_id}/menus", tags=["menus"])

# K17: Kitchen Manager sold-out surface. Kept in this module (not orders.py)
# so it stays clear of the subscription A2 enforcement work there. Chef
# accounts are blocked from the manager router above by require_non_chef_user,
# so these routes are guarded by require_chef_restaurant_access instead and
# reuse the exact same availability service — no new availability logic.
chef_menu_router = APIRouter(
    prefix="/chef/restaurants/{restaurant_id}", tags=["chef-menu"]
)


def chef_menu_items_from_snapshot(
    menu_id: uuid.UUID, snapshot: RestaurantMenu
) -> list[ChefMenuItemResponse]:
    """Price-free projection of a published menu for the kitchen (K17)."""
    items: list[ChefMenuItemResponse] = []
    for category in snapshot.categories:
        grouped = [(category.original_name, item) for item in category.items]
        for subcategory in category.subcategories:
            grouped.extend(
                (subcategory.original_name, item) for item in subcategory.items
            )
        for category_name, item in grouped:
            if item.is_archived:
                continue
            items.append(
                ChefMenuItemResponse(
                    menu_id=menu_id,
                    item_id=item.item_id,
                    name=item.original_name,
                    category_name=category_name,
                    availability=item.availability,
                )
            )
    return items


@router.post("", response_model=MenuResponse, status_code=status.HTTP_201_CREATED)
def create_menu(
    restaurant_id: uuid.UUID,
    body: MenuCreateRequest,
    ent: EntitlementContext = Depends(require_entitlement("menu_management", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    svc = MenuLifecycleService(session)
    menu = svc.create_menu(restaurant_id=restaurant_id, name=body.name, actor=access.user.email)
    return MenuResponse(
        id=menu.id,
        restaurant_id=menu.restaurant_id,
        name=menu.name,
        current_draft_revision_id=menu.current_draft_revision_id,
        current_published_revision_id=menu.current_published_revision_id,
        status=menu.status,
    )


@router.get("", response_model=list[MenuResponse])
def list_menus(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    menus = svc.menus.list_for_restaurant(restaurant_id)
    return [
        MenuResponse(
            id=m.id,
            restaurant_id=m.restaurant_id,
            name=m.name,
            current_draft_revision_id=m.current_draft_revision_id,
            current_published_revision_id=m.current_published_revision_id,
            status=m.status,
        )
        for m in menus
    ]


@router.get("/{menu_id}/draft", response_model=RevisionDetailResponse)
def get_current_draft(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    menu = svc.menus.get(restaurant_id=restaurant_id, menu_id=menu_id)
    if menu is None or menu.current_draft_revision_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft menu not found.")
    rev = svc.revisions.get_by_id(
        restaurant_id=restaurant_id, menu_id=menu_id, revision_id=menu.current_draft_revision_id
    )
    if rev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft revision not found.")
    return RevisionDetailResponse(
        id=rev.id,
        menu_id=rev.menu_id,
        revision_number=rev.revision_number,
        parent_revision_id=rev.parent_revision_id,
        content_hash=rev.content_hash,
        review_status=rev.review_status,
        change_reason=rev.change_reason,
        created_at=rev.created_at,
        snapshot=RestaurantMenu.model_validate(rev.snapshot),
    )


@router.get("/{menu_id}/published", response_model=RevisionDetailResponse)
def get_published_revision(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    menu = svc.menus.get(restaurant_id=restaurant_id, menu_id=menu_id)
    if menu is None or menu.current_published_revision_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No published revision.")
    rev = svc.revisions.get_by_id(
        restaurant_id=restaurant_id, menu_id=menu_id, revision_id=menu.current_published_revision_id
    )
    if rev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Published revision not found.")
    return RevisionDetailResponse(
        id=rev.id,
        menu_id=rev.menu_id,
        revision_number=rev.revision_number,
        parent_revision_id=rev.parent_revision_id,
        content_hash=rev.content_hash,
        review_status=rev.review_status,
        change_reason=rev.change_reason,
        created_at=rev.created_at,
        snapshot=RestaurantMenu.model_validate(rev.snapshot),
    )


@router.get("/{menu_id}/revisions", response_model=list[RevisionSummaryResponse])
def list_revisions(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    history = svc.get_revision_history(restaurant_id=restaurant_id, menu_id=menu_id)
    page = history[offset : offset + limit]
    return [
        RevisionSummaryResponse(
            id=r.id,
            menu_id=r.menu_id,
            revision_number=r.revision_number,
            parent_revision_id=r.parent_revision_id,
            content_hash=r.content_hash,
            review_status=r.review_status,
            change_reason=r.change_reason,
            created_at=r.created_at,
        )
        for r in page
    ]


@router.get("/{menu_id}/revisions/{revision_id}", response_model=RevisionDetailResponse)
def get_revision(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    revision_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    rev = svc.revisions.get_by_id(
        restaurant_id=restaurant_id, menu_id=menu_id, revision_id=revision_id
    )
    if rev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found.")
    return RevisionDetailResponse(
        id=rev.id,
        menu_id=rev.menu_id,
        revision_number=rev.revision_number,
        parent_revision_id=rev.parent_revision_id,
        content_hash=rev.content_hash,
        review_status=rev.review_status,
        change_reason=rev.change_reason,
        created_at=rev.created_at,
        snapshot=RestaurantMenu.model_validate(rev.snapshot),
    )


@router.post("/{menu_id}/operations", response_model=RevisionDetailResponse)
def apply_operations(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    body: ManualUpdateRequest,
    ent: EntitlementContext = Depends(require_entitlement("menu_management", minimum_role=RestaurantRole.STAFF, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    """Apply typed manual operations. Staff may only perform availability updates; Manager+ may perform all operations."""
    access = ent.access
    if access.role == RestaurantRole.STAFF:
        if any(not isinstance(op, ChangeAvailabilityOp) for op in body.operations):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Staff role is restricted to item availability updates.",
            )

    svc = MenuLifecycleService(session)
    rev = svc.apply_manual_updates(
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        operations=body.operations,
        expected_revision_number=body.expected_revision_number,
        actor=access.user.email,
        change_reason=body.change_reason,
    )
    return RevisionDetailResponse(
        id=rev.id,
        menu_id=rev.menu_id,
        revision_number=rev.revision_number,
        parent_revision_id=rev.parent_revision_id,
        content_hash=rev.content_hash,
        review_status=rev.review_status,
        change_reason=rev.change_reason,
        created_at=rev.created_at,
        snapshot=RestaurantMenu.model_validate(rev.snapshot),
    )


@router.post("/{menu_id}/revisions/{revision_id}/review", response_model=RevisionSummaryResponse)
def review_and_approve(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    revision_id: uuid.UUID,
    body: ReviewApproveRequest,
    ent: EntitlementContext = Depends(require_entitlement("menu_management", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    svc = MenuLifecycleService(session)
    rev = svc.review_and_approve_revision(
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        revision_id=revision_id,
        reviewer=access.user.email,
        allow_unresolved_ambiguities=body.allow_unresolved_ambiguities,
    )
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


@router.post("/{menu_id}/revisions/{revision_id}/publish", response_model=MenuResponse)
def publish_revision(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    revision_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    ent: EntitlementContext = Depends(require_entitlement("menu_management", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    svc = MenuLifecycleService(session)
    menu = svc.publish_revision(
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        revision_id=revision_id,
        actor=access.user.email,
    )
    _schedule_active_embedding_job(
        session=session,
        menu_id=menu.id,
        revision_id=menu.current_published_revision_id,
        request=request,
        background_tasks=background_tasks,
    )
    session.commit()
    return MenuResponse(
        id=menu.id,
        restaurant_id=menu.restaurant_id,
        name=menu.name,
        current_draft_revision_id=menu.current_draft_revision_id,
        current_published_revision_id=menu.current_published_revision_id,
        status=menu.status,
    )


@router.post("/{menu_id}/rollback", response_model=RevisionSummaryResponse)
def rollback_menu(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    body: RollbackRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    ent: EntitlementContext = Depends(require_entitlement("menu_management", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    svc = MenuLifecycleService(session)
    rev = svc.rollback_to_revision(
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        target_revision_id=body.target_revision_id,
        actor=access.user.email,
        publish=body.publish,
    )
    if body.publish:
        _schedule_active_embedding_job(
            session=session,
            menu_id=menu_id,
            revision_id=rev.id,
            request=request,
            background_tasks=background_tasks,
        )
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


@router.post("/{menu_id}/availability/publish", response_model=RevisionSummaryResponse)
def publish_availability_only(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    body: ScopedAvailabilityPublishRequest,
    ent: EntitlementContext = Depends(require_entitlement("menu_management", minimum_role=RestaurantRole.STAFF, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    """Scoped transactional availability update & publish without publishing unrelated draft changes."""
    access = ent.access
    svc = MenuLifecycleService(session)
    rev = svc.publish_availability_updates(
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        updates=[(u.item_id, u.availability) for u in body.updates],
        actor=access.user.email,
    )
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


@chef_menu_router.get("/menu-items", response_model=list[ChefMenuItemResponse])
def list_chef_menu_items(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_chef_restaurant_access),
    session: Session = Depends(get_db_session),
):
    """Published dishes for the assigned restaurant, price-free (K17)."""
    svc = MenuLifecycleService(session)
    items: list[ChefMenuItemResponse] = []
    for menu in svc.menus.list_for_restaurant(restaurant_id):
        if menu.current_published_revision_id is None:
            continue
        rev = svc.revisions.get_by_id(
            restaurant_id=restaurant_id,
            menu_id=menu.id,
            revision_id=menu.current_published_revision_id,
        )
        if rev is None:
            continue
        items.extend(
            chef_menu_items_from_snapshot(
                menu.id, RestaurantMenu.model_validate(rev.snapshot)
            )
        )
    return items


@chef_menu_router.post(
    "/menus/{menu_id}/availability/publish", response_model=RevisionSummaryResponse
)
def publish_chef_availability_only(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    body: ScopedAvailabilityPublishRequest,
    access: RestaurantAccessContext = Depends(require_chef_restaurant_access),
    session: Session = Depends(get_db_session),
):
    """Kitchen Manager marks dishes sold out / available again (K17).

    Same scoped publish as the manager endpoint; kitchen may only flip
    between available and unavailable (no seasonal/unknown from the pass).
    """
    if any(
        u.availability
        not in (AvailabilityStatus.AVAILABLE, AvailabilityStatus.UNAVAILABLE)
        for u in body.updates
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Kitchen Manager can only mark dishes available or unavailable.",
        )
    svc = MenuLifecycleService(session)
    rev = svc.publish_availability_updates(
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        updates=[(u.item_id, u.availability) for u in body.updates],
        actor=access.user.email,
    )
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


@router.get("/{menu_id}/audit-logs", response_model=list[AuditLogResponse])
def list_menu_audit_logs(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    limit: int = Query(default=30, ge=1, le=100),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    svc = MenuLifecycleService(session)
    logs = [
        l for l in svc.audit.list_for_restaurant(restaurant_id)
        if l.menu_id == menu_id or l.menu_id is None
    ]
    return [
        AuditLogResponse(
            id=l.id,
            action=l.action,
            actor=l.actor,
            revision_id=l.revision_id,
            details=l.details,
            created_at=l.created_at,
        )
        for l in reversed(logs[-limit:])
    ]


@router.get("/{menu_id}/embedding-status")
def get_menu_embedding_status(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    return get_embedding_observability(session, restaurant_id=restaurant_id, menu_id=menu_id)


@router.post("/{menu_id}/embedding-sync")
def trigger_menu_embedding_sync(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    ent: EntitlementContext = Depends(require_entitlement("ask_palate_ai_concierge", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    _ = ent
    menu_row = session.scalar(
        select(Menu).where(Menu.id == menu_id, Menu.restaurant_id == restaurant_id)
    )
    if menu_row is None or menu_row.current_published_revision_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No published menu revision found to synchronize.",
        )
    rev = session.get(MenuRevision, menu_row.current_published_revision_id)
    if rev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Published revision not found.")
    job, created = enqueue_embedding_sync_job(
        session,
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        revision_id=rev.id,
        revision_number=rev.revision_number,
        menu=RestaurantMenu.model_validate(rev.snapshot),
    )
    if job is not None and job.status == "queued":
        session_factory = getattr(request.app.state, "session_factory", None)
        settings = getattr(request.app.state, "settings", None)
        if session_factory is not None and settings is not None:
            background_tasks.add_task(run_embedding_sync_background, session_factory, job.id, settings)
    return {
        "queued": job is not None,
        "created_new": created,
        "job_id": str(job.id) if job else None,
        "status": job.status if job else "up_to_date",
    }
