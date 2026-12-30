"""Slice A2 SaaS subscription plan catalog, owner subscription, events, and restaurant entitlements routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import (
    AuthenticatedUser,
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_non_chef_user,
    require_restaurant_role,
)
from backend.app.core.config import Settings
from backend.app.db.models import AccountSubscription, SubscriptionEvent
from backend.app.services.subscriptions.config import PlanCode
from backend.app.services.subscriptions.dependencies import (
    get_entitlement_config,
    set_rls_guc,
)
from backend.app.services.subscriptions.resolver import resolve_entitlements
from backend.app.services.subscriptions.service import (
    change_subscription_plan,
    count_subscription_restaurants,
    ensure_owner_subscription,
    get_owner_subscription,
    list_active_overrides,
    resolve_restaurant_entitlements,
)

router = APIRouter(tags=["subscription-entitlements"])

_ORDERED_PLANS: tuple[PlanCode, ...] = (
    PlanCode.STARTER,
    PlanCode.PROFESSIONAL,
    PlanCode.ENTERPRISE,
)


class TrialDefaultsResponse(BaseModel):
    enabled: bool
    duration_days: int
    default_plan_code: PlanCode


class PlanCatalogEntryResponse(BaseModel):
    plan_code: PlanCode
    display_name: str
    pricing_status: str = "tbd"
    pricing_configured: bool = False
    currency: str | None = None
    monthly_price_minor: int | None = None
    annual_price_minor: int | None = None
    credits_status: str = "tbd"
    credits_configured: bool = False
    included_credits_monthly: int | None = None
    entitlements: dict[str, bool | int | None]


class PlanCatalogResponse(BaseModel):
    schema_version: str
    pricing_status: str = "tbd"
    credits_status: str = "tbd"
    trial_defaults: TrialDefaultsResponse
    plans: list[PlanCatalogEntryResponse]


class ActiveOverrideResponse(BaseModel):
    feature_key: str
    value: bool | int | None
    expires_at: datetime | None = None


class SubscriptionUsageResponse(BaseModel):
    active_restaurants: int
    archived_restaurants: int
    max_restaurants: int | None


class SubscriptionSummaryResponse(BaseModel):
    id: uuid.UUID
    plan_code: PlanCode
    status: str
    effective_status: str
    is_entitled_for_writes: bool
    read_only_access: bool = True
    data_export_allowed: bool = True
    plan_selection_allowed: bool = True
    trial_started_at: datetime | None = None
    trial_ends_at: datetime | None = None
    trial_days_remaining: int | None = None
    current_period_starts_at: datetime | None = None
    current_period_ends_at: datetime | None = None
    grace_ends_at: datetime | None = None
    canceled_at: datetime | None = None
    pricing_status: str = "tbd"
    pricing_configured: bool = False
    credits_status: str = "tbd"
    credits_configured: bool = False
    version: int
    usage: SubscriptionUsageResponse
    entitlements: dict[str, bool | int | None]
    active_overrides: list[ActiveOverrideResponse]


class SubscriptionPlanChangeRequest(BaseModel):
    plan_code: PlanCode
    expected_version: int = Field(..., ge=1)
    reason: str | None = Field(default=None, max_length=500)


class SubscriptionEventResponse(BaseModel):
    id: uuid.UUID
    event_type: str
    actor_email: str
    idempotency_key: str | None = None
    previous_state: dict[str, Any]
    new_state: dict[str, Any]
    reason: str | None = None
    created_at: datetime


class SubscriptionEventListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[SubscriptionEventResponse]


class RestaurantEntitlementsResponse(BaseModel):
    """Tenant-safe projection — never includes owner PII, billing_reference, or sibling counts."""

    restaurant_id: uuid.UUID
    plan_code: PlanCode
    effective_status: str
    is_entitled_for_writes: bool
    read_only_access: bool = True
    data_export_allowed: bool = True
    trial_ends_at: datetime | None = None
    entitlements: dict[str, bool | int | None]


def _build_subscription_summary(
    session: Session,
    request: Request,
    sub: AccountSubscription,
) -> SubscriptionSummaryResponse:
    cfg = get_entitlement_config(request)
    overrides = list_active_overrides(session, sub.id)
    now_utc = datetime.now(timezone.utc)
    resolved = resolve_entitlements(sub, overrides, cfg, now_utc)
    active_count, archived_count = count_subscription_restaurants(session, sub.id)
    raw_max = resolved.entitlements.get("max_restaurants")
    max_restaurants = raw_max if (raw_max is None or (isinstance(raw_max, int) and not isinstance(raw_max, bool))) else None

    return SubscriptionSummaryResponse(
        id=sub.id,
        plan_code=resolved.plan_code,
        status=resolved.stored_status.value,
        effective_status=resolved.effective_status.value,
        is_entitled_for_writes=resolved.is_entitled_for_writes,
        read_only_access=resolved.read_only_access,
        data_export_allowed=resolved.data_export_allowed,
        plan_selection_allowed=resolved.plan_selection_allowed,
        trial_started_at=sub.trial_started_at,
        trial_ends_at=sub.trial_ends_at,
        trial_days_remaining=resolved.trial_days_remaining,
        current_period_starts_at=sub.current_period_starts_at,
        current_period_ends_at=sub.current_period_ends_at,
        grace_ends_at=sub.grace_ends_at,
        canceled_at=sub.canceled_at,
        pricing_status=resolved.pricing_status,
        pricing_configured=resolved.pricing_configured,
        credits_status=resolved.credits_status,
        credits_configured=resolved.credits_configured,
        version=sub.version,
        usage=SubscriptionUsageResponse(
            active_restaurants=active_count,
            archived_restaurants=archived_count,
            max_restaurants=max_restaurants,
        ),
        entitlements=dict(resolved.entitlements),
        active_overrides=[
            ActiveOverrideResponse(
                feature_key=ov.feature_key,
                value=ov.value,
                expires_at=ov.expires_at,
            )
            for ov in resolved.active_overrides
        ],
    )


@router.get("/plans", response_model=PlanCatalogResponse)
def list_plans(request: Request) -> PlanCatalogResponse:
    """Public/authenticated catalog of paid tiers only (no free plan; pricing/credits strictly TBD)."""
    cfg = get_entitlement_config(request)
    settings: Settings | None = getattr(request.app.state, "settings", None)
    trial_days = (
        settings.palate_subscription_trial_days
        if settings is not None
        else cfg.trial_defaults.duration_days
    )
    default_plan = (
        PlanCode(settings.palate_subscription_default_trial_plan)
        if settings is not None
        else cfg.trial_defaults.default_plan_code
    )
    plans = [
        PlanCatalogEntryResponse(
            plan_code=plan.plan_code,
            display_name=plan.display_name,
            pricing_status=plan.pricing_status,
            pricing_configured=plan.pricing_configured,
            currency=plan.currency,
            monthly_price_minor=plan.monthly_price_minor,
            annual_price_minor=plan.annual_price_minor,
            credits_status=plan.credits_status,
            credits_configured=plan.credits_configured,
            included_credits_monthly=plan.included_credits_monthly,
            entitlements=plan.entitlements.model_dump(),
        )
        for code in _ORDERED_PLANS
        for plan in [cfg.plans[code]]
    ]
    return PlanCatalogResponse(
        schema_version=cfg.schema_version,
        pricing_status=cfg.pricing_status,
        credits_status=cfg.credits_status,
        trial_defaults=TrialDefaultsResponse(
            enabled=cfg.trial_defaults.enabled,
            duration_days=trial_days,
            default_plan_code=default_plan,
        ),
        plans=plans,
    )


@router.get("/subscription", response_model=SubscriptionSummaryResponse)
def get_my_subscription(
    request: Request,
    user: AuthenticatedUser = Depends(require_non_chef_user),
    session: Session = Depends(get_db_session),
) -> SubscriptionSummaryResponse:
    """Return the caller's own subscription, lazily initializing a 30-day Starter trial if absent."""
    set_rls_guc(session, "app.current_user_id", str(user.user_id))
    cfg = get_entitlement_config(request)
    settings: Settings | None = getattr(request.app.state, "settings", None)
    sub, _ = ensure_owner_subscription(
        session, user.user_id, config=cfg, settings=settings
    )
    return _build_subscription_summary(session, request, sub)


@router.patch("/subscription/plan", response_model=SubscriptionSummaryResponse)
def update_my_subscription_plan(
    body: SubscriptionPlanChangeRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    user: AuthenticatedUser = Depends(require_non_chef_user),
    session: Session = Depends(get_db_session),
) -> SubscriptionSummaryResponse:
    """Change the caller's paid plan with idempotency, optimistic version check, and R144 downgrade guard."""
    set_rls_guc(session, "app.current_user_id", str(user.user_id))
    cfg = get_entitlement_config(request)
    settings: Settings | None = getattr(request.app.state, "settings", None)
    sub, _ = ensure_owner_subscription(
        session, user.user_id, config=cfg, settings=settings
    )
    cleaned_idem = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    updated = change_subscription_plan(
        session,
        subscription_id=sub.id,
        target_plan_code=body.plan_code,
        expected_version=body.expected_version,
        actor_user_id=user.user_id,
        actor_email=user.email,
        reason=body.reason,
        idempotency_key=cleaned_idem,
        config=cfg,
    )
    return _build_subscription_summary(session, request, updated)


@router.get("/subscription/events", response_model=SubscriptionEventListResponse)
def list_my_subscription_events(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(require_non_chef_user),
    session: Session = Depends(get_db_session),
) -> SubscriptionEventListResponse:
    """Return paginated append-only audit events scoped strictly to the caller's subscription."""
    set_rls_guc(session, "app.current_user_id", str(user.user_id))
    sub = get_owner_subscription(session, user.user_id)
    if sub is None:
        return SubscriptionEventListResponse(total=0, limit=limit, offset=offset, items=[])

    total = int(
        session.scalar(
            select(func.count(SubscriptionEvent.id)).where(
                SubscriptionEvent.subscription_id == sub.id
            )
        )
        or 0
    )
    rows = session.scalars(
        select(SubscriptionEvent)
        .where(SubscriptionEvent.subscription_id == sub.id)
        .order_by(SubscriptionEvent.created_at.desc(), SubscriptionEvent.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return SubscriptionEventListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[
            SubscriptionEventResponse(
                id=ev.id,
                event_type=ev.event_type,
                actor_email=ev.actor_email,
                idempotency_key=ev.idempotency_key,
                previous_state=dict(ev.previous_state or {}),
                new_state=dict(ev.new_state or {}),
                reason=ev.reason,
                created_at=ev.created_at,
            )
            for ev in rows
        ],
    )


@router.get(
    "/restaurants/{restaurant_id}/entitlements",
    response_model=RestaurantEntitlementsResponse,
)
def get_restaurant_entitlements(
    restaurant_id: uuid.UUID,
    request: Request,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
) -> RestaurantEntitlementsResponse:
    """Return tenant-safe resolved entitlements for a member restaurant (no owner PII or sibling counts)."""
    set_rls_guc(session, "app.current_restaurant_id", str(access.restaurant_id))
    set_rls_guc(session, "app.current_user_id", str(access.user.user_id))
    cfg = get_entitlement_config(request)
    proj = resolve_restaurant_entitlements(
        session, restaurant_id=access.restaurant_id, config=cfg
    )
    return RestaurantEntitlementsResponse(
        restaurant_id=proj.restaurant_id,
        plan_code=proj.plan_code,
        effective_status=proj.effective_status.value,
        is_entitled_for_writes=proj.is_entitled_for_writes,
        read_only_access=proj.read_only_access,
        data_export_allowed=proj.data_export_allowed,
        trial_ends_at=proj.trial_ends_at,
        entitlements=dict(proj.entitlements),
    )
