"""Domain service for running table orders, per-item kitchen transitions, closure, and role-safe views."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
import hashlib
import hmac
import re
import secrets
from typing import Any
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from backend.app.db.models import (
    AuditLog,
    Menu,
    MenuRevision,
    Order,
    OrderItem,
    OrderSubmission,
    Restaurant,
    RestaurantTable,
)
from backend.app.schemas.menu import AvailabilityStatus, MenuItem, RestaurantMenu
from backend.app.services.intelligence.validator import calculate_selection_unit_minor


class OrderStatus(str, Enum):
    PLACED = "placed"
    PREPARING = "preparing"
    KITCHEN_COMPLETED = "kitchen_completed"
    REJECTED = "rejected"
    CLOSED = "closed"


class OrderItemStatus(str, Enum):
    PENDING = "pending"
    PREPARING = "preparing"
    COMPLETED = "completed"
    REJECTED = "rejected"


_ACTION_TO_ITEM_STATUS: dict[str, OrderItemStatus] = {
    "preparing": OrderItemStatus.PREPARING,
    "complete": OrderItemStatus.COMPLETED,
    "reject": OrderItemStatus.REJECTED,
}

_ALLOWED_ITEM_TRANSITIONS: dict[OrderItemStatus, set[OrderItemStatus]] = {
    OrderItemStatus.PENDING: {
        OrderItemStatus.PREPARING,
        OrderItemStatus.COMPLETED,
        OrderItemStatus.REJECTED,
    },
    OrderItemStatus.PREPARING: {
        OrderItemStatus.COMPLETED,
        OrderItemStatus.REJECTED,
    },
    OrderItemStatus.COMPLETED: set(),
    OrderItemStatus.REJECTED: set(),
}


class OrderNotFoundError(LookupError):
    pass


class OrderValidationError(ValueError):
    pass


class InvalidOrderTransitionError(RuntimeError):
    pass


class OrderAuthError(PermissionError):
    """Missing, invalid, expired, or invalidated customer order session token (401)."""


class OrderForbiddenError(PermissionError):
    """Valid customer order session token mismatched to another order or table (403)."""


ORDER_SESSION_TTL = timedelta(hours=12)


@dataclass(frozen=True)
class OrderItemInput:
    item_id: str
    quantity: int
    variant_id: str | None = None
    addon_ids: list[str] | None = None
    combo_selections: dict[str, list[str]] | None = None
    specifications: str | None = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_table_key(table_number: str) -> str:
    """Canonical lowercase key so 'Table  5', 'table 5', and 'Table 5' share one active order."""
    return re.sub(r"\s+", " ", table_number.strip()).lower()


def _advisory_lock_key(namespace: str, key: str) -> int:
    digest = hashlib.blake2b(f"{namespace}:{key}".encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


def _acquire_restaurant_order_lock(session: Session, restaurant_id: uuid.UUID) -> None:
    """Serialize order mutations per restaurant within the current PostgreSQL transaction."""
    lock_id = _advisory_lock_key("palate_orders", str(restaurant_id))
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_id})


def _mint_order_session_token() -> tuple[str, str]:
    """Generate a cryptographically secure session token and its SHA-256 digest."""
    raw = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return raw, digest


def _hash_order_session_token(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def _validate_order_session(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    session_token: str | None,
    expected_order_id: uuid.UUID | None = None,
    expected_table_key: str | None = None,
    allow_closed: bool = False,
) -> Order:
    """Validate a table-scoped customer order session token without exposing secrets.

    When allow_closed is False (active-order lookups and mutations), closed orders are
    rejected with OrderAuthError (401). Read-only receipt/stream routes pass
    allow_closed=True so guests can still view their finalized receipt until TTL expiry.
    """
    if not session_token or not session_token.strip():
        raise OrderAuthError("Order session token is required.")

    digest = _hash_order_session_token(session_token)
    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(
            Order.restaurant_id == restaurant_id,
            Order.customer_session_token_hash == digest,
        )
    )
    if (
        order is None
        or order.status == OrderStatus.REJECTED.value
        or (
            not allow_closed
            and (order.closed_at is not None or order.status == OrderStatus.CLOSED.value)
        )
        or not hmac.compare_digest(order.customer_session_token_hash or "", digest)
    ):
        raise OrderAuthError("Invalid or expired order session.")

    now = _utcnow()
    exp = order.customer_session_expires_at
    if exp is not None and exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp is None or exp <= now:
        raise OrderAuthError("Order session has expired.")

    if expected_order_id is not None and order.id != expected_order_id:
        raise OrderForbiddenError("Order session does not match this order.")

    if expected_table_key is not None and order.table_key != expected_table_key:
        raise OrderForbiddenError("Order session does not match this table.")

    return order


def validate_order_session(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    session_token: str | None,
    expected_table_key: str | None = None,
) -> Order:
    """Public wrapper so other guest routes (e.g. guest voice transcription)
    reuse the exact order-session auth contract instead of reimplementing it.
    Raises OrderAuthError (401) / OrderForbiddenError (403)."""
    return _validate_order_session(
        session,
        restaurant_id=restaurant_id,
        session_token=session_token,
        expected_table_key=expected_table_key,
    )


def _resolve_table(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    table_number: str | None,
    table_code: str | None,
) -> tuple[RestaurantTable | None, str, str]:
    clean_table = table_number.strip() if table_number and table_number.strip() else ""
    resolved_table: RestaurantTable | None = None
    if table_code is not None and table_code.strip():
        resolved_table = session.scalar(
            select(RestaurantTable).where(
                RestaurantTable.restaurant_id == restaurant_id,
                RestaurantTable.public_code == table_code.strip(),
                RestaurantTable.is_archived.is_(False),
                RestaurantTable.status == "active",
            )
        )
        if resolved_table is None:
            raise OrderValidationError("Invalid or inactive table code.")
        clean_table = resolved_table.name
    if not clean_table:
        raise OrderValidationError("Table number is required.")
    return resolved_table, clean_table, normalize_table_key(clean_table)


def _derive_order_status(items: list[OrderItem]) -> OrderStatus:
    """Derive aggregate order kitchen status from independent OrderItem statuses."""
    if not items:
        return OrderStatus.PLACED
    live_items = [it for it in items if it.status != OrderItemStatus.REJECTED.value]
    if not live_items:
        return OrderStatus.REJECTED
    if all(it.status == OrderItemStatus.COMPLETED.value for it in live_items):
        return OrderStatus.KITCHEN_COMPLETED
    if any(it.status == OrderItemStatus.PREPARING.value for it in live_items):
        return OrderStatus.PREPARING
    return OrderStatus.PLACED


def _recompute_order_total(items: list[OrderItem]) -> int:
    return sum(
        int(it.line_total_minor)
        for it in items
        if it.status != OrderItemStatus.REJECTED.value
    )


def _find_published_item(menu: RestaurantMenu, item_id: str) -> MenuItem | None:
    for cat in menu.categories:
        for item in cat.items:
            if item.item_id == item_id and not item.is_archived:
                return item
        for sub in cat.subcategories:
            for item in sub.items:
                if item.item_id == item_id and not item.is_archived:
                    return item
    return None


def _resolve_labels(
    item: MenuItem,
    variant_id: str | None,
    addon_ids: list[str],
    combo_selections: dict[str, list[str]],
) -> tuple[str | None, list[str], list[str]]:
    variant_label: str | None = None
    if variant_id:
        match = next((v for v in item.price_variants if v.variant_id == variant_id), None)
        if match is not None:
            variant_label = match.label

    addon_map = {opt.addon_id: opt.original_name for grp in item.addon_groups for opt in grp.options}
    addon_labels = [addon_map[aid] for aid in addon_ids if aid in addon_map]

    combo_labels: list[str] = []
    grp_map = {g.group_id: g for g in item.combo_components}
    for gid, opt_ids in combo_selections.items():
        grp = grp_map.get(gid)
        if grp is None:
            continue
        opt_map = {o.option_id: o.original_name for o in grp.options}
        for oid in opt_ids:
            if oid in opt_map:
                combo_labels.append(opt_map[oid])

    return variant_label, addon_labels, combo_labels


_STRUCTURAL_ERR_PREFIXES = (
    "missing_required_variant",
    "invalid_",
    "unavailable_",
    "duplicate_",
    "addon_below_min",
    "addon_above_max",
    "combo_below_min",
    "combo_above_max",
)


def _build_order_items(
    *,
    restaurant_id: uuid.UUID,
    menu_snapshot: RestaurantMenu,
    currency: str,
    inputs: list[OrderItemInput],
    start_sort_order: int,
    now: datetime,
) -> list[OrderItem]:
    order_items: list[OrderItem] = []
    for offset, entry in enumerate(inputs):
        if entry.quantity <= 0 or entry.quantity > 50:
            raise OrderValidationError("Item quantity must be between 1 and 50.")

        menu_item = _find_published_item(menu_snapshot, entry.item_id)
        if menu_item is None:
            raise OrderValidationError(
                f"Menu item '{entry.item_id}' is not available on the published menu."
            )
        if menu_item.availability == AvailabilityStatus.UNAVAILABLE:
            raise OrderValidationError(f"'{menu_item.original_name}' is currently unavailable.")

        addon_ids = list(entry.addon_ids or [])
        combo_sel = {k: list(v) for k, v in (entry.combo_selections or {}).items()}
        unit_minor, errs = calculate_selection_unit_minor(
            menu_item,
            currency=currency,
            variant_id=entry.variant_id,
            addon_ids=addon_ids,
            combo_selections=combo_sel,
        )
        structural_errs = [
            e for e in errs if any(e.startswith(prefix) for prefix in _STRUCTURAL_ERR_PREFIXES)
        ]
        if structural_errs:
            raise OrderValidationError(
                f"Invalid selection for '{menu_item.original_name}': {', '.join(structural_errs)}"
            )
        if unit_minor is None:
            mult = 1 if currency == "JPY" else 100
            matched_variant = (
                next((v for v in menu_item.price_variants if v.variant_id == entry.variant_id), None)
                if entry.variant_id
                else None
            )
            if matched_variant is not None and matched_variant.price is not None:
                unit_minor = int((Decimal(str(matched_variant.price)) * mult).to_integral_value())
            elif menu_item.base_price is not None:
                unit_minor = int((Decimal(str(menu_item.base_price)) * mult).to_integral_value())
            else:
                unit_minor = 0

        line_total = unit_minor * entry.quantity
        variant_label, addon_labels, combo_labels = _resolve_labels(
            menu_item, entry.variant_id, addon_ids, combo_sel
        )
        clean_spec = (
            entry.specifications.strip()
            if entry.specifications and entry.specifications.strip()
            else None
        )

        order_items.append(
            OrderItem(
                restaurant_id=restaurant_id,
                item_id=menu_item.item_id,
                item_name=menu_item.original_name,
                quantity=entry.quantity,
                unit_price_minor=unit_minor,
                line_total_minor=line_total,
                variant_label=variant_label,
                addon_labels=addon_labels,
                combo_labels=combo_labels,
                specifications=clean_spec,
                sort_order=start_sort_order + offset,
                status=OrderItemStatus.PENDING.value,
                created_at=now,
                updated_at=now,
            )
        )
    return order_items


def _find_submission_order(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    client_request_id: str,
) -> Order | None:
    sub = session.scalar(
        select(OrderSubmission).where(
            OrderSubmission.restaurant_id == restaurant_id,
            OrderSubmission.client_request_id == client_request_id,
        )
    )
    if sub is not None:
        return session.scalar(
            select(Order).options(selectinload(Order.items)).where(Order.id == sub.order_id)
        )
    return session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(
            Order.restaurant_id == restaurant_id,
            Order.client_request_id == client_request_id,
        )
    )


def create_public_order(
    session: Session,
    *,
    slug: str,
    table_number: str,
    items: list[OrderItemInput],
    menu_id: uuid.UUID | None = None,
    table_code: str | None = None,
    customer_notes: str | None = None,
    client_request_id: str | None = None,
    session_token: str | None = None,
) -> tuple[Order, str | None, str | None]:
    """Create a running table order or append new OrderItems to the table's active order.

    Returns (order, event_type, issued_session_token) where:
      - event_type is 'order_created', 'order_updated', or None (idempotent replay)
      - issued_session_token is only returned once when a new running order is created
    """
    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        raise OrderNotFoundError("Restaurant not found.")

    if not items:
        raise OrderValidationError("Order must contain at least one item.")

    resolved_table, clean_table, table_key = _resolve_table(
        session,
        restaurant_id=restaurant.id,
        table_number=table_number,
        table_code=table_code,
    )

    clean_req_id = (
        client_request_id.strip() if client_request_id and client_request_id.strip() else None
    )

    # Serialize per restaurant so concurrent checkouts on the same table can never race
    _acquire_restaurant_order_lock(session, restaurant.id)

    if clean_req_id:
        existing = _find_submission_order(
            session, restaurant_id=restaurant.id, client_request_id=clean_req_id
        )
        if existing is not None:
            return existing, None, None

    # Resolve target published menu
    menu_stmt = select(Menu).where(
        Menu.restaurant_id == restaurant.id,
        Menu.status == "active",
        Menu.current_published_revision_id.is_not(None),
    )
    if menu_id is not None:
        menu_stmt = menu_stmt.where(Menu.id == menu_id)
    menu_row = session.scalars(menu_stmt.order_by(Menu.created_at.asc())).first()
    if menu_row is None or menu_row.current_published_revision_id is None:
        raise OrderNotFoundError("No published menu is available for ordering.")

    pub_rev = session.get(MenuRevision, menu_row.current_published_revision_id)
    if pub_rev is None:
        raise OrderNotFoundError("Published menu snapshot not found.")

    menu_snapshot = RestaurantMenu.model_validate(pub_rev.snapshot)
    currency = menu_snapshot.currency or restaurant.currency or "INR"
    clean_notes = customer_notes.strip() if customer_notes and customer_notes.strip() else None
    now = _utcnow()

    # Check for an existing active (unclosed, non-rejected) running order for this table
    active_order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(
            Order.restaurant_id == restaurant.id,
            Order.table_key == table_key,
            Order.closed_at.is_(None),
            Order.status != OrderStatus.REJECTED.value,
        )
        .with_for_update()
    )

    if active_order is not None:
        if session_token is not None and session_token.strip():
            _validate_order_session(
                session,
                restaurant_id=restaurant.id,
                session_token=session_token,
                expected_order_id=active_order.id,
                expected_table_key=table_key,
            )

        next_sort = max((it.sort_order for it in active_order.items), default=-1) + 1
        new_items = _build_order_items(
            restaurant_id=restaurant.id,
            menu_snapshot=menu_snapshot,
            currency=active_order.currency or currency,
            inputs=items,
            start_sort_order=next_sort,
            now=now,
        )
        # Append only — NEVER touch existing items' statuses or created_at timestamps
        for new_item in new_items:
            active_order.items.append(new_item)

        if clean_notes:
            if not active_order.customer_notes:
                active_order.customer_notes = clean_notes
            elif clean_notes not in active_order.customer_notes:
                active_order.customer_notes = f"{active_order.customer_notes}\n{clean_notes}"

        if resolved_table is not None and active_order.table_id is None:
            active_order.table_id = resolved_table.id

        derived = _derive_order_status(active_order.items)
        active_order.status = derived.value
        if derived != OrderStatus.KITCHEN_COMPLETED:
            active_order.completed_at = None
        active_order.total_minor = _recompute_order_total(active_order.items)
        if active_order.customer_session_token_hash:
            active_order.customer_session_expires_at = now + ORDER_SESSION_TTL
        active_order.version = (active_order.version or 1) + 1
        active_order.updated_at = now
        session.flush()

        if clean_req_id:
            session.add(
                OrderSubmission(
                    restaurant_id=restaurant.id,
                    order_id=active_order.id,
                    client_request_id=clean_req_id,
                    created_at=now,
                )
            )
        session.add(
            AuditLog(
                restaurant_id=restaurant.id,
                menu_id=active_order.menu_id or menu_row.id,
                action="order_items_appended",
                actor="customer",
                details={
                    "order_id": str(active_order.id),
                    "order_number": active_order.order_number,
                    "table_number": active_order.table_number,
                    "item_count": len(new_items),
                },
            )
        )
        session.flush()
        return active_order, "order_updated", None

    # No active order for this table — generate a brand new ORD-XXXX and table-scoped session token
    order_items = _build_order_items(
        restaurant_id=restaurant.id,
        menu_snapshot=menu_snapshot,
        currency=currency,
        inputs=items,
        start_sort_order=0,
        now=now,
    )
    existing_count = int(
        session.scalar(select(func.count(Order.id)).where(Order.restaurant_id == restaurant.id)) or 0
    )
    order_number = f"ORD-{existing_count + 1:04d}"
    raw_session_token, session_token_hash = _mint_order_session_token()

    order = Order(
        restaurant_id=restaurant.id,
        menu_id=menu_row.id,
        table_id=resolved_table.id if resolved_table is not None else None,
        table_number=clean_table,
        table_key=table_key,
        order_number=order_number,
        status=OrderStatus.PLACED.value,
        currency=currency,
        total_minor=_recompute_order_total(order_items),
        customer_notes=clean_notes,
        client_request_id=clean_req_id,
        customer_session_token_hash=session_token_hash,
        customer_session_expires_at=now + ORDER_SESSION_TTL,
        version=1,
        created_at=now,
        updated_at=now,
        items=order_items,
    )
    session.add(order)
    session.flush()

    if clean_req_id:
        session.add(
            OrderSubmission(
                restaurant_id=restaurant.id,
                order_id=order.id,
                client_request_id=clean_req_id,
                created_at=now,
            )
        )
    session.add(
        AuditLog(
            restaurant_id=restaurant.id,
            menu_id=menu_row.id,
            action="order_placed",
            actor="customer",
            details={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "table_number": order.table_number,
                "item_count": len(order_items),
            },
        )
    )
    session.flush()
    return order, "order_created", raw_session_token


def get_active_table_order(
    session: Session,
    *,
    slug: str,
    session_token: str | None,
    table_number: str | None = None,
    table_code: str | None = None,
) -> Order | None:
    """Return the active running order authorized by the caller's table-scoped session token."""
    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        raise OrderNotFoundError("Restaurant not found.")

    expected_table_key: str | None = None
    if (table_code is not None and table_code.strip()) or (
        table_number is not None and table_number.strip()
    ):
        _, _, expected_table_key = _resolve_table(
            session,
            restaurant_id=restaurant.id,
            table_number=table_number,
            table_code=table_code,
        )

    return _validate_order_session(
        session,
        restaurant_id=restaurant.id,
        session_token=session_token,
        expected_table_key=expected_table_key,
    )


def list_restaurant_orders(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    status_filter: str | None = None,
    limit: int = 100,
) -> list[Order]:
    stmt = (
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.restaurant_id == restaurant_id)
    )
    if status_filter:
        stmt = stmt.where(Order.status == status_filter)
    stmt = stmt.order_by(Order.created_at.desc()).limit(max(1, min(limit, 200)))
    return list(session.scalars(stmt).all())


def transition_kitchen_order(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    action: str,
    actor_email: str,
    rejection_reason: str | None = None,
) -> Order:
    """Atomically transition eligible items in a running order while preserving other items' history."""
    target = _ACTION_TO_ITEM_STATUS.get(action)
    if target is None:
        raise OrderValidationError(f"Unsupported kitchen action '{action}'.")

    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id, Order.restaurant_id == restaurant_id)
        .with_for_update()
    )
    if order is None:
        raise OrderNotFoundError("Order not found.")

    if order.closed_at is not None or order.status in {
        OrderStatus.CLOSED.value,
        OrderStatus.REJECTED.value,
    }:
        raise InvalidOrderTransitionError(
            f"Cannot transition closed or rejected order {order.order_number}."
        )

    previous_status = order.status
    now = _utcnow()
    clean_reason = (
        rejection_reason.strip() if rejection_reason and rejection_reason.strip() else None
    )

    if target == OrderItemStatus.PREPARING:
        eligible = [it for it in order.items if it.status == OrderItemStatus.PENDING.value]
        if not eligible:
            raise InvalidOrderTransitionError(
                f"Order {order.order_number} has no pending items to mark preparing."
            )
        for it in eligible:
            it.status = OrderItemStatus.PREPARING.value
            it.preparing_at = now
            it.updated_at = now
        if order.preparing_at is None:
            order.preparing_at = now
    elif target == OrderItemStatus.COMPLETED:
        eligible = [
            it
            for it in order.items
            if it.status in {OrderItemStatus.PENDING.value, OrderItemStatus.PREPARING.value}
        ]
        if not eligible:
            raise InvalidOrderTransitionError(
                f"Cannot transition order {order.order_number} from '{previous_status}' to 'kitchen_completed'."
            )
        for it in eligible:
            it.status = OrderItemStatus.COMPLETED.value
            it.completed_at = now
            it.updated_at = now
        order.completed_at = now
    elif target == OrderItemStatus.REJECTED:
        eligible = [
            it
            for it in order.items
            if it.status in {OrderItemStatus.PENDING.value, OrderItemStatus.PREPARING.value}
        ]
        if not eligible:
            raise InvalidOrderTransitionError(
                f"Cannot transition order {order.order_number} from '{previous_status}' to 'rejected'."
            )
        for it in eligible:
            it.status = OrderItemStatus.REJECTED.value
            it.rejected_at = now
            it.rejection_reason = clean_reason
            it.updated_at = now

    derived = _derive_order_status(order.items)
    order.status = derived.value
    order.total_minor = _recompute_order_total(order.items)
    if derived == OrderStatus.REJECTED:
        order.rejected_at = now
        order.rejection_reason = clean_reason
        order.closed_at = now
        order.closed_by = actor_email
        order.customer_session_token_hash = None
        order.customer_session_expires_at = None
    elif derived == OrderStatus.KITCHEN_COMPLETED:
        order.completed_at = order.completed_at or now

    order.version = (order.version or 1) + 1
    order.updated_at = now

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            menu_id=order.menu_id,
            action=f"order_{order.status}",
            actor=actor_email,
            details={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "from_status": previous_status,
                "to_status": order.status,
                "affected_item_count": len(eligible),
                "rejection_reason": clean_reason,
            },
        )
    )
    session.flush()
    return order


def transition_kitchen_order_item(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    order_item_id: uuid.UUID,
    action: str,
    actor_email: str,
    rejection_reason: str | None = None,
) -> Order:
    """Atomically transition a single OrderItem without mutating sibling items or created_at."""
    target = _ACTION_TO_ITEM_STATUS.get(action)
    if target is None:
        raise OrderValidationError(f"Unsupported kitchen item action '{action}'.")

    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id, Order.restaurant_id == restaurant_id)
        .with_for_update()
    )
    if order is None:
        raise OrderNotFoundError("Order not found.")

    if order.closed_at is not None or order.status == OrderStatus.CLOSED.value:
        raise InvalidOrderTransitionError(f"Order {order.order_number} is already closed.")

    target_item = next((it for it in order.items if it.id == order_item_id), None)
    if target_item is None:
        raise OrderNotFoundError("Order item not found.")

    try:
        current_item_status = OrderItemStatus(target_item.status)
    except ValueError as exc:
        raise InvalidOrderTransitionError(
            f"Unknown item status '{target_item.status}'."
        ) from exc

    if target not in _ALLOWED_ITEM_TRANSITIONS[current_item_status]:
        raise InvalidOrderTransitionError(
            f"Cannot transition item '{target_item.item_name}' from '{current_item_status.value}' to '{target.value}'."
        )

    now = _utcnow()
    clean_reason = (
        rejection_reason.strip() if rejection_reason and rejection_reason.strip() else None
    )

    target_item.status = target.value
    target_item.updated_at = now
    if target == OrderItemStatus.PREPARING:
        target_item.preparing_at = now
        if order.preparing_at is None:
            order.preparing_at = now
    elif target == OrderItemStatus.COMPLETED:
        target_item.completed_at = now
    elif target == OrderItemStatus.REJECTED:
        target_item.rejected_at = now
        target_item.rejection_reason = clean_reason

    derived = _derive_order_status(order.items)
    order.status = derived.value
    order.total_minor = _recompute_order_total(order.items)
    if derived == OrderStatus.KITCHEN_COMPLETED:
        order.completed_at = now
    else:
        order.completed_at = None

    if derived == OrderStatus.REJECTED:
        order.rejected_at = now
        order.rejection_reason = clean_reason or target_item.rejection_reason
        order.closed_at = now
        order.closed_by = actor_email
        order.customer_session_token_hash = None
        order.customer_session_expires_at = None

    order.version = (order.version or 1) + 1
    order.updated_at = now

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            menu_id=order.menu_id,
            action=f"order_item_{target.value}",
            actor=actor_email,
            details={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "order_item_id": str(target_item.id),
                "item_name": target_item.item_name,
                "from_status": current_item_status.value,
                "to_status": target.value,
                "rejection_reason": target_item.rejection_reason,
            },
        )
    )
    session.flush()
    return order


def close_order(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    order_id: uuid.UUID,
    actor: str,
    expected_table_key: str | None = None,
    session_token: str | None = None,
    require_session_token: bool = False,
) -> tuple[Order, bool]:
    """Shared closure lifecycle used by both Customer and Restaurant Dashboard endpoints.

    Preserves all OrderItem statuses and timestamps untouched and releases the table so a
    subsequent customer submission generates a new ORD-XXXX and a new session token.
    For normally closed orders, the customer session token hash and expiry remain intact
    for read-only receipt access (while active-order/close routes reject closed orders with
    401 via allow_closed=False). Rejected orders always wipe session credentials.
    Returns (order, did_close).
    """
    _acquire_restaurant_order_lock(session, restaurant_id)

    if require_session_token:
        _validate_order_session(
            session,
            restaurant_id=restaurant_id,
            session_token=session_token,
            expected_order_id=order_id,
            expected_table_key=expected_table_key,
        )

    order = session.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id, Order.restaurant_id == restaurant_id)
        .with_for_update()
    )
    if order is None:
        raise OrderNotFoundError("Order not found.")

    if expected_table_key is not None and order.table_key != expected_table_key:
        raise OrderValidationError("Order does not belong to the specified table.")

    now = _utcnow()
    if order.status == OrderStatus.REJECTED.value:
        order.closed_at = order.rejected_at or now
        order.closed_by = order.closed_by or actor
        order.customer_session_token_hash = None
        order.customer_session_expires_at = None
        session.flush()
        return order, False

    if order.closed_at is not None or order.status == OrderStatus.CLOSED.value:
        return order, False

    previous_status = order.status
    order.status = OrderStatus.CLOSED.value
    order.closed_at = now
    order.closed_by = actor
    order.version = (order.version or 1) + 1
    order.updated_at = now

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            menu_id=order.menu_id,
            action="order_closed",
            actor=actor,
            details={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "table_number": order.table_number,
                "from_status": previous_status,
                "closed_by": actor,
            },
        )
    )
    session.flush()
    return order, True


def serialize_chef_order(order: Order) -> dict[str, Any]:
    """STRICT kitchen-only projection: zero prices, totals, currency, discounts, taxes, or payment info."""
    return {
        "id": str(order.id),
        "restaurant_id": str(order.restaurant_id),
        "order_number": order.order_number,
        "table_number": order.table_number,
        "status": order.status,
        "is_active": order.closed_at is None and order.status != OrderStatus.REJECTED.value,
        "customer_notes": order.customer_notes,
        "rejection_reason": order.rejection_reason,
        "version": order.version,
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
        "preparing_at": order.preparing_at.isoformat() if order.preparing_at else None,
        "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        "rejected_at": order.rejected_at.isoformat() if order.rejected_at else None,
        "closed_at": order.closed_at.isoformat() if order.closed_at else None,
        "closed_by": order.closed_by,
        "items": [
            {
                "id": str(it.id),
                "item_id": it.item_id,
                "item_name": it.item_name,
                "quantity": it.quantity,
                "variant_label": it.variant_label,
                "addon_labels": list(it.addon_labels or []),
                "combo_labels": list(it.combo_labels or []),
                "specifications": it.specifications,
                "status": it.status,
                "created_at": it.created_at.isoformat(),
                "updated_at": it.updated_at.isoformat(),
                "preparing_at": it.preparing_at.isoformat() if it.preparing_at else None,
                "completed_at": it.completed_at.isoformat() if it.completed_at else None,
                "rejected_at": it.rejected_at.isoformat() if it.rejected_at else None,
                "rejection_reason": it.rejection_reason,
            }
            for it in order.items
        ],
    }


def serialize_owner_order(order: Order) -> dict[str, Any]:
    """Full owner/staff projection including financial totals and kitchen preparation status."""
    data = serialize_chef_order(order)
    data["currency"] = order.currency
    data["total_minor"] = order.total_minor
    data["items"] = [
        {
            **chef_it,
            "unit_price_minor": raw_it.unit_price_minor,
            "line_total_minor": raw_it.line_total_minor,
        }
        for chef_it, raw_it in zip(data["items"], order.items)
    ]
    return data
