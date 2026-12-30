"""Restaurant onboarding, profile, asset upload, analytics summary, and membership routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api.schemas import (
    DailyAnalyticsPoint,
    KitchenManagerCreateRequest,
    KitchenManagerResetPasswordRequest,
    KitchenManagerResponse,
    MembershipResponse,
    RestaurantAnalyticsSummaryResponse,
    RestaurantCreateRequest,
    RestaurantResponse,
    RestaurantUpdateRequest,
    TableAnalyticsSummary,
)
from backend.app.auth.dependencies import (
    AuthenticatedUser,
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_non_chef_user,
    require_restaurant_role,
)
from backend.app.auth.password_auth import hash_password
from backend.app.db.models import (
    AuditLog,
    Menu,
    MenuItemIndex,
    QrVisitEvent,
    Restaurant,
    RestaurantMembership,
    RestaurantTable,
    UserProfile,
)
from backend.app.services.persistence import MenuLifecycleService
from backend.app.services.subscriptions import (
    EntitlementContext,
    EntitlementDeniedError,
    assert_quota_available,
    ensure_owner_subscription,
    get_entitlement_config,
    lock_subscription_and_check_restaurant_capacity,
    require_entitlement,
    resolve_restaurant_subscription_or_fail_closed,
    set_rls_guc,
    status_denial_code,
)
from backend.app.storage import ObjectStorage, StorageSecurityError

router = APIRouter(prefix="/restaurants", tags=["restaurants"])

_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def _get_storage(request: Request) -> ObjectStorage:
    storage = getattr(request.app.state, "object_storage", None)
    if storage is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Object storage is not configured.",
        )
    return storage


def _asset_public_url(slug: str, asset_type: str, key: str | None) -> str | None:
    if not key:
        return None
    return f"/api/v1/public/restaurants/{slug}/assets/{asset_type}"


def _build_restaurant_responses(
    session: Session,
    rows: list[tuple[Restaurant, str | None]],
) -> list[RestaurantResponse]:
    if not rows:
        return []
    rest_ids = [r.id for r, _ in rows]

    # Batch menu status & revision IDs
    menu_rows = session.execute(
        select(
            Menu.restaurant_id,
            Menu.current_published_revision_id,
            Menu.current_draft_revision_id,
        ).where(Menu.restaurant_id.in_(rest_ids), Menu.status == "active")
    ).all()

    pub_status_by_rest: dict[uuid.UUID, str] = {}
    target_rev_ids: dict[uuid.UUID, list[uuid.UUID]] = {}
    for rest_id, pub_rev, draft_rev in menu_rows:
        prev = pub_status_by_rest.get(rest_id, "none")
        if pub_rev is not None:
            pub_status_by_rest[rest_id] = "published"
            target_rev_ids.setdefault(rest_id, []).append(pub_rev)
        elif draft_rev is not None and prev != "published":
            pub_status_by_rest[rest_id] = "draft"
            target_rev_ids.setdefault(rest_id, []).append(draft_rev)

    all_rev_ids = [rev_id for revs in target_rev_ids.values() for rev_id in revs]
    item_counts_by_rev: dict[uuid.UUID, int] = {}
    if all_rev_ids:
        item_rows = session.execute(
            select(MenuItemIndex.revision_id, func.count(MenuItemIndex.id))
            .where(MenuItemIndex.revision_id.in_(all_rev_ids), MenuItemIndex.is_archived.is_(False))
            .group_by(MenuItemIndex.revision_id)
        ).all()
        item_counts_by_rev = {rev_id: int(cnt) for rev_id, cnt in item_rows}

    # Batch table counts (total non-archived and active QR count)
    table_rows = session.execute(
        select(
            RestaurantTable.restaurant_id,
            RestaurantTable.status,
            func.count(RestaurantTable.id),
        )
        .where(
            RestaurantTable.restaurant_id.in_(rest_ids),
            RestaurantTable.is_archived.is_(False),
        )
        .group_by(RestaurantTable.restaurant_id, RestaurantTable.status)
    ).all()

    table_count_by_rest: dict[uuid.UUID, int] = {}
    active_qr_by_rest: dict[uuid.UUID, int] = {}
    for rest_id, tbl_status, cnt in table_rows:
        table_count_by_rest[rest_id] = table_count_by_rest.get(rest_id, 0) + int(cnt)
        if tbl_status == "active":
            active_qr_by_rest[rest_id] = active_qr_by_rest.get(rest_id, 0) + int(cnt)

    responses: list[RestaurantResponse] = []
    for r, role in rows:
        item_count = sum(item_counts_by_rev.get(rev_id, 0) for rev_id in target_rev_ids.get(r.id, []))
        responses.append(
            RestaurantResponse(
                id=r.id,
                name=r.name,
                slug=r.slug,
                currency=r.currency,
                timezone=r.timezone,
                status=r.status,
                description=r.description,
                address=r.address,
                city=r.city,
                country=r.country,
                phone=r.phone,
                email=r.email,
                website=r.website,
                cuisine_types=list(r.cuisine_types or []),
                operating_hours=dict(r.operating_hours or {}),
                logo_url=_asset_public_url(r.slug, "logo", r.logo_storage_key),
                cover_url=_asset_public_url(r.slug, "cover", r.cover_storage_key),
                branding_metadata=dict(r.branding_metadata or {}),
                role=role,
                menu_publication_status=pub_status_by_rest.get(r.id, "none"),
                menu_item_count=item_count,
                table_count=table_count_by_rest.get(r.id, 0),
                active_qr_count=active_qr_by_rest.get(r.id, 0),
            )
        )
    return responses


@router.post("", response_model=RestaurantResponse, status_code=status.HTTP_201_CREATED)
def create_restaurant(
    body: RestaurantCreateRequest,
    request: Request,
    user: AuthenticatedUser = Depends(require_non_chef_user),
    session: Session = Depends(get_db_session),
):
    set_rls_guc(session, "app.current_user_id", str(user.user_id))
    svc = MenuLifecycleService(session)
    if svc.restaurants.get_by_slug(body.slug) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Restaurant slug '{body.slug}' is already taken.",
        )

    cfg = get_entitlement_config(request)
    settings = getattr(request.app.state, "settings", None)
    sub, _ = ensure_owner_subscription(
        session, user.user_id, config=cfg, settings=settings
    )
    sub, _, _ = lock_subscription_and_check_restaurant_capacity(
        session, sub.id, config=cfg
    )

    restaurant = svc.create_restaurant(
        name=body.name,
        slug=body.slug,
        currency=body.currency,
        timezone_name=body.timezone,
        actor=user.email,
    )
    restaurant.account_subscription_id = sub.id
    restaurant.description = body.description
    restaurant.address = body.address
    restaurant.city = body.city
    restaurant.country = body.country
    restaurant.phone = body.phone
    restaurant.email = body.email
    restaurant.website = body.website
    restaurant.cuisine_types = list(body.cuisine_types)
    restaurant.operating_hours = dict(body.operating_hours)
    restaurant.branding_metadata = dict(body.branding_metadata)

    membership = RestaurantMembership(
        restaurant_id=restaurant.id,
        user_id=user.user_id,
        role=RestaurantRole.OWNER.value,
    )
    session.add(membership)
    session.flush()

    return _build_restaurant_responses(session, [(restaurant, RestaurantRole.OWNER.value)])[0]


@router.get("", response_model=list[RestaurantResponse])
def list_my_restaurants(
    user: AuthenticatedUser = Depends(require_non_chef_user),
    session: Session = Depends(get_db_session),
):
    stmt = (
        select(Restaurant, RestaurantMembership.role)
        .join(RestaurantMembership, RestaurantMembership.restaurant_id == Restaurant.id)
        .where(RestaurantMembership.user_id == user.user_id)
        .order_by(Restaurant.created_at.asc())
    )
    rows = session.execute(stmt).all()
    return _build_restaurant_responses(session, [(r, role) for r, role in rows])


@router.get("/{restaurant_id}", response_model=RestaurantResponse)
def get_restaurant(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    r = session.get(Restaurant, restaurant_id)
    if r is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")
    return _build_restaurant_responses(session, [(r, access.role.value)])[0]


@router.patch("/{restaurant_id}", response_model=RestaurantResponse)
def update_restaurant(
    restaurant_id: uuid.UUID,
    body: RestaurantUpdateRequest,
    request: Request,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.OWNER)),
    session: Session = Depends(get_db_session),
):
    set_rls_guc(session, "app.current_restaurant_id", str(access.restaurant_id))
    set_rls_guc(session, "app.current_user_id", str(access.user.user_id))
    r = session.get(Restaurant, restaurant_id)
    if r is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    update_fields = body.model_dump(exclude_unset=True)
    target_status = update_fields.get("status")
    _, resolved = resolve_restaurant_subscription_or_fail_closed(session, request, r)
    if r.status == "archived" and target_status in {"active", "inactive"}:
        # Unarchiving consumes active quota: re-check under FOR UPDATE subscription lock.
        cfg = get_entitlement_config(request)
        lock_subscription_and_check_restaurant_capacity(
            session, r.account_subscription_id, config=cfg  # type: ignore[arg-type]
        )
    elif not resolved.is_entitled_for_writes:
        raise EntitlementDeniedError(
            code=status_denial_code(resolved.effective_status),
            detail=(
                "Your subscription does not permit restaurant updates in its current "
                f"state ('{resolved.effective_status.value}')."
            ),
            plan_code=resolved.plan_code,
            subscription_status=resolved.effective_status,
        )

    for field, value in update_fields.items():
        if field == "branding_metadata" and value is not None:
            merged = dict(r.branding_metadata or {})
            merged.update(value)
            r.branding_metadata = merged
        else:
            setattr(r, field, value)

    session.flush()
    return _build_restaurant_responses(session, [(r, access.role.value)])[0]


@router.post("/{restaurant_id}/assets/{asset_type}", response_model=RestaurantResponse)
async def upload_restaurant_asset(
    restaurant_id: uuid.UUID,
    asset_type: Literal["logo", "cover"],
    request: Request,
    file: UploadFile = File(...),
    ent: EntitlementContext = Depends(require_entitlement(None, minimum_role=RestaurantRole.MANAGER, require_writes=True)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    r = session.get(Restaurant, restaurant_id)
    if r is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    filename = file.filename or f"{asset_type}.png"
    ext = Path(filename).suffix.lower()
    if ext not in _IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PNG, JPG, JPEG, and WebP images are supported for restaurant assets.",
        )

    content = await file.read()
    storage = _get_storage(request)
    try:
        stored = storage.upload_bytes(
            restaurant_id=restaurant_id,
            filename=f"{asset_type}{ext}",
            content=content,
            content_type=file.content_type,
        )
    except StorageSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    old_key = r.logo_storage_key if asset_type == "logo" else r.cover_storage_key
    if asset_type == "logo":
        r.logo_storage_key = stored.storage_key
    else:
        r.cover_storage_key = stored.storage_key

    if old_key and old_key != stored.storage_key:
        try:
            storage.delete_object(restaurant_id, old_key)
        except Exception:
            pass

    session.flush()
    return _build_restaurant_responses(session, [(r, access.role.value)])[0]


@router.delete("/{restaurant_id}/assets/{asset_type}", response_model=RestaurantResponse)
def delete_restaurant_asset(
    restaurant_id: uuid.UUID,
    asset_type: Literal["logo", "cover"],
    request: Request,
    ent: EntitlementContext = Depends(require_entitlement(None, minimum_role=RestaurantRole.MANAGER, require_writes=True)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    r = session.get(Restaurant, restaurant_id)
    if r is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    old_key = r.logo_storage_key if asset_type == "logo" else r.cover_storage_key
    if asset_type == "logo":
        r.logo_storage_key = None
    else:
        r.cover_storage_key = None

    if old_key:
        storage = _get_storage(request)
        try:
            storage.delete_object(restaurant_id, old_key)
        except Exception:
            pass

    session.flush()
    return _build_restaurant_responses(session, [(r, access.role.value)])[0]


@router.get("/{restaurant_id}/analytics/summary", response_model=RestaurantAnalyticsSummaryResponse)
def get_restaurant_analytics_summary(
    restaurant_id: uuid.UUID,
    days: int = Query(default=30, ge=1, le=90),
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    events = session.scalars(
        select(QrVisitEvent)
        .where(
            QrVisitEvent.restaurant_id == restaurant_id,
            QrVisitEvent.occurred_at >= cutoff,
        )
        .order_by(QrVisitEvent.occurred_at.asc())
    ).all()

    tables = session.scalars(
        select(RestaurantTable).where(RestaurantTable.restaurant_id == restaurant_id)
    ).all()
    table_map = {t.id: t for t in tables}
    active_tables_count = sum(1 for t in tables if not t.is_archived and t.status == "active")

    total_qr_visits = 0
    total_menu_views = 0
    all_sessions: set[str] = set()

    per_table: dict[uuid.UUID | None, dict] = {}
    per_day: dict[str, dict] = {}

    for ev in events:
        all_sessions.add(ev.anonymous_session_id)
        if ev.event_type == "qr_landing":
            total_qr_visits += 1
        elif ev.event_type == "menu_view":
            total_menu_views += 1

        bucket = per_table.setdefault(
            ev.table_id,
            {
                "qr_visits": 0,
                "menu_views": 0,
                "sessions": set(),
                "last_visit_at": None,
                "public_code": ev.table_public_code,
            },
        )
        if ev.event_type == "qr_landing":
            bucket["qr_visits"] += 1
        elif ev.event_type == "menu_view":
            bucket["menu_views"] += 1
        bucket["sessions"].add(ev.anonymous_session_id)
        if bucket["last_visit_at"] is None or ev.occurred_at > bucket["last_visit_at"]:
            bucket["last_visit_at"] = ev.occurred_at

        day_key = ev.occurred_at.astimezone(timezone.utc).strftime("%Y-%m-%d")
        day_bucket = per_day.setdefault(day_key, {"qr_visits": 0, "menu_views": 0, "sessions": set()})
        if ev.event_type == "qr_landing":
            day_bucket["qr_visits"] += 1
        elif ev.event_type == "menu_view":
            day_bucket["menu_views"] += 1
        day_bucket["sessions"].add(ev.anonymous_session_id)

    table_breakdown: list[TableAnalyticsSummary] = []
    # Include all tables with events (including archived) + active tables with 0 events
    seen_table_ids: set[uuid.UUID | None] = set()
    for tbl_id, data in per_table.items():
        seen_table_ids.add(tbl_id)
        tbl = table_map.get(tbl_id) if tbl_id else None
        table_breakdown.append(
            TableAnalyticsSummary(
                table_id=tbl_id,
                table_name=tbl.name if tbl else "General Restaurant QR",
                table_public_code=tbl.public_code if tbl else data.get("public_code"),
                section=tbl.section if tbl else None,
                is_archived=tbl.is_archived if tbl else False,
                qr_visits=data["qr_visits"],
                menu_views=data["menu_views"],
                unique_sessions=len(data["sessions"]),
                last_visit_at=data["last_visit_at"],
            )
        )

    for tbl in tables:
        if tbl.id not in seen_table_ids and not tbl.is_archived:
            table_breakdown.append(
                TableAnalyticsSummary(
                    table_id=tbl.id,
                    table_name=tbl.name,
                    table_public_code=tbl.public_code,
                    section=tbl.section,
                    is_archived=False,
                    qr_visits=0,
                    menu_views=0,
                    unique_sessions=0,
                    last_visit_at=None,
                )
            )

    table_breakdown.sort(key=lambda x: (-(x.qr_visits + x.menu_views), x.table_name.lower()))
    daily_series = [
        DailyAnalyticsPoint(
            date=day_key,
            qr_visits=d["qr_visits"],
            menu_views=d["menu_views"],
            unique_sessions=len(d["sessions"]),
        )
        for day_key, d in sorted(per_day.items())
    ]

    return RestaurantAnalyticsSummaryResponse(
        restaurant_id=restaurant_id,
        window_days=days,
        total_qr_visits=total_qr_visits,
        total_menu_views=total_menu_views,
        unique_sessions=len(all_sessions),
        active_tables_count=active_tables_count,
        table_breakdown=table_breakdown,
        daily_series=daily_series,
    )


@router.get("/{restaurant_id}/memberships", response_model=list[MembershipResponse])
def list_memberships(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    stmt = (
        select(RestaurantMembership, UserProfile.email)
        .join(UserProfile, UserProfile.id == RestaurantMembership.user_id)
        .where(RestaurantMembership.restaurant_id == restaurant_id)
    )
    rows = session.execute(stmt).all()
    return [
        MembershipResponse(
            id=m.id,
            restaurant_id=m.restaurant_id,
            user_id=m.user_id,
            email=email,
            role=m.role,
        )
        for m, email in rows
    ]


# --- Restaurant-scoped Kitchen Manager management (Manager/Owner only) ---


@router.get("/{restaurant_id}/kitchen-managers", response_model=list[KitchenManagerResponse])
def list_kitchen_managers(
    restaurant_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    stmt = (
        select(RestaurantMembership, UserProfile)
        .join(UserProfile, UserProfile.id == RestaurantMembership.user_id)
        .where(
            RestaurantMembership.restaurant_id == access.restaurant_id,
            RestaurantMembership.role == RestaurantRole.CHEF.value,
        )
        .order_by(RestaurantMembership.created_at.asc())
    )
    rows = session.execute(stmt).all()
    return [
        KitchenManagerResponse(
            user_id=profile.id,
            restaurant_id=m.restaurant_id,
            email=profile.email,
            full_name=profile.full_name,
            is_active=profile.is_active,
            role=m.role,
            created_at=m.created_at,
            updated_at=profile.updated_at,
        )
        for m, profile in rows
    ]


@router.post(
    "/{restaurant_id}/kitchen-managers",
    response_model=KitchenManagerResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_kitchen_manager(
    restaurant_id: uuid.UUID,
    body: KitchenManagerCreateRequest,
    ent: EntitlementContext = Depends(require_entitlement(None, minimum_role=RestaurantRole.MANAGER, require_writes=True)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    current_km_count = int(
        session.scalar(
            select(func.count(RestaurantMembership.id)).where(
                RestaurantMembership.restaurant_id == access.restaurant_id,
                RestaurantMembership.role == RestaurantRole.CHEF.value,
            )
        )
        or 0
    )
    assert_quota_available(
        ent.resolved,
        "max_kitchen_managers_per_restaurant",
        current_km_count,
        increment=1,
    )
    norm_email = body.email.strip().lower()
    if "@" not in norm_email or "." not in norm_email.split("@", 1)[-1]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enter a valid email address for the Kitchen Manager.",
        )
    clean_name = body.full_name.strip()
    if len(clean_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Full name must be at least 2 characters.",
        )

    existing_profile = session.scalar(select(UserProfile).where(UserProfile.email == norm_email))
    if existing_profile is not None:
        if existing_profile.account_role != "chef":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already used by an owner, manager, or staff account.",
            )
        existing_memberships = list(
            session.scalars(
                select(RestaurantMembership).where(
                    RestaurantMembership.user_id == existing_profile.id
                )
            ).all()
        )
        if any(m.restaurant_id == access.restaurant_id for m in existing_memberships):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This Kitchen Manager is already added to this restaurant. Use reset password instead.",
            )
        if existing_memberships:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This email is already assigned to another restaurant. Use a dedicated email for this restaurant.",
            )
        existing_profile.full_name = clean_name
        existing_profile.password_hash = hash_password(body.password)
        existing_profile.is_active = True
        profile = existing_profile
        session.flush()
    else:
        profile = UserProfile(
            id=uuid.uuid4(),
            email=norm_email,
            full_name=clean_name,
            password_hash=hash_password(body.password),
            account_role="chef",
            is_active=True,
        )
        session.add(profile)
        session.flush()

    membership = RestaurantMembership(
        restaurant_id=access.restaurant_id,
        user_id=profile.id,
        role=RestaurantRole.CHEF.value,
    )
    session.add(membership)
    session.add(
        AuditLog(
            restaurant_id=access.restaurant_id,
            action="kitchen_manager_added",
            actor=access.user.email,
            details={"user_id": str(profile.id), "email": profile.email},
        )
    )
    session.flush()
    return KitchenManagerResponse(
        user_id=profile.id,
        restaurant_id=membership.restaurant_id,
        email=profile.email,
        full_name=profile.full_name,
        is_active=profile.is_active,
        role=membership.role,
        created_at=membership.created_at,
        updated_at=profile.updated_at,
    )


@router.post(
    "/{restaurant_id}/kitchen-managers/{user_id}/reset-password",
    response_model=KitchenManagerResponse,
)
def reset_kitchen_manager_password(
    restaurant_id: uuid.UUID,
    user_id: uuid.UUID,
    body: KitchenManagerResetPasswordRequest,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    row = session.execute(
        select(RestaurantMembership, UserProfile)
        .join(UserProfile, UserProfile.id == RestaurantMembership.user_id)
        .where(
            RestaurantMembership.restaurant_id == access.restaurant_id,
            RestaurantMembership.user_id == user_id,
            RestaurantMembership.role == RestaurantRole.CHEF.value,
            UserProfile.account_role == "chef",
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kitchen Manager not found for this restaurant.",
        )
    membership, profile = row

    other_count = int(
        session.scalar(
            select(func.count(RestaurantMembership.id)).where(
                RestaurantMembership.user_id == profile.id,
                RestaurantMembership.restaurant_id != access.restaurant_id,
            )
        )
        or 0
    )
    if other_count > 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot reset password for a multi-restaurant Kitchen Manager account.",
        )

    profile.password_hash = hash_password(body.password)
    profile.is_active = True
    session.add(
        AuditLog(
            restaurant_id=access.restaurant_id,
            action="kitchen_manager_password_reset",
            actor=access.user.email,
            details={"user_id": str(profile.id), "email": profile.email},
        )
    )
    session.flush()
    return KitchenManagerResponse(
        user_id=profile.id,
        restaurant_id=membership.restaurant_id,
        email=profile.email,
        full_name=profile.full_name,
        is_active=profile.is_active,
        role=membership.role,
        created_at=membership.created_at,
        updated_at=profile.updated_at,
    )


@router.delete("/{restaurant_id}/kitchen-managers/{user_id}")
def revoke_kitchen_manager(
    restaurant_id: uuid.UUID,
    user_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    row = session.execute(
        select(RestaurantMembership, UserProfile)
        .join(UserProfile, UserProfile.id == RestaurantMembership.user_id)
        .where(
            RestaurantMembership.restaurant_id == access.restaurant_id,
            RestaurantMembership.user_id == user_id,
            RestaurantMembership.role == RestaurantRole.CHEF.value,
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Kitchen Manager not found for this restaurant.",
        )
    membership, profile = row
    session.delete(membership)
    session.flush()

    remaining = int(
        session.scalar(
            select(func.count(RestaurantMembership.id)).where(
                RestaurantMembership.user_id == profile.id
            )
        )
        or 0
    )
    if remaining == 0 and profile.account_role == "chef":
        profile.is_active = False

    session.add(
        AuditLog(
            restaurant_id=access.restaurant_id,
            action="kitchen_manager_revoked",
            actor=access.user.email,
            details={"user_id": str(profile.id), "email": profile.email},
        )
    )
    session.flush()
    return {
        "status": "revoked",
        "user_id": str(profile.id),
        "restaurant_id": str(access.restaurant_id),
    }
