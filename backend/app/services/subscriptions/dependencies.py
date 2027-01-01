"""FastAPI dependency helpers for account- and restaurant-scoped entitlement enforcement."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import uuid

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import text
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
from backend.app.db.models import AccountSubscription, Restaurant
from backend.app.services.subscriptions.config import (
    ALL_FEATURE_KEYS,
    BOOLEAN_FEATURE_KEYS,
    EntitlementConfig,
    load_entitlement_config,
)
from backend.app.services.subscriptions.resolver import (
    EntitlementDeniedError,
    ResolvedEntitlements,
    assert_feature_entitled,
    resolve_entitlements,
    status_denial_code,
)
from backend.app.services.subscriptions.service import (
    SubscriptionMissingError,
    ensure_owner_subscription,
    list_active_overrides,
)


@dataclass(frozen=True)
class EntitlementContext:
    """Restaurant-scoped RBAC context paired with resolved account subscription entitlements."""

    access: RestaurantAccessContext
    subscription: AccountSubscription
    resolved: ResolvedEntitlements


@dataclass(frozen=True)
class AccountEntitlementContext:
    """Account-scoped non-chef user paired with resolved subscription entitlements."""

    user: AuthenticatedUser
    subscription: AccountSubscription
    resolved: ResolvedEntitlements


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def set_rls_guc(session: Session, name: str, value: str) -> None:
    """Set a transaction-local PostgreSQL GUC (no-op on SQLite test harnesses)."""
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        session.execute(
            text("SELECT set_config(:k, :v, true)"),
            {"k": name, "v": value},
        )


def get_entitlement_config(request: Request) -> EntitlementConfig:
    """Return startup-validated EntitlementConfig from app state."""
    cfg = getattr(request.app.state, "entitlement_config", None)
    if cfg is not None:
        return cfg
    settings: Settings | None = getattr(request.app.state, "settings", None)
    return load_entitlement_config(settings)


def _enforce_status_or_feature(
    resolved: ResolvedEntitlements,
    feature_key: str | None,
    *,
    allow_read_only_on_expired: bool,
    require_writes: bool,
) -> None:
    if feature_key is not None:
        if feature_key not in ALL_FEATURE_KEYS:
            raise ValueError(f"Unknown entitlement feature_key '{feature_key}'.")
        if feature_key in BOOLEAN_FEATURE_KEYS:
            assert_feature_entitled(
                resolved,
                feature_key,
                allow_read_only_on_expired=allow_read_only_on_expired,
            )
            return
    if require_writes and not resolved.is_entitled_for_writes:
        raise EntitlementDeniedError(
            code=status_denial_code(resolved.effective_status),
            detail=(
                "Your subscription does not permit write or creation operations in its "
                f"current state ('{resolved.effective_status.value}'). Existing data "
                "remains available in read-only and export mode."
            ),
            feature_key=feature_key,
            plan_code=resolved.plan_code,
            subscription_status=resolved.effective_status,
        )


def resolve_restaurant_subscription_or_fail_closed(
    session: Session,
    request: Request,
    restaurant: Restaurant,
) -> tuple[AccountSubscription, ResolvedEntitlements]:
    """Load and resolve a restaurant's owning subscription, failing closed when unlinked."""
    if restaurant.account_subscription_id is None:
        raise SubscriptionMissingError(
            "Restaurant is missing an account_subscription_id; failing closed."
        )
    sub = session.get(AccountSubscription, restaurant.account_subscription_id)
    if sub is None:
        raise SubscriptionMissingError(
            "Linked account subscription not found; failing closed."
        )
    cfg = get_entitlement_config(request)
    overrides = list_active_overrides(session, sub.id)
    resolved = resolve_entitlements(sub, overrides, cfg, _utcnow())
    return sub, resolved


def require_entitlement(
    feature_key: str | None = None,
    *,
    minimum_role: RestaurantRole = RestaurantRole.STAFF,
    allow_read_only_on_expired: bool = False,
    require_writes: bool = True,
):
    """FastAPI dependency enforcing restaurant RBAC + subscription status + feature flag."""

    def _dependency(
        restaurant_id: uuid.UUID,
        request: Request,
        access: RestaurantAccessContext = Depends(require_restaurant_role(minimum_role)),
        session: Session = Depends(get_db_session),
    ) -> EntitlementContext:
        set_rls_guc(session, "app.current_restaurant_id", str(access.restaurant_id))
        set_rls_guc(session, "app.current_user_id", str(access.user.user_id))

        restaurant = session.get(Restaurant, access.restaurant_id)
        if restaurant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Restaurant not found.",
            )

        sub, resolved = resolve_restaurant_subscription_or_fail_closed(
            session, request, restaurant
        )
        request.state.resolved_entitlements = resolved
        _enforce_status_or_feature(
            resolved,
            feature_key,
            allow_read_only_on_expired=allow_read_only_on_expired,
            require_writes=require_writes,
        )
        return EntitlementContext(access=access, subscription=sub, resolved=resolved)

    return _dependency


def require_account_entitlement(
    feature_key: str | None = None,
    *,
    allow_read_only_on_expired: bool = False,
    require_writes: bool = True,
):
    """FastAPI dependency enforcing non-chef auth + account subscription entitlement."""

    def _dependency(
        request: Request,
        user: AuthenticatedUser = Depends(require_non_chef_user),
        session: Session = Depends(get_db_session),
    ) -> AccountEntitlementContext:
        set_rls_guc(session, "app.current_user_id", str(user.user_id))

        cfg = get_entitlement_config(request)
        settings: Settings | None = getattr(request.app.state, "settings", None)
        sub, _ = ensure_owner_subscription(
            session, user.user_id, config=cfg, settings=settings
        )
        overrides = list_active_overrides(session, sub.id)
        resolved = resolve_entitlements(sub, overrides, cfg, _utcnow())
        request.state.resolved_entitlements = resolved
        _enforce_status_or_feature(
            resolved,
            feature_key,
            allow_read_only_on_expired=allow_read_only_on_expired,
            require_writes=require_writes,
        )
        return AccountEntitlementContext(user=user, subscription=sub, resolved=resolved)

    return _dependency


def enforce_restaurant_entitlement(
    session: Session,
    request: Request,
    restaurant: Restaurant,
    feature_key: str,
    *,
    allow_read_only_on_expired: bool = False,
) -> ResolvedEntitlements:
    """Enforce a feature entitlement on a restaurant-backed route.

    For routes whose auth is not ``require_restaurant_role`` (public guest
    routes, chef/KDS routes): the caller performs its own auth first, then
    this resolves the restaurant's owning subscription and fails closed
    (``403`` entitlement payload) when the subscription is expired,
    suspended, canceled past its access period, unlinked, or the feature
    flag is off. Reads must not call this with the default
    ``allow_read_only_on_expired=False``; read-only/export access is
    preserved on expiry.
    """
    _, resolved = resolve_restaurant_subscription_or_fail_closed(
        session, request, restaurant
    )
    request.state.resolved_entitlements = resolved
    _enforce_status_or_feature(
        resolved,
        feature_key,
        allow_read_only_on_expired=allow_read_only_on_expired,
        require_writes=True,
    )
    return resolved


def enforce_public_restaurant_entitlement(
    session: Session,
    request: Request,
    restaurant: Restaurant,
    feature_key: str,
    *,
    allow_read_only_on_expired: bool = False,
) -> ResolvedEntitlements:
    """Enforce a feature entitlement on public guest routes backed by a restaurant."""
    return enforce_restaurant_entitlement(
        session,
        request,
        restaurant,
        feature_key,
        allow_read_only_on_expired=allow_read_only_on_expired,
    )


__all__ = [
    "AccountEntitlementContext",
    "EntitlementContext",
    "enforce_public_restaurant_entitlement",
    "enforce_restaurant_entitlement",
    "get_entitlement_config",
    "require_account_entitlement",
    "require_entitlement",
    "resolve_restaurant_subscription_or_fail_closed",
    "set_rls_guc",
]
