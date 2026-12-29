"""Pure, deterministic subscription status and entitlement resolver (zero DB imports)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Any, Protocol, Sequence
import uuid

from backend.app.services.subscriptions.config import (
    ALL_FEATURE_KEYS,
    BOOLEAN_FEATURE_KEYS,
    QUOTA_FEATURE_KEYS,
    EntitlementConfig,
    EntitlementErrorCode,
    PlanCode,
    SubscriptionStatus,
    parse_plan_code,
    validate_override_value,
)


class SubscriptionLike(Protocol):
    plan_code: str
    status: str
    trial_ends_at: datetime | None
    current_period_ends_at: datetime | None
    grace_ends_at: datetime | None


class OverrideLike(Protocol):
    feature_key: str
    value_json: Any
    expires_at: datetime | None


class EntitlementDeniedError(RuntimeError):
    """Structured denial raised when an entitlement, expiry, or quota check blocks an action."""

    def __init__(
        self,
        *,
        code: EntitlementErrorCode,
        detail: str,
        plan_code: PlanCode,
        subscription_status: SubscriptionStatus,
        feature_key: str | None = None,
        current_usage: int | None = None,
        limit: int | None = None,
        upgrade_required: bool = True,
        http_status: int = 403,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.feature_key = feature_key
        self.plan_code = plan_code
        self.subscription_status = subscription_status
        self.current_usage = current_usage
        self.limit = limit
        self.upgrade_required = upgrade_required
        self.http_status = http_status

    def to_error_payload(self, request_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "error": "entitlement_denied",
            "code": self.code.value,
            "detail": self.detail,
            "feature_key": self.feature_key,
            "plan_code": self.plan_code.value,
            "subscription_status": self.subscription_status.value,
            "current_usage": self.current_usage,
            "limit": self.limit,
            "upgrade_required": self.upgrade_required,
        }
        if request_id is not None:
            payload["request_id"] = request_id
        return payload


@dataclass(frozen=True)
class ResolvedOverride:
    """Single active override applied on top of a tier default."""

    feature_key: str
    value: bool | int | None
    expires_at: datetime | None = None


@dataclass(frozen=True)
class ResolvedEntitlements:
    """Deterministic resolved entitlement snapshot for an account subscription."""

    plan_code: PlanCode
    stored_status: SubscriptionStatus
    effective_status: SubscriptionStatus
    is_entitled_for_writes: bool
    read_only_access: bool
    data_export_allowed: bool
    plan_selection_allowed: bool
    trial_days_remaining: int | None
    entitlements: dict[str, bool | int | None]
    active_overrides: tuple[ResolvedOverride, ...]
    pricing_status: str = "tbd"
    pricing_configured: bool = False
    credits_status: str = "tbd"
    credits_configured: bool = False


@dataclass(frozen=True)
class RestaurantEntitlementProjection:
    """Tenant-safe restaurant entitlement projection (no owner PII or sibling counts)."""

    restaurant_id: uuid.UUID
    plan_code: PlanCode
    effective_status: SubscriptionStatus
    is_entitled_for_writes: bool
    read_only_access: bool
    data_export_allowed: bool
    trial_ends_at: datetime | None
    entitlements: dict[str, bool | int | None]


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def resolve_effective_status(
    subscription: SubscriptionLike,
    now_utc: datetime,
) -> SubscriptionStatus:
    """Compute effective subscription status lazily without requiring a cron sweeper."""
    now = _ensure_utc(now_utc)
    assert now is not None
    stored = SubscriptionStatus(subscription.status)
    trial_ends_at = _ensure_utc(subscription.trial_ends_at)
    grace_ends_at = _ensure_utc(subscription.grace_ends_at)

    if stored == SubscriptionStatus.TRIALING and trial_ends_at is not None and now >= trial_ends_at:
        return SubscriptionStatus.TRIAL_EXPIRED
    if stored == SubscriptionStatus.PAST_DUE and grace_ends_at is not None and now >= grace_ends_at:
        return SubscriptionStatus.SUSPENDED
    return stored


def is_status_entitled_for_writes(
    subscription: SubscriptionLike,
    effective_status: SubscriptionStatus,
    now_utc: datetime,
) -> bool:
    """Determine whether the subscription permits gated write/AI/creation operations."""
    now = _ensure_utc(now_utc)
    assert now is not None
    if effective_status in (
        SubscriptionStatus.TRIALING,
        SubscriptionStatus.ACTIVE,
        SubscriptionStatus.PAST_DUE,
    ):
        return True
    if effective_status in (SubscriptionStatus.TRIAL_EXPIRED, SubscriptionStatus.SUSPENDED):
        return False
    if effective_status == SubscriptionStatus.CANCELED:
        period_end = _ensure_utc(subscription.current_period_ends_at)
        return period_end is not None and now < period_end
    return False


def status_denial_code(effective_status: SubscriptionStatus) -> EntitlementErrorCode:
    """Map a non-entitled effective status to its standardized denial error code."""
    if effective_status == SubscriptionStatus.TRIAL_EXPIRED:
        return EntitlementErrorCode.TRIAL_EXPIRED
    if effective_status == SubscriptionStatus.CANCELED:
        return EntitlementErrorCode.SUBSCRIPTION_CANCELED
    return EntitlementErrorCode.SUBSCRIPTION_SUSPENDED


def _status_denial_detail(effective_status: SubscriptionStatus) -> str:
    if effective_status == SubscriptionStatus.TRIAL_EXPIRED:
        return (
            "Your trial has expired. Existing restaurant data remains available in read-only "
            "and export mode; select a paid plan to resume write and creation operations."
        )
    if effective_status == SubscriptionStatus.CANCELED:
        return (
            "Your subscription is canceled and its access period has ended. Existing data "
            "remains available in read-only and export mode."
        )
    return (
        "Your subscription is suspended. Existing data remains available in read-only "
        "and export mode; contact support or reactivate to resume writes."
    )


def resolve_entitlements(
    subscription: SubscriptionLike,
    overrides: Sequence[OverrideLike],
    config: EntitlementConfig,
    now_utc: datetime,
) -> ResolvedEntitlements:
    """Resolve effective entitlements deterministically from status, overrides, and config.

    Precedence (highest -> lowest):
      1. Lifecycle status gate (trial_expired, suspended, post-period canceled block writes
         while preserving read-only, export, and plan selection — zero silent Free downgrade).
      2. Active per-subscription overrides (expires_at IS NULL or expires_at > now_utc).
      3. Validated entitlement config matrix (runtime override or versioned default JSON).
    """
    now = _ensure_utc(now_utc)
    assert now is not None

    plan_code = parse_plan_code(subscription.plan_code)
    stored_status = SubscriptionStatus(subscription.status)
    effective_status = resolve_effective_status(subscription, now)
    writes_enabled = is_status_entitled_for_writes(subscription, effective_status, now)

    entitlement_map: dict[str, bool | int | None] = config.plans[plan_code].entitlements.model_dump()
    active_overrides: list[ResolvedOverride] = []

    for override in overrides:
        expires_at = _ensure_utc(override.expires_at)
        if expires_at is not None and expires_at <= now:
            continue
        validated = validate_override_value(override.feature_key, override.value_json)
        entitlement_map[override.feature_key] = validated
        active_overrides.append(
            ResolvedOverride(
                feature_key=override.feature_key,
                value=validated,
                expires_at=expires_at,
            )
        )

    trial_ends_at = _ensure_utc(subscription.trial_ends_at)
    trial_days_remaining: int | None = None
    if effective_status == SubscriptionStatus.TRIALING and trial_ends_at is not None:
        seconds_left = (trial_ends_at - now).total_seconds()
        trial_days_remaining = max(0, math.ceil(seconds_left / 86400))
    elif effective_status == SubscriptionStatus.TRIAL_EXPIRED:
        trial_days_remaining = 0

    return ResolvedEntitlements(
        plan_code=plan_code,
        stored_status=stored_status,
        effective_status=effective_status,
        is_entitled_for_writes=writes_enabled,
        read_only_access=True,
        data_export_allowed=True,
        plan_selection_allowed=True,
        trial_days_remaining=trial_days_remaining,
        entitlements=entitlement_map,
        active_overrides=tuple(active_overrides),
        pricing_status="tbd",
        pricing_configured=False,
        credits_status="tbd",
        credits_configured=False,
    )


def assert_feature_entitled(
    resolved: ResolvedEntitlements,
    feature_key: str,
    *,
    allow_read_only_on_expired: bool = False,
) -> None:
    """Assert that a boolean feature flag is entitled under current subscription status."""
    if feature_key not in ALL_FEATURE_KEYS:
        raise ValueError(f"Unknown entitlement feature_key '{feature_key}'.")
    if feature_key not in BOOLEAN_FEATURE_KEYS:
        raise ValueError(f"Feature key '{feature_key}' is a quota key; use assert_quota_available.")

    if not resolved.is_entitled_for_writes and not allow_read_only_on_expired:
        raise EntitlementDeniedError(
            code=status_denial_code(resolved.effective_status),
            detail=_status_denial_detail(resolved.effective_status),
            feature_key=feature_key,
            plan_code=resolved.plan_code,
            subscription_status=resolved.effective_status,
        )

    if not bool(resolved.entitlements.get(feature_key, False)):
        raise EntitlementDeniedError(
            code=EntitlementErrorCode.FEATURE_NOT_ENTITLED,
            detail=(
                f"Feature '{feature_key}' is not included in the "
                f"'{resolved.plan_code.value}' plan."
            ),
            feature_key=feature_key,
            plan_code=resolved.plan_code,
            subscription_status=resolved.effective_status,
        )


def assert_quota_available(
    resolved: ResolvedEntitlements,
    feature_key: str,
    current_usage: int,
    increment: int = 1,
) -> None:
    """Assert that consuming ``increment`` more units stays within the resolved quota."""
    if feature_key not in QUOTA_FEATURE_KEYS:
        raise ValueError(f"Unknown quota feature_key '{feature_key}'.")
    if increment < 0:
        raise ValueError("increment must be >= 0.")

    if not resolved.is_entitled_for_writes:
        raise EntitlementDeniedError(
            code=status_denial_code(resolved.effective_status),
            detail=_status_denial_detail(resolved.effective_status),
            feature_key=feature_key,
            plan_code=resolved.plan_code,
            subscription_status=resolved.effective_status,
            current_usage=current_usage,
            limit=resolved.entitlements.get(feature_key)
            if not isinstance(resolved.entitlements.get(feature_key), bool)
            else None,
        )

    limit = resolved.entitlements.get(feature_key)
    if limit is None:
        return
    assert isinstance(limit, int) and not isinstance(limit, bool)
    if current_usage + increment > limit:
        raise EntitlementDeniedError(
            code=EntitlementErrorCode.PLAN_LIMIT_REACHED,
            detail=(
                f"Your current '{resolved.plan_code.value}' plan allows up to "
                f"{limit} for '{feature_key}' (current usage: {current_usage})."
            ),
            feature_key=feature_key,
            plan_code=resolved.plan_code,
            subscription_status=resolved.effective_status,
            current_usage=current_usage,
            limit=limit,
        )


def project_restaurant_entitlements(
    restaurant_id: uuid.UUID,
    subscription: SubscriptionLike,
    resolved: ResolvedEntitlements,
) -> RestaurantEntitlementProjection:
    """Build a tenant-safe restaurant entitlement projection without owner PII or sibling counts."""
    return RestaurantEntitlementProjection(
        restaurant_id=restaurant_id,
        plan_code=resolved.plan_code,
        effective_status=resolved.effective_status,
        is_entitled_for_writes=resolved.is_entitled_for_writes,
        read_only_access=resolved.read_only_access,
        data_export_allowed=resolved.data_export_allowed,
        trial_ends_at=_ensure_utc(subscription.trial_ends_at),
        entitlements=dict(resolved.entitlements),
    )
