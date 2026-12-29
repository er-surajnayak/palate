"""Transactional PostgreSQL domain helpers for Slice A1 SaaS subscriptions and entitlements."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.db.models import (
    AccountSubscription,
    AuditLog,
    Restaurant,
    RestaurantMembership,
    SubscriptionEntitlementOverride,
    SubscriptionEvent,
    UserProfile,
)
from backend.app.services.subscriptions.config import (
    EntitlementConfig,
    EntitlementErrorCode,
    PlanCode,
    SubscriptionStatus,
    load_entitlement_config,
    parse_plan_code,
    validate_override_value,
)
from backend.app.services.subscriptions.resolver import (
    EntitlementDeniedError,
    ResolvedEntitlements,
    RestaurantEntitlementProjection,
    assert_quota_available,
    is_status_entitled_for_writes,
    project_restaurant_entitlements,
    resolve_effective_status,
    resolve_entitlements,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class SubscriptionError(RuntimeError):
    """Base error for transactional subscription operations."""

    http_status: int = 400

    def __init__(self, code: EntitlementErrorCode, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


class SubscriptionForbiddenError(SubscriptionError):
    """Raised when an actor or subscription state is forbidden from performing an operation."""

    http_status = 403


class SubscriptionMissingError(SubscriptionError):
    """Fail-closed error raised when a restaurant has no linked account subscription."""

    http_status = 403

    def __init__(self, detail: str) -> None:
        super().__init__(EntitlementErrorCode.SUBSCRIPTION_REQUIRED, detail)


class SubscriptionConflictError(SubscriptionError):
    """Raised on optimistic concurrency mismatches or R144 downgrade capacity conflicts."""

    http_status = 409

    def __init__(
        self,
        code: EntitlementErrorCode,
        detail: str,
        *,
        current_usage: int | None = None,
        limit: int | None = None,
    ) -> None:
        super().__init__(code, detail)
        self.current_usage = current_usage
        self.limit = limit


def _redacted_subscription_state(sub: AccountSubscription) -> dict[str, Any]:
    return {
        "plan_code": sub.plan_code,
        "status": sub.status,
        "pricing_status": sub.pricing_status,
        "version": sub.version,
        "trial_ends_at": sub.trial_ends_at.isoformat() if sub.trial_ends_at else None,
        "current_period_ends_at": (
            sub.current_period_ends_at.isoformat() if sub.current_period_ends_at else None
        ),
    }


def get_owner_subscription(
    session: Session, owner_user_id: uuid.UUID
) -> AccountSubscription | None:
    """Return the owner's AccountSubscription if present."""
    return session.execute(
        select(AccountSubscription).where(AccountSubscription.owner_user_id == owner_user_id)
    ).scalar_one_or_none()


def list_active_overrides(
    session: Session, subscription_id: uuid.UUID
) -> list[SubscriptionEntitlementOverride]:
    """Return all override rows for a subscription (expiry filtering occurs in resolver)."""
    return list(
        session.execute(
            select(SubscriptionEntitlementOverride).where(
                SubscriptionEntitlementOverride.subscription_id == subscription_id
            )
        )
        .scalars()
        .all()
    )


def count_subscription_restaurants(
    session: Session, subscription_id: uuid.UUID
) -> tuple[int, int]:
    """Return ``(active_count, archived_count)`` for restaurants under a subscription."""
    rows = session.execute(
        select(Restaurant.status, func.count(Restaurant.id))
        .where(Restaurant.account_subscription_id == subscription_id)
        .group_by(Restaurant.status)
    ).all()
    active_count = 0
    archived_count = 0
    for rest_status, count in rows:
        if rest_status == "archived":
            archived_count += int(count)
        else:
            active_count += int(count)
    return active_count, archived_count


def ensure_owner_subscription(
    session: Session,
    owner_user_id: uuid.UUID,
    *,
    config: EntitlementConfig | None = None,
    settings: Settings | None = None,
    now_utc: datetime | None = None,
) -> tuple[AccountSubscription, bool]:
    """Idempotently initialize a paid-tier ``trialing`` subscription for a non-chef owner."""
    user = session.get(UserProfile, owner_user_id)
    if user is None:
        raise LookupError(f"UserProfile '{owner_user_id}' not found.")
    if user.account_role == "chef":
        raise SubscriptionForbiddenError(
            EntitlementErrorCode.CHEF_FORBIDDEN,
            "Kitchen manager (chef) accounts cannot own SaaS subscriptions.",
        )

    existing = get_owner_subscription(session, owner_user_id)
    if existing is not None:
        return existing, False

    cfg = config or load_entitlement_config(settings)
    if settings is not None:
        trial_days = settings.palate_subscription_trial_days
        default_plan = parse_plan_code(settings.palate_subscription_default_trial_plan)
    else:
        trial_days = cfg.trial_defaults.duration_days
        default_plan = cfg.trial_defaults.default_plan_code

    now = _normalize_utc(now_utc)
    sub = AccountSubscription(
        id=uuid.uuid4(),
        owner_user_id=owner_user_id,
        plan_code=default_plan.value,
        status=SubscriptionStatus.TRIALING.value,
        trial_started_at=now,
        trial_ends_at=now + timedelta(days=trial_days),
        pricing_status="tbd",
        version=1,
    )
    try:
        with session.begin_nested():
            session.add(sub)
            session.flush()
            session.add(
                SubscriptionEvent(
                    id=uuid.uuid4(),
                    subscription_id=sub.id,
                    event_type="trial_started",
                    actor_user_id=owner_user_id,
                    actor_email=user.email,
                    idempotency_key=f"trial_started_{sub.id}",
                    previous_state={},
                    new_state=_redacted_subscription_state(sub),
                    reason="initial_trial_onboarding",
                )
            )
            session.flush()
        return sub, True
    except IntegrityError:
        existing_after_race = get_owner_subscription(session, owner_user_id)
        if existing_after_race is None:
            raise
        return existing_after_race, False


def lock_subscription_and_check_restaurant_capacity(
    session: Session,
    subscription_id: uuid.UUID,
    *,
    config: EntitlementConfig | None = None,
    now_utc: datetime | None = None,
) -> tuple[AccountSubscription, ResolvedEntitlements, int]:
    """Acquire ``FOR UPDATE`` lock on subscription row and verify ``max_restaurants`` capacity."""
    sub = session.execute(
        select(AccountSubscription)
        .where(AccountSubscription.id == subscription_id)
        .with_for_update()
    ).scalar_one_or_none()
    if sub is None:
        raise SubscriptionMissingError(f"AccountSubscription '{subscription_id}' not found.")

    cfg = config or load_entitlement_config()
    now = _normalize_utc(now_utc)
    overrides = list_active_overrides(session, sub.id)
    resolved = resolve_entitlements(sub, overrides, cfg, now)
    active_count, _ = count_subscription_restaurants(session, sub.id)
    assert_quota_available(resolved, "max_restaurants", active_count, increment=1)
    return sub, resolved, active_count


def create_restaurant_under_subscription(
    session: Session,
    *,
    owner_user_id: uuid.UUID,
    name: str,
    slug: str,
    currency: str = "INR",
    timezone_name: str = "Asia/Kolkata",
    actor: str = "system",
    config: EntitlementConfig | None = None,
    settings: Settings | None = None,
    now_utc: datetime | None = None,
) -> Restaurant:
    """Create a restaurant linked to the owner's subscription under a concurrency-safe lock."""
    cfg = config or load_entitlement_config(settings)
    sub, _ = ensure_owner_subscription(
        session,
        owner_user_id,
        config=cfg,
        settings=settings,
        now_utc=now_utc,
    )
    sub, _, _ = lock_subscription_and_check_restaurant_capacity(
        session,
        sub.id,
        config=cfg,
        now_utc=now_utc,
    )

    restaurant = Restaurant(
        id=uuid.uuid4(),
        account_subscription_id=sub.id,
        name=name,
        slug=slug,
        currency=currency,
        timezone=timezone_name,
        status="active",
    )
    session.add(restaurant)
    session.flush()
    session.add(
        RestaurantMembership(
            id=uuid.uuid4(),
            restaurant_id=restaurant.id,
            user_id=owner_user_id,
            role="owner",
        )
    )
    session.add(
        AuditLog(
            id=uuid.uuid4(),
            restaurant_id=restaurant.id,
            action="restaurant_created",
            actor=actor,
            details={"slug": slug, "currency": currency},
        )
    )
    session.flush()
    return restaurant


def unarchive_restaurant_under_subscription(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    config: EntitlementConfig | None = None,
    now_utc: datetime | None = None,
) -> Restaurant:
    """Restore an archived restaurant after re-checking subscription expiry and quota under lock."""
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise LookupError(f"Restaurant '{restaurant_id}' not found.")
    if restaurant.account_subscription_id is None:
        raise SubscriptionMissingError(
            "Restaurant is missing an account_subscription_id; failing closed."
        )
    if restaurant.status != "archived":
        return restaurant

    lock_subscription_and_check_restaurant_capacity(
        session,
        restaurant.account_subscription_id,
        config=config,
        now_utc=now_utc,
    )
    restaurant.status = "active"
    session.flush()
    return restaurant


def change_subscription_plan(
    session: Session,
    *,
    subscription_id: uuid.UUID,
    target_plan_code: str | PlanCode,
    expected_version: int,
    actor_user_id: uuid.UUID | None = None,
    actor_email: str = "system",
    reason: str | None = None,
    idempotency_key: str | None = None,
    config: EntitlementConfig | None = None,
    now_utc: datetime | None = None,
) -> AccountSubscription:
    """Change a subscription's paid plan with idempotency, optimistic lock, and R144 guard."""
    target = parse_plan_code(target_plan_code)

    sub = session.execute(
        select(AccountSubscription)
        .where(AccountSubscription.id == subscription_id)
        .with_for_update()
    ).scalar_one_or_none()
    if sub is None:
        raise SubscriptionMissingError(f"AccountSubscription '{subscription_id}' not found.")

    if idempotency_key:
        prior_event = session.execute(
            select(SubscriptionEvent).where(
                SubscriptionEvent.subscription_id == sub.id,
                SubscriptionEvent.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if prior_event is not None:
            return sub

    if sub.version != expected_version:
        raise SubscriptionConflictError(
            EntitlementErrorCode.CONCURRENCY_CONFLICT,
            f"Subscription version conflict: expected {expected_version}, found {sub.version}.",
        )

    now = _normalize_utc(now_utc)
    effective_status = resolve_effective_status(sub, now)
    if not is_status_entitled_for_writes(sub, effective_status, now):
        raise SubscriptionForbiddenError(
            EntitlementErrorCode.ACTIVATION_REQUIRES_OPERATOR,
            "Reactivating an expired, canceled, or suspended subscription requires operator approval.",
        )

    cfg = config or load_entitlement_config()
    overrides = list_active_overrides(session, sub.id)
    target_limit: int | None = cfg.plans[target].entitlements.max_restaurants
    for ov in overrides:
        expires_at = _normalize_utc(ov.expires_at) if ov.expires_at is not None else None
        if expires_at is not None and expires_at <= now:
            continue
        if ov.feature_key == "max_restaurants":
            validated = validate_override_value(ov.feature_key, ov.value_json)
            assert validated is None or (isinstance(validated, int) and not isinstance(validated, bool))
            target_limit = validated

    active_count, _ = count_subscription_restaurants(session, sub.id)
    if target_limit is not None and active_count > target_limit:
        raise SubscriptionConflictError(
            EntitlementErrorCode.DOWNGRADE_EXCEEDS_RESTAURANT_LIMIT,
            (
                f"Cannot downgrade to '{target.value}' (max_restaurants={target_limit}) "
                f"with {active_count} active restaurants. Archive excess locations first."
            ),
            current_usage=active_count,
            limit=target_limit,
        )

    previous_state = _redacted_subscription_state(sub)
    sub.plan_code = target.value
    sub.version += 1
    session.flush()
    session.add(
        SubscriptionEvent(
            id=uuid.uuid4(),
            subscription_id=sub.id,
            event_type="plan_changed",
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            idempotency_key=idempotency_key,
            previous_state=previous_state,
            new_state=_redacted_subscription_state(sub),
            reason=reason,
        )
    )
    session.flush()
    return sub


def set_entitlement_override(
    session: Session,
    *,
    subscription_id: uuid.UUID,
    feature_key: str,
    value: bool | int | None,
    reason: str,
    created_by_email: str,
    created_by_user_id: uuid.UUID | None = None,
    expires_at: datetime | None = None,
) -> SubscriptionEntitlementOverride:
    """Upsert a per-subscription entitlement override and record an audited event."""
    validated_value = validate_override_value(feature_key, value)
    cleaned_reason = (reason or "").strip()
    if not cleaned_reason:
        raise ValueError("Override reason must be non-empty.")

    sub = session.execute(
        select(AccountSubscription)
        .where(AccountSubscription.id == subscription_id)
        .with_for_update()
    ).scalar_one_or_none()
    if sub is None:
        raise SubscriptionMissingError(f"AccountSubscription '{subscription_id}' not found.")

    existing = session.execute(
        select(SubscriptionEntitlementOverride).where(
            SubscriptionEntitlementOverride.subscription_id == subscription_id,
            SubscriptionEntitlementOverride.feature_key == feature_key,
        )
    ).scalar_one_or_none()

    previous_state: dict[str, Any] = {}
    if existing is not None:
        previous_state = {
            "feature_key": existing.feature_key,
            "value": existing.value_json,
            "expires_at": existing.expires_at.isoformat() if existing.expires_at else None,
        }
        existing.value_json = validated_value
        existing.reason = cleaned_reason
        existing.expires_at = expires_at
        existing.created_by_user_id = created_by_user_id
        existing.created_by_email = created_by_email
        override = existing
    else:
        override = SubscriptionEntitlementOverride(
            id=uuid.uuid4(),
            subscription_id=subscription_id,
            feature_key=feature_key,
            value_json=validated_value,
            reason=cleaned_reason,
            expires_at=expires_at,
            created_by_user_id=created_by_user_id,
            created_by_email=created_by_email,
        )
        session.add(override)

    session.flush()
    session.add(
        SubscriptionEvent(
            id=uuid.uuid4(),
            subscription_id=subscription_id,
            event_type="override_set",
            actor_user_id=created_by_user_id,
            actor_email=created_by_email,
            previous_state=previous_state,
            new_state={
                "feature_key": override.feature_key,
                "value": override.value_json,
                "expires_at": override.expires_at.isoformat() if override.expires_at else None,
            },
            reason=cleaned_reason,
        )
    )
    session.flush()
    return override


def resolve_restaurant_entitlements(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    config: EntitlementConfig | None = None,
    now_utc: datetime | None = None,
) -> RestaurantEntitlementProjection:
    """Resolve a restaurant's tenant-safe entitlement projection (fail-closed if unlinked)."""
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise LookupError(f"Restaurant '{restaurant_id}' not found.")
    if restaurant.account_subscription_id is None:
        raise SubscriptionMissingError(
            "Restaurant is missing an account_subscription_id; failing closed."
        )

    sub = session.get(AccountSubscription, restaurant.account_subscription_id)
    if sub is None:
        raise SubscriptionMissingError(
            "Linked account subscription not found; failing closed."
        )

    cfg = config or load_entitlement_config()
    now = _normalize_utc(now_utc)
    overrides = list_active_overrides(session, sub.id)
    resolved = resolve_entitlements(sub, overrides, cfg, now)
    return project_restaurant_entitlements(restaurant.id, sub, resolved)


def backfill_subscriptions_for_existing_restaurants(
    session: Session,
    *,
    default_plan_code: str | PlanCode = PlanCode.STARTER,
    trial_days: int = 14,
    config: EntitlementConfig | None = None,
    now_utc: datetime | None = None,
) -> dict[str, int]:
    """Idempotently link unlinked restaurants to owner subscriptions with grandfathering."""
    plan = parse_plan_code(default_plan_code)
    if trial_days < 1:
        raise ValueError("trial_days must be >= 1.")

    cfg = config or load_entitlement_config()
    default_limit = cfg.plans[plan].entitlements.max_restaurants
    now = _normalize_utc(now_utc)

    unlinked = (
        session.execute(
            select(Restaurant).where(Restaurant.account_subscription_id.is_(None))
        )
        .scalars()
        .all()
    )

    owner_to_restaurants: dict[uuid.UUID, list[Restaurant]] = {}
    for restaurant in unlinked:
        owner_id = session.execute(
            select(RestaurantMembership.user_id)
            .join(UserProfile, UserProfile.id == RestaurantMembership.user_id)
            .where(
                RestaurantMembership.restaurant_id == restaurant.id,
                RestaurantMembership.role == "owner",
                UserProfile.account_role != "chef",
            )
            .order_by(RestaurantMembership.created_at.asc(), RestaurantMembership.id.asc())
            .limit(1)
        ).scalar_one_or_none()
        if owner_id is None:
            continue
        owner_to_restaurants.setdefault(owner_id, []).append(restaurant)

    subscriptions_created = 0
    restaurants_linked = 0
    overrides_created = 0

    for owner_id, restaurants in owner_to_restaurants.items():
        sub = get_owner_subscription(session, owner_id)
        if sub is None:
            sub = AccountSubscription(
                id=uuid.uuid4(),
                owner_user_id=owner_id,
                plan_code=plan.value,
                status=SubscriptionStatus.TRIALING.value,
                trial_started_at=now,
                trial_ends_at=now + timedelta(days=trial_days),
                pricing_status="tbd",
                version=1,
            )
            session.add(sub)
            session.flush()
            subscriptions_created += 1

        for restaurant in restaurants:
            restaurant.account_subscription_id = sub.id
            restaurants_linked += 1
        session.flush()

        active_count, _ = count_subscription_restaurants(session, sub.id)
        if default_limit is not None and active_count > default_limit:
            existing_override = session.execute(
                select(SubscriptionEntitlementOverride).where(
                    SubscriptionEntitlementOverride.subscription_id == sub.id,
                    SubscriptionEntitlementOverride.feature_key == "max_restaurants",
                )
            ).scalar_one_or_none()
            if existing_override is None:
                session.add(
                    SubscriptionEntitlementOverride(
                        id=uuid.uuid4(),
                        subscription_id=sub.id,
                        feature_key="max_restaurants",
                        value_json=active_count,
                        reason="grandfather_pre_slice_a_restaurants",
                        expires_at=None,
                        created_by_user_id=None,
                        created_by_email="system",
                    )
                )
                overrides_created += 1
                session.add(
                    SubscriptionEvent(
                        id=uuid.uuid4(),
                        subscription_id=sub.id,
                        event_type="grandfathered",
                        actor_user_id=None,
                        actor_email="system",
                        idempotency_key=f"backfill_grandfather_{sub.id}",
                        previous_state={},
                        new_state={
                            "plan_code": sub.plan_code,
                            "status": sub.status,
                            "pricing_status": sub.pricing_status,
                            "grandfathered_max_restaurants": active_count,
                        },
                        reason="grandfather_pre_slice_a_restaurants",
                    )
                )
                session.flush()
        else:
            existing_init = session.execute(
                select(SubscriptionEvent).where(
                    SubscriptionEvent.subscription_id == sub.id,
                    SubscriptionEvent.idempotency_key == f"backfill_init_{sub.id}",
                )
            ).scalar_one_or_none()
            if existing_init is None:
                session.add(
                    SubscriptionEvent(
                        id=uuid.uuid4(),
                        subscription_id=sub.id,
                        event_type="trial_started",
                        actor_user_id=None,
                        actor_email="system",
                        idempotency_key=f"backfill_init_{sub.id}",
                        previous_state={},
                        new_state={
                            "plan_code": sub.plan_code,
                            "status": sub.status,
                            "pricing_status": sub.pricing_status,
                            "linked_restaurants": active_count,
                        },
                        reason="slice_a1_backfill_init",
                    )
                )
                session.flush()

    return {
        "subscriptions_created": subscriptions_created,
        "restaurants_linked": restaurants_linked,
        "overrides_created": overrides_created,
    }


__all__ = [
    "EntitlementDeniedError",
    "SubscriptionConflictError",
    "SubscriptionError",
    "SubscriptionForbiddenError",
    "SubscriptionMissingError",
    "backfill_subscriptions_for_existing_restaurants",
    "change_subscription_plan",
    "count_subscription_restaurants",
    "create_restaurant_under_subscription",
    "ensure_owner_subscription",
    "get_owner_subscription",
    "list_active_overrides",
    "lock_subscription_and_check_restaurant_capacity",
    "resolve_restaurant_entitlements",
    "set_entitlement_override",
    "unarchive_restaurant_under_subscription",
]
