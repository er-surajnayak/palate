"""Slice D subscription lifecycle service (R147/R149/R150) on Slice A1.

A1 owns the account subscription, entitlement config/resolver, overrides and
events ledger. Slice D adds plan-change scheduling/excess resolution, manual
subscription invoices and paid add-ons referencing that account subscription.
Manual/offline first; invoices are distinct from guest-order bills.
"""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from backend.app.db.models import (
    AccountSubscription,
    AuditLog,
    Restaurant,
    RestaurantMembership,
    RestaurantSubscriptionAddOn,
    RestaurantTable,
    SubscriptionAddOnCatalog,
    SubscriptionEntitlementOverride,
    SubscriptionEvent,
    SubscriptionInvoice,
    SubscriptionInvoiceLineItem,
    SubscriptionInvoicePayment,
    SubscriptionPlanChange,
)
from backend.app.core.config import get_settings
from backend.app.services.billing import (
    BillingConflictError,
    BillingValidationError,
    validate_payment_submission,
)
from backend.app.services.subscriptions.config import (
    PlanDefinition,
    load_entitlement_config,
)
from backend.app.services.subscriptions.entitlements import (
    AddOnEntitlements,
    PlanCode,
    PlanEntitlements,
    SubscriptionState,
    SubscriptionValidationError,
    parse_plan_code,
    preview_plan_change,
)
from backend.app.services.subscriptions.resolver import resolve_entitlements
from backend.app.services.subscriptions.service import (
    SubscriptionConflictError as A1SubscriptionConflictError,
    SubscriptionError as A1SubscriptionError,
    change_subscription_plan,
    count_subscription_restaurants,
    ensure_owner_subscription,
    get_owner_subscription,
    list_active_overrides,
    set_entitlement_override,
)


class SubscriptionNotFoundError(LookupError):
    pass


class LifecycleConflictError(RuntimeError):
    pass


# Backwards-compatible name for the router; A1's conflict type is distinct.
SubscriptionConflictError = LifecycleConflictError


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _audit(session: Session, restaurant_id: uuid.UUID, action: str, actor_email: str, details: dict) -> None:
    session.add(AuditLog(restaurant_id=restaurant_id, action=action, actor=actor_email, details=details))


def plan_definitions() -> list[PlanDefinition]:
    cfg = load_entitlement_config()
    return [cfg.plans[code] for code in PlanCode if code in cfg.plans]


def config_for(plan: str | PlanCode) -> PlanDefinition:
    code = parse_plan_code(plan)
    cfg = load_entitlement_config()
    try:
        return cfg.plans[code]
    except KeyError as exc:
        raise SubscriptionValidationError(f"No entitlement configuration for plan {code.value!r}") from exc


def _state(row: AccountSubscription) -> SubscriptionState:
    return {
        "trialing": SubscriptionState.TRIAL,
        "active": SubscriptionState.ACTIVE,
        "past_due": SubscriptionState.PAST_DUE,
        "trial_expired": SubscriptionState.PAST_DUE,
        "canceled": SubscriptionState.CANCELLED,
        "suspended": SubscriptionState.PAST_DUE,
    }.get(row.status, SubscriptionState.PAST_DUE)


def _entitlements(
    row: PlanDefinition,
    *,
    subscription: AccountSubscription | None = None,
    session: Session | None = None,
) -> PlanEntitlements:
    values = row.entitlements
    tables = values.max_tables_per_restaurant
    outlets = values.max_restaurants
    features = {
        key for key, value in values.model_dump().items() if value is True
    }
    if subscription is not None and session is not None:
        # A1 overrides carry across plan changes; apply them to both current
        # and target previews so grandfathering/add-ons are not lost.
        for override in list_active_overrides(session, subscription.id):
            if override.reason.startswith("slice_d_add_on"):
                continue  # preview adds active add-ons separately; avoid double-count
            if override.expires_at is not None and override.expires_at <= _now():
                continue
            if override.feature_key == "max_tables_per_restaurant":
                tables = override.value_json
            elif override.feature_key == "max_restaurants":
                outlets = override.value_json
            elif isinstance(override.value_json, bool):
                if override.value_json:
                    features.add(override.feature_key)
                else:
                    features.discard(override.feature_key)
    return PlanEntitlements(
        plan=parse_plan_code(row.plan_code),
        included_tables=tables,
        included_outlets=outlets,
        features=frozenset(features),
        commission_bps=None,
    )


def current_subscription(
    session: Session,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
) -> AccountSubscription | None:
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is not None and restaurant.account_subscription_id is not None:
        return session.get(AccountSubscription, restaurant.account_subscription_id)
    if actor_user_id is not None:
        return get_owner_subscription(session, actor_user_id)
    return None


def _require_subscription(
    session: Session,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
) -> AccountSubscription:
    subscription = current_subscription(session, restaurant_id, actor_user_id)
    if subscription is None:
        raise SubscriptionNotFoundError("No account subscription linked to this restaurant")
    return subscription


def _active_add_ons(session: Session, restaurant_id: uuid.UUID) -> list[RestaurantSubscriptionAddOn]:
    rows = list(
        session.scalars(
            select(RestaurantSubscriptionAddOn)
            .options(selectinload(RestaurantSubscriptionAddOn.catalog))
            .where(
                RestaurantSubscriptionAddOn.restaurant_id == restaurant_id,
                RestaurantSubscriptionAddOn.status == "active",
            )
            .order_by(RestaurantSubscriptionAddOn.created_at)
        )
    )
    now = _now()
    return [row for row in rows if row.ends_at is None or row.ends_at > now]


def _add_on_entitlements(rows: list[RestaurantSubscriptionAddOn]) -> AddOnEntitlements:
    return AddOnEntitlements(
        extra_tables=sum((row.catalog.extra_tables or 0) * row.quantity for row in rows),
        extra_outlets=sum((row.catalog.extra_outlets or 0) * row.quantity for row in rows),
        features=frozenset(feature for row in rows for feature in (row.catalog.features or [])),
    )


def _tables(session: Session, restaurant_id: uuid.UUID) -> list[RestaurantTable]:
    return list(
        session.scalars(
            select(RestaurantTable)
            .where(
                RestaurantTable.restaurant_id == restaurant_id,
                RestaurantTable.is_archived.is_(False),
            )
            .order_by(RestaurantTable.sort_order, RestaurantTable.created_at, RestaurantTable.name)
        )
    )


def _outlet_ids(
    session: Session,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    subscription: AccountSubscription | None = None,
) -> list[str]:
    if subscription is not None:
        ids = list(
            session.scalars(
                select(Restaurant.id).where(
                    Restaurant.account_subscription_id == subscription.id,
                    Restaurant.status != "archived",
                )
            )
        )
        if ids:
            return [str(value) for value in ids]
    if actor_user_id is not None:
        ids = list(
            session.scalars(
                select(RestaurantMembership.restaurant_id).where(
                    RestaurantMembership.user_id == actor_user_id,
                    RestaurantMembership.role == "owner",
                )
            )
        )
        if ids:
            return [str(value) for value in ids]
    return [str(restaurant_id)]


def serialize_config(row: PlanDefinition) -> dict:
    return {
        "plan_code": row.plan_code.value,
        "version": 1,
        "included_tables": row.entitlements.max_tables_per_restaurant,
        "included_outlets": row.entitlements.max_restaurants,
        "features": sorted(
            key for key, value in row.entitlements.model_dump().items() if value is True
        ),
        "commission_bps": None,
        "price_minor": row.monthly_price_minor,
        "currency": row.currency,
        "is_active": True,
    }


def serialize_subscription(
    row: AccountSubscription | None,
    *,
    session: Session | None = None,
) -> dict | None:
    if row is None:
        return None
    snapshot: dict = {
        "pricing_status": row.pricing_status,
        "version": row.version,
        "status": row.status,
    }
    if session is not None:
        resolved = resolve_entitlements(
            row, list_active_overrides(session, row.id), load_entitlement_config(), _now()
        )
        snapshot["effective_status"] = resolved.effective_status.value
        snapshot["entitlements"] = resolved.entitlements
    return {
        "id": str(row.id),
        "plan_code": row.plan_code,
        "state": _state(row).value,
        "status": row.status,
        "trial_started_at": _iso(row.trial_started_at),
        "trial_ends_at": _iso(row.trial_ends_at),
        "current_period_started_at": _iso(row.current_period_starts_at),
        "current_period_ends_at": _iso(row.current_period_ends_at),
        "cancelled_at": _iso(row.canceled_at),
        "entitlement_snapshot": snapshot,
    }


def serialize_plan_change(row: SubscriptionPlanChange) -> dict:
    return {
        "id": str(row.id),
        "from_plan": row.from_plan,
        "to_plan": row.to_plan,
        "status": row.status,
        "effective_at": _iso(row.effective_at),
        "excess_snapshot": row.excess_snapshot or {},
        "resolution": row.resolution or {},
        "applied_at": _iso(row.applied_at),
        "cancelled_at": _iso(row.cancelled_at),
        "created_at": _iso(row.created_at),
    }


def serialize_catalog(row: SubscriptionAddOnCatalog) -> dict:
    return {
        "code": row.code,
        "name": row.name,
        "description": row.description,
        "extra_tables": row.extra_tables,
        "extra_outlets": row.extra_outlets,
        "features": list(row.features or []),
        "price_minor": row.price_minor,
        "currency": row.currency,
        "is_active": row.is_active,
    }


def serialize_add_on(row: RestaurantSubscriptionAddOn) -> dict:
    return {
        "id": str(row.id),
        "catalog_code": row.catalog.code if row.catalog else None,
        "quantity": row.quantity,
        "status": row.status,
        "requested_at": _iso(row.requested_at),
        "activated_at": _iso(row.activated_at),
        "ends_at": _iso(row.ends_at),
        "note": row.note,
    }


def serialize_invoice(row: SubscriptionInvoice, *, detail: bool = False) -> dict:
    data = {
        "id": str(row.id),
        "invoice_number": row.invoice_number,
        "status": row.status,
        "currency": row.currency,
        "subtotal_minor": row.subtotal_minor,
        "tax_total_minor": row.tax_total_minor,
        "total_minor": row.total_minor,
        "paid_minor": row.paid_minor,
        "outstanding_minor": 0 if row.status == "void" else max(0, row.total_minor - row.paid_minor),
        "period_started_at": _iso(row.period_started_at),
        "period_ends_at": _iso(row.period_ends_at),
        "issued_at": _iso(row.issued_at),
        "due_at": _iso(row.due_at),
        "paid_at": _iso(row.paid_at),
        "voided_at": _iso(row.voided_at),
        "notes": row.notes,
        "created_at": _iso(row.created_at),
        "line_items": [],
        "payments": [],
    }
    if detail:
        data["line_items"] = [
            {
                "id": str(item.id),
                "description": item.description,
                "quantity": item.quantity,
                "unit_amount_minor": item.unit_amount_minor,
                "tax_bps": item.tax_bps,
                "tax_minor": item.tax_minor,
                "total_minor": item.total_minor,
            }
            for item in row.line_items
        ]
        data["payments"] = [
            {
                "id": str(payment.id),
                "method": payment.method,
                "status": payment.status,
                "amount_minor": payment.amount_minor,
                "reference_code": payment.reference_code,
                "notes": payment.notes,
                "recorded_at": _iso(payment.recorded_at),
                "recorded_by_email": payment.recorded_by_email,
            }
            for payment in row.payments
        ]
    return data


def get_overview(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None = None,
) -> dict:
    subscription = current_subscription(session, restaurant_id, actor_user_id)
    configs = plan_definitions()
    tables = _tables(session, restaurant_id)
    outlets = _outlet_ids(session, restaurant_id, actor_user_id, subscription)
    add_ons = _add_on_entitlements(_active_add_ons(session, restaurant_id))
    usage = {
        "tables_used": len(tables),
        "tables_allowance": None,
        "tables_excess": 0,
        "outlets_used": len(outlets),
        "outlets_allowance": None,
        "outlets_excess": 0,
        "plan_held_table_ids": [str(table.id) for table in tables if table.plan_hold_at],
    }
    if subscription is not None:
        current = _entitlements(
            config_for(subscription.plan_code), subscription=subscription, session=session
        )
        preview = preview_plan_change(
            current=current,
            target=current,
            state=_state(subscription),
            table_ids=[str(table.id) for table in tables],
            outlet_ids=outlets,
            add_ons=add_ons,
        )
        usage.update(
            tables_allowance=preview.tables.allowance,
            tables_excess=preview.tables.excess,
            outlets_allowance=preview.outlets.allowance,
            outlets_excess=preview.outlets.excess,
        )
    pending = session.scalar(
        select(SubscriptionPlanChange)
        .where(
            SubscriptionPlanChange.restaurant_id == restaurant_id,
            SubscriptionPlanChange.status.in_(["scheduled", "blocked_excess"]),
        )
        .order_by(SubscriptionPlanChange.created_at.desc())
    )
    invoices = list(
        session.scalars(
            select(SubscriptionInvoice).where(
                SubscriptionInvoice.restaurant_id == restaurant_id,
                SubscriptionInvoice.status.in_(["issued", "partially_paid", "overdue"]),
            )
        )
    )
    cfg = load_entitlement_config()
    return {
        "restaurant_id": str(restaurant_id),
        "subscription": serialize_subscription(subscription, session=session),
        "plans": [serialize_config(row) for row in configs],
        "trial_duration_days": get_settings().palate_subscription_trial_days,
        "usage": usage,
        "add_ons": get_add_ons(session, restaurant_id=restaurant_id),
        "pending_plan_change": serialize_plan_change(pending) if pending else None,
        "invoices_summary": {
            "open_count": len(invoices),
            "overdue_count": sum(1 for row in invoices if row.status == "overdue"),
            "outstanding_minor": sum(max(0, row.total_minor - row.paid_minor) for row in invoices),
            "currency": invoices[0].currency if invoices else "INR",
        },
    }


def start_trial(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_email: str,
) -> dict:
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise SubscriptionNotFoundError("Restaurant not found")
    subscription, created = ensure_owner_subscription(session, actor_user_id, settings=get_settings())
    if restaurant.account_subscription_id is None:
        restaurant.account_subscription_id = subscription.id
        session.flush()
        # Existing restaurants are grandfathered rather than silently blocked
        # when first linked, mirroring A1 backfill behaviour.
        active_count, _ = count_subscription_restaurants(session, subscription.id)
        limit = config_for(subscription.plan_code).entitlements.max_restaurants
        if limit is not None and active_count > limit:
            set_entitlement_override(
                session,
                subscription_id=subscription.id,
                feature_key="max_restaurants",
                value=active_count,
                reason="grandfather_pre_slice_d_restaurants",
                created_by_email=actor_email,
                created_by_user_id=actor_user_id,
            )
    elif restaurant.account_subscription_id != subscription.id:
        raise LifecycleConflictError("Restaurant is linked to another account subscription")
    if created:
        _audit(
            session,
            restaurant_id,
            "subscription_trial_started",
            actor_email,
            {
                "subscription_id": str(subscription.id),
                "plan_code": subscription.plan_code,
                "trial_days": get_settings().palate_subscription_trial_days,
            },
        )
    return get_overview(session, restaurant_id=restaurant_id, actor_user_id=actor_user_id)


def _preview(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    target_plan: str,
):
    subscription = _require_subscription(session, restaurant_id, actor_user_id)
    current_config = config_for(subscription.plan_code)
    target_config = config_for(target_plan)
    tables = _tables(session, restaurant_id)
    preview = preview_plan_change(
        current=_entitlements(current_config, subscription=subscription, session=session),
        target=_entitlements(target_config, subscription=subscription, session=session),
        state=_state(subscription),
        table_ids=[str(table.id) for table in tables],
        outlet_ids=_outlet_ids(session, restaurant_id, actor_user_id, subscription),
        add_ons=_add_on_entitlements(_active_add_ons(session, restaurant_id)),
    )
    return subscription, target_config, preview


def preview_change(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    target_plan: str,
) -> dict:
    _, target_config, preview = _preview(
        session,
        restaurant_id=restaurant_id,
        actor_user_id=actor_user_id,
        target_plan=target_plan,
    )

    def resource(value) -> dict:
        return {
            "used": value.used,
            "allowance": value.allowance,
            "excess": value.excess,
            "excess_ids": list(value.excess_ids),
        }

    return {
        "current_plan": preview.current_plan.value,
        "target_plan": preview.target_plan.value,
        "state": preview.state.value,
        "is_downgrade": preview.is_downgrade,
        "requires_excess_resolution": preview.requires_excess_resolution,
        "tables": resource(preview.tables),
        "outlets": resource(preview.outlets),
        "gained_features": sorted(preview.gained_features),
        "lost_features": sorted(preview.lost_features),
        "pricing_status": target_config.pricing_status,
        "target_price_minor": target_config.monthly_price_minor,
        "currency": target_config.currency,
    }


def _resolution_ids(resolution: dict | None) -> tuple[set[str], set[str]]:
    resolution = resolution or {}
    keep = {str(value) for value in resolution.get("keep_table_ids") or []}
    hold = {str(value) for value in resolution.get("plan_hold_table_ids") or []}
    if keep & hold:
        raise SubscriptionValidationError("A table cannot be both kept active and plan-held")
    return keep, hold


def create_plan_change(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_email: str,
    target_plan: str,
    effective_at: datetime | None = None,
    excess_resolution: dict | None = None,
    client_request_id: str | None = None,
) -> SubscriptionPlanChange:
    if client_request_id:
        existing = session.scalar(
            select(SubscriptionPlanChange).where(
                SubscriptionPlanChange.restaurant_id == restaurant_id,
                SubscriptionPlanChange.client_request_id == client_request_id,
            )
        )
        if existing is not None:
            return existing
    subscription, _, preview = _preview(
        session,
        restaurant_id=restaurant_id,
        actor_user_id=actor_user_id,
        target_plan=target_plan,
    )
    keep, hold = _resolution_ids(excess_resolution)
    excess_ids = set(preview.tables.excess_ids)
    # Owner may choose any tables to hold, provided the held count covers the
    # excess. Keeping a table explicitly means it must not be held.
    resolved = preview.tables.excess == 0 or len(hold) >= preview.tables.excess
    if preview.outlets.excess:
        resolved = False
    change = SubscriptionPlanChange(
        restaurant_id=restaurant_id,
        subscription_id=subscription.id,
        from_plan=subscription.plan_code,
        to_plan=preview.target_plan.value,
        status="scheduled" if resolved else "blocked_excess",
        effective_at=effective_at,
        excess_snapshot={
            "tables": {
                "used": preview.tables.used,
                "allowance": preview.tables.allowance,
                "excess": preview.tables.excess,
                "excess_ids": list(preview.tables.excess_ids),
            },
            "outlets": {
                "used": preview.outlets.used,
                "allowance": preview.outlets.allowance,
                "excess": preview.outlets.excess,
                "excess_ids": list(preview.outlets.excess_ids),
            },
            "suggested_excess_table_ids": sorted(excess_ids),
        },
        resolution={
            "keep_table_ids": sorted(keep),
            "plan_hold_table_ids": sorted(hold),
        },
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        client_request_id=client_request_id,
    )
    session.add(change)
    session.flush()
    _audit(
        session,
        restaurant_id,
        "subscription_plan_change_created",
        actor_email,
        {"plan_change_id": str(change.id), "from_plan": change.from_plan, "to_plan": change.to_plan, "status": change.status},
    )
    return change


def _get_plan_change(session: Session, restaurant_id: uuid.UUID, change_id: uuid.UUID) -> SubscriptionPlanChange:
    row = session.scalar(
        select(SubscriptionPlanChange).where(
            SubscriptionPlanChange.restaurant_id == restaurant_id,
            SubscriptionPlanChange.id == change_id,
        )
    )
    if row is None:
        raise SubscriptionNotFoundError("Plan change not found")
    return row


def apply_plan_change(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    change_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_email: str,
    excess_resolution: dict | None = None,
) -> SubscriptionPlanChange:
    change = _get_plan_change(session, restaurant_id, change_id)
    if change.status == "applied":
        return change
    if change.status == "cancelled":
        raise SubscriptionConflictError("Cancelled plan change cannot be applied")
    if change.effective_at and change.effective_at > _now():
        raise SubscriptionConflictError("Plan change is scheduled for a future effective date")
    if excess_resolution:
        keep, hold = _resolution_ids(excess_resolution)
        change.resolution = {
            "keep_table_ids": sorted(keep),
            "plan_hold_table_ids": sorted(hold),
        }
    subscription = _require_subscription(session, restaurant_id)
    if subscription.id != change.subscription_id:
        raise SubscriptionConflictError("Plan change belongs to a previous subscription")
    _, target_config, preview = _preview(
        session,
        restaurant_id=restaurant_id,
        actor_user_id=actor_user_id,
        target_plan=change.to_plan,
    )
    keep, hold = _resolution_ids(change.resolution)
    if preview.outlets.excess:
        change.status = "blocked_excess"
        raise SubscriptionConflictError(
            "Outlet excess must be resolved before applying this plan change"
        )
    if preview.tables.excess and len(hold) < preview.tables.excess:
        change.status = "blocked_excess"
        raise SubscriptionConflictError(
            "Choose which excess tables to plan-hold before applying this downgrade"
        )

    now = _now()
    tables = _tables(session, restaurant_id)
    for table in tables:
        if str(table.id) in hold:
            table.plan_hold_at = now
            table.plan_hold_reason = f"subscription_downgrade:{change.to_plan}"
        elif str(table.id) in keep or preview.tables.excess == 0:
            table.plan_hold_at = None
            table.plan_hold_reason = None
    # Paid add-ons are represented in A1 as entitlement overrides so the
    # resolver and A1 downgrade guard see the same allowance as Slice D.
    _sync_add_on_overrides(
        session,
        restaurant_id=restaurant_id,
        subscription=subscription,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        plan_code=change.to_plan,
    )
    try:
        change_subscription_plan(
            session,
            subscription_id=subscription.id,
            target_plan_code=change.to_plan,
            expected_version=subscription.version,
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            reason=f"slice_d_plan_change:{change.id}",
            idempotency_key=f"slice_d_plan_change_{change.id}",
        )
    except A1SubscriptionError as exc:
        raise LifecycleConflictError(str(exc)) from exc
    change.status = "applied"
    change.applied_at = now
    change.effective_at = change.effective_at or now
    session.flush()
    _audit(
        session,
        restaurant_id,
        "subscription_plan_change_applied",
        actor_email,
        {
            "plan_change_id": str(change.id),
            "from_plan": change.from_plan,
            "to_plan": change.to_plan,
            "plan_hold_table_ids": sorted(hold),
        },
    )
    return change


def cancel_plan_change(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    change_id: uuid.UUID,
    actor_email: str,
) -> SubscriptionPlanChange:
    change = _get_plan_change(session, restaurant_id, change_id)
    if change.status == "applied":
        raise SubscriptionConflictError("Applied plan change cannot be cancelled")
    if change.status != "cancelled":
        change.status = "cancelled"
        change.cancelled_at = _now()
        _audit(
            session,
            restaurant_id,
            "subscription_plan_change_cancelled",
            actor_email,
            {"plan_change_id": str(change.id)},
        )
    return change


def get_add_ons(session: Session, *, restaurant_id: uuid.UUID) -> dict:
    catalog = list(
        session.scalars(
            select(SubscriptionAddOnCatalog)
            .where(SubscriptionAddOnCatalog.is_active.is_(True))
            .order_by(SubscriptionAddOnCatalog.name)
        )
    )
    activations = list(
        session.scalars(
            select(RestaurantSubscriptionAddOn)
            .options(selectinload(RestaurantSubscriptionAddOn.catalog))
            .where(RestaurantSubscriptionAddOn.restaurant_id == restaurant_id)
            .order_by(RestaurantSubscriptionAddOn.created_at.desc())
        )
    )
    return {
        "catalog": [serialize_catalog(row) for row in catalog],
        "activations": [serialize_add_on(row) for row in activations],
    }


def request_add_on(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_email: str,
    catalog_code: str,
    quantity: int,
    note: str | None = None,
    client_request_id: str | None = None,
) -> RestaurantSubscriptionAddOn:
    if quantity <= 0:
        raise SubscriptionValidationError("Add-on quantity must be greater than zero")
    if client_request_id:
        existing = session.scalar(
            select(RestaurantSubscriptionAddOn)
            .options(selectinload(RestaurantSubscriptionAddOn.catalog))
            .where(
                RestaurantSubscriptionAddOn.restaurant_id == restaurant_id,
                RestaurantSubscriptionAddOn.client_request_id == client_request_id,
            )
        )
        if existing is not None:
            return existing
    subscription = _require_subscription(session, restaurant_id, actor_user_id)
    catalog = session.scalar(
        select(SubscriptionAddOnCatalog).where(
            SubscriptionAddOnCatalog.code == catalog_code,
            SubscriptionAddOnCatalog.is_active.is_(True),
        )
    )
    if catalog is None:
        raise SubscriptionNotFoundError("Subscription add-on not found in catalog")
    row = RestaurantSubscriptionAddOn(
        restaurant_id=restaurant_id,
        subscription_id=subscription.id,
        catalog_id=catalog.id,
        quantity=quantity,
        status="requested",
        note=note,
        requested_by_user_id=actor_user_id,
        requested_by_email=actor_email,
        client_request_id=client_request_id,
    )
    session.add(row)
    session.flush()
    row.catalog = catalog
    _audit(
        session,
        restaurant_id,
        "subscription_add_on_requested",
        actor_email,
        {"add_on_id": str(row.id), "catalog_code": catalog.code, "quantity": quantity},
    )
    return row


def _get_add_on(session: Session, restaurant_id: uuid.UUID, add_on_id: uuid.UUID) -> RestaurantSubscriptionAddOn:
    row = session.scalar(
        select(RestaurantSubscriptionAddOn)
        .options(selectinload(RestaurantSubscriptionAddOn.catalog))
        .where(
            RestaurantSubscriptionAddOn.restaurant_id == restaurant_id,
            RestaurantSubscriptionAddOn.id == add_on_id,
        )
    )
    if row is None:
        raise SubscriptionNotFoundError("Subscription add-on request not found")
    return row


def _sync_add_on_overrides(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    subscription: AccountSubscription,
    actor_user_id: uuid.UUID,
    actor_email: str,
    plan_code: str | None = None,
) -> None:
    """Reflect active paid add-ons into A1 entitlement overrides.

    Only overrides created by Slice D are recomputed/removed; grandfathering
    or enterprise overrides from A1/operator flows are never reduced.
    """
    add_ons = _add_on_entitlements(_active_add_ons(session, restaurant_id))
    plan = config_for(plan_code or subscription.plan_code)
    desired = {
        "max_restaurants": (
            None
            if plan.entitlements.max_restaurants is None
            else plan.entitlements.max_restaurants + add_ons.extra_outlets
        ),
    }
    base = {"max_restaurants": plan.entitlements.max_restaurants}
    for feature_key, value in desired.items():
        existing = session.scalar(
            select(SubscriptionEntitlementOverride).where(
                SubscriptionEntitlementOverride.subscription_id == subscription.id,
                SubscriptionEntitlementOverride.feature_key == feature_key,
            )
        )
        if existing is not None and not existing.reason.startswith("slice_d_add_on"):
            continue
        if value is None or value == base[feature_key]:
            if existing is not None:
                session.delete(existing)
                session.add(
                    SubscriptionEvent(
                        subscription_id=subscription.id,
                        event_type="override_removed",
                        actor_user_id=actor_user_id,
                        actor_email=actor_email,
                        previous_state={"feature_key": feature_key, "value": existing.value_json},
                        new_state={"feature_key": feature_key, "value": base[feature_key]},
                        reason="slice_d_add_on_sync",
                    )
                )
            continue
        set_entitlement_override(
            session,
            subscription_id=subscription.id,
            feature_key=feature_key,
            value=value,
            reason="slice_d_add_on_activation",
            created_by_email=actor_email,
            created_by_user_id=actor_user_id,
        )
    session.flush()


def transition_add_on(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    add_on_id: uuid.UUID,
    action: str,
    actor_user_id: uuid.UUID,
    actor_email: str,
    reason: str | None = None,
    ends_at: datetime | None = None,
) -> RestaurantSubscriptionAddOn:
    row = _get_add_on(session, restaurant_id, add_on_id)
    now = _now()
    if action == "activate":
        if row.status not in {"requested", "active"}:
            raise SubscriptionConflictError(f"Add-on in status {row.status} cannot be activated")
        row.status = "active"
        row.activated_at = row.activated_at or now
        row.starts_at = row.starts_at or now
        row.ends_at = ends_at or row.ends_at
        row.activated_by_user_id = actor_user_id
        row.activated_by_email = actor_email
        row.activation_reason = reason
    elif action == "reject":
        if row.status != "requested":
            raise SubscriptionConflictError("Only requested add-ons can be rejected")
        row.status = "rejected"
        row.activation_reason = reason
        row.activated_by_user_id = actor_user_id
        row.activated_by_email = actor_email
    elif action == "cancel":
        if row.status in {"rejected", "cancelled", "expired"}:
            return row
        row.status = "cancelled"
        row.ends_at = now
    else:
        raise SubscriptionValidationError(f"Unsupported add-on action {action!r}")
    session.flush()
    if action in {"activate", "cancel"}:
        subscription = _require_subscription(session, restaurant_id, actor_user_id)
        _sync_add_on_overrides(
            session,
            restaurant_id=restaurant_id,
            subscription=subscription,
            actor_user_id=actor_user_id,
            actor_email=actor_email,
        )
    _audit(
        session,
        restaurant_id,
        f"subscription_add_on_{action}",
        actor_email,
        {"add_on_id": str(row.id), "status": row.status, "reason": reason},
    )
    return row


def list_invoices(session: Session, *, restaurant_id: uuid.UUID) -> list[SubscriptionInvoice]:
    return list(
        session.scalars(
            select(SubscriptionInvoice)
            .where(SubscriptionInvoice.restaurant_id == restaurant_id)
            .order_by(SubscriptionInvoice.created_at.desc())
        )
    )


def get_invoice(session: Session, *, restaurant_id: uuid.UUID, invoice_id: uuid.UUID) -> SubscriptionInvoice:
    row = session.scalar(
        select(SubscriptionInvoice)
        .options(
            selectinload(SubscriptionInvoice.line_items),
            selectinload(SubscriptionInvoice.payments),
        )
        .where(
            SubscriptionInvoice.restaurant_id == restaurant_id,
            SubscriptionInvoice.id == invoice_id,
        )
    )
    if row is None:
        raise SubscriptionNotFoundError("Subscription invoice not found")
    return row


def create_invoice(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_email: str,
    line_items: list[dict],
    currency: str = "INR",
    period_started_at: datetime | None = None,
    period_ends_at: datetime | None = None,
    due_at: datetime | None = None,
    notes: str | None = None,
    issue: bool = False,
    client_request_id: str | None = None,
) -> SubscriptionInvoice:
    if not line_items:
        raise SubscriptionValidationError("Subscription invoice needs at least one line item")
    if client_request_id:
        existing = session.scalar(
            select(SubscriptionInvoice)
            .options(
                selectinload(SubscriptionInvoice.line_items),
                selectinload(SubscriptionInvoice.payments),
            )
            .where(
                SubscriptionInvoice.restaurant_id == restaurant_id,
                SubscriptionInvoice.client_request_id == client_request_id,
            )
        )
        if existing is not None:
            return existing
    subscription = _require_subscription(session, restaurant_id, actor_user_id)
    restaurant = session.get(Restaurant, restaurant_id)
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        # Serialize manual invoice numbering per restaurant, mirroring billing.
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"palate_subscription_invoice:{restaurant_id}"},
        )
    count = session.scalar(
        select(func.count(SubscriptionInvoice.id)).where(
            SubscriptionInvoice.restaurant_id == restaurant_id
        )
    ) or 0
    now = _now()
    invoice = SubscriptionInvoice(
        restaurant_id=restaurant_id,
        subscription_id=subscription.id,
        invoice_number=f"SUB-{now:%Y%m}-{count + 1:04d}",
        status="issued" if issue else "draft",
        currency=(currency or "INR").upper(),
        period_started_at=period_started_at,
        period_ends_at=period_ends_at,
        issued_at=now if issue else None,
        due_at=due_at,
        notes=notes,
        client_request_id=client_request_id,
        created_by_user_id=actor_user_id,
        created_by_email=actor_email,
        snapshot={
            "restaurant_name": restaurant.name if restaurant else None,
            "plan_code": subscription.plan_code,
            "subscription_state": subscription.status,
            "source": "manual_offline",
        },
    )
    subtotal = 0
    tax_total = 0
    for raw in line_items:
        quantity = int(raw.get("quantity") or 1)
        unit = int(raw.get("unit_amount_minor") or 0)
        tax_bps = int(raw.get("tax_bps") or 0)
        if quantity <= 0 or unit < 0 or tax_bps < 0 or tax_bps > 10000:
            raise SubscriptionValidationError("Invalid subscription invoice line item")
        line_subtotal = quantity * unit
        tax = (line_subtotal * tax_bps + 5000) // 10000
        subtotal += line_subtotal
        tax_total += tax
        invoice.line_items.append(
            SubscriptionInvoiceLineItem(
                restaurant_id=restaurant_id,
                description=str(raw.get("description") or "Subscription")[:255],
                quantity=quantity,
                unit_amount_minor=unit,
                tax_bps=tax_bps,
                tax_minor=tax,
                total_minor=line_subtotal + tax,
            )
        )
    invoice.subtotal_minor = subtotal
    invoice.tax_total_minor = tax_total
    invoice.total_minor = subtotal + tax_total
    session.add(invoice)
    session.flush()
    _audit(
        session,
        restaurant_id,
        "subscription_invoice_created",
        actor_email,
        {"invoice_id": str(invoice.id), "invoice_number": invoice.invoice_number, "status": invoice.status},
    )
    return get_invoice(session, restaurant_id=restaurant_id, invoice_id=invoice.id)


def record_invoice_payment(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    invoice_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_email: str,
    method: str,
    amount_minor: int,
    reference_code: str | None = None,
    notes: str | None = None,
    client_request_id: str | None = None,
) -> SubscriptionInvoice:
    invoice = get_invoice(session, restaurant_id=restaurant_id, invoice_id=invoice_id)
    if client_request_id and any(
        payment.client_request_id == client_request_id for payment in invoice.payments
    ):
        return invoice
    # Reuse live billing payment validation. Map invoice issued/overdue to the
    # guest-bill finalized state; draft/paid/void remain blocked there.
    mapped_status = {
        "issued": "finalized",
        "overdue": "finalized",
        "partially_paid": "partially_paid",
        "paid": "paid",
        "void": "void",
        "draft": "draft",
    }[invoice.status]
    try:
        parsed_method = validate_payment_submission(
            bill_status=mapped_status,
            grand_total_minor=invoice.total_minor,
            net_paid_minor=invoice.paid_minor,
            amount_minor=amount_minor,
            method=method,
        )
    except BillingConflictError as exc:
        raise SubscriptionConflictError(str(exc)) from exc
    except BillingValidationError as exc:
        raise SubscriptionValidationError(str(exc)) from exc
    payment = SubscriptionInvoicePayment(
        restaurant_id=restaurant_id,
        invoice_id=invoice.id,
        method=parsed_method.value,
        amount_minor=amount_minor,
        reference_code=reference_code,
        notes=notes,
        client_request_id=client_request_id,
        recorded_by_user_id=actor_user_id,
        recorded_by_email=actor_email,
    )
    session.add(payment)
    invoice.paid_minor += amount_minor
    invoice.status = "paid" if invoice.paid_minor >= invoice.total_minor else "partially_paid"
    invoice.paid_at = _now() if invoice.status == "paid" else None
    session.flush()
    _audit(
        session,
        restaurant_id,
        "subscription_invoice_payment_recorded",
        actor_email,
        {"invoice_id": str(invoice.id), "amount_minor": amount_minor, "method": parsed_method.value},
    )
    return get_invoice(session, restaurant_id=restaurant_id, invoice_id=invoice.id)


def void_invoice(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    invoice_id: uuid.UUID,
    actor_email: str,
    reason: str | None = None,
) -> SubscriptionInvoice:
    invoice = get_invoice(session, restaurant_id=restaurant_id, invoice_id=invoice_id)
    if invoice.status == "paid":
        raise SubscriptionConflictError("Paid subscription invoice cannot be voided")
    if invoice.status != "void":
        invoice.status = "void"
        invoice.voided_at = _now()
        invoice.void_reason = reason
        _audit(
            session,
            restaurant_id,
            "subscription_invoice_voided",
            actor_email,
            {"invoice_id": str(invoice.id), "reason": reason},
        )
    return invoice
