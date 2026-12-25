"""Domain service for customer order creation, kitchen status transitions, and role-safe views."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.db.models import (
    AuditLog,
    Menu,
    MenuRevision,
    Order,
    OrderItem,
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


_ACTION_TO_STATUS: dict[str, OrderStatus] = {
    "preparing": OrderStatus.PREPARING,
    "complete": OrderStatus.KITCHEN_COMPLETED,
    "reject": OrderStatus.REJECTED,
}

_ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PLACED: {OrderStatus.PREPARING, OrderStatus.KITCHEN_COMPLETED, OrderStatus.REJECTED},
    OrderStatus.PREPARING: {OrderStatus.KITCHEN_COMPLETED, OrderStatus.REJECTED},
    OrderStatus.KITCHEN_COMPLETED: set(),
    OrderStatus.REJECTED: set(),
}


class OrderNotFoundError(LookupError):
    pass


class OrderValidationError(ValueError):
    pass


class InvalidOrderTransitionError(RuntimeError):
    pass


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

    addon_map = {opt.addon_id: opt.name for grp in item.addon_groups for opt in grp.options}
    addon_labels = [addon_map[aid] for aid in addon_ids if aid in addon_map]

    combo_labels: list[str] = []
    grp_map = {g.group_id: g for g in item.combo_components}
    for gid, opt_ids in combo_selections.items():
        grp = grp_map.get(gid)
        if grp is None:
            continue
        opt_map = {o.option_id: o.name for o in grp.options}
        for oid in opt_ids:
            if oid in opt_map:
                combo_labels.append(opt_map[oid])

    return variant_label, addon_labels, combo_labels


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
) -> tuple[Order, bool]:
    """Validate and persist a customer order against the restaurant's published menu.

    Returns (order, created_new). Duplicate client_request_id returns the existing order idempotently.
    """
    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        raise OrderNotFoundError("Restaurant not found.")

    clean_req_id = client_request_id.strip() if client_request_id and client_request_id.strip() else None
    if clean_req_id:
        existing = session.scalar(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.restaurant_id == restaurant.id, Order.client_request_id == clean_req_id)
        )
        if existing is not None:
            return existing, False

    if not items:
        raise OrderValidationError("Order must contain at least one item.")

    clean_table = table_number.strip()
    if not clean_table:
        raise OrderValidationError("Table number is required to place an order.")

    resolved_table: RestaurantTable | None = None
    if table_code and table_code.strip():
        resolved_table = session.scalar(
            select(RestaurantTable).where(
                RestaurantTable.restaurant_id == restaurant.id,
                RestaurantTable.public_code == table_code.strip(),
                RestaurantTable.is_archived.is_(False),
            )
        )
        if resolved_table is not None:
            clean_table = resolved_table.name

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

    order_items: list[OrderItem] = []
    total_minor = 0
    for idx, entry in enumerate(items):
        if entry.quantity <= 0 or entry.quantity > 50:
            raise OrderValidationError("Item quantity must be between 1 and 50.")

        menu_item = _find_published_item(menu_snapshot, entry.item_id)
        if menu_item is None:
            raise OrderValidationError(f"Menu item '{entry.item_id}' is not available on the published menu.")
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
        # Fallback if item has unknown base/variant price in preview menus
        if unit_minor is None:
            if errs and any(e.startswith("invalid_") or e.startswith("unavailable_") for e in errs):
                raise OrderValidationError(f"Invalid selection for '{menu_item.original_name}': {', '.join(errs)}")
            if menu_item.base_price is not None:
                mult = 1 if currency == "JPY" else 100
                unit_minor = int((Decimal(str(menu_item.base_price)) * mult).to_integral_value())
            else:
                unit_minor = 0

        line_total = unit_minor * entry.quantity
        total_minor += line_total

        variant_label, addon_labels, combo_labels = _resolve_labels(
            menu_item, entry.variant_id, addon_ids, combo_sel
        )
        clean_spec = entry.specifications.strip() if entry.specifications and entry.specifications.strip() else None

        order_items.append(
            OrderItem(
                restaurant_id=restaurant.id,
                item_id=menu_item.item_id,
                item_name=menu_item.original_name,
                quantity=entry.quantity,
                unit_price_minor=unit_minor,
                line_total_minor=line_total,
                variant_label=variant_label,
                addon_labels=addon_labels,
                combo_labels=combo_labels,
                specifications=clean_spec,
                sort_order=idx,
            )
        )

    existing_count = int(
        session.scalar(select(func.count(Order.id)).where(Order.restaurant_id == restaurant.id)) or 0
    )
    order_number = f"ORD-{existing_count + 1:04d}"
    clean_notes = customer_notes.strip() if customer_notes and customer_notes.strip() else None
    now = _utcnow()

    order = Order(
        restaurant_id=restaurant.id,
        menu_id=menu_row.id,
        table_id=resolved_table.id if resolved_table is not None else None,
        table_number=clean_table,
        order_number=order_number,
        status=OrderStatus.PLACED.value,
        currency=currency,
        total_minor=total_minor,
        customer_notes=clean_notes,
        client_request_id=clean_req_id,
        version=1,
        created_at=now,
        updated_at=now,
        items=order_items,
    )
    session.add(order)
    session.flush()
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
    return order, True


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
    """Atomically transition an order's kitchen preparation status with row-level lock."""
    target = _ACTION_TO_STATUS.get(action)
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

    try:
        current = OrderStatus(order.status)
    except ValueError as exc:
        raise InvalidOrderTransitionError(f"Unknown order status '{order.status}'.") from exc

    if target not in _ALLOWED_TRANSITIONS[current]:
        raise InvalidOrderTransitionError(
            f"Cannot transition order {order.order_number} from '{current.value}' to '{target.value}'."
        )

    now = _utcnow()
    order.status = target.value
    order.version = (order.version or 1) + 1
    order.updated_at = now
    if target == OrderStatus.PREPARING:
        order.preparing_at = now
    elif target == OrderStatus.KITCHEN_COMPLETED:
        order.completed_at = now
    elif target == OrderStatus.REJECTED:
        order.rejected_at = now
        clean_reason = rejection_reason.strip() if rejection_reason and rejection_reason.strip() else None
        order.rejection_reason = clean_reason

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            menu_id=order.menu_id,
            action=f"order_{target.value}",
            actor=actor_email,
            details={
                "order_id": str(order.id),
                "order_number": order.order_number,
                "from_status": current.value,
                "to_status": target.value,
                "rejection_reason": order.rejection_reason,
            },
        )
    )
    session.flush()
    return order


def serialize_chef_order(order: Order) -> dict[str, Any]:
    """STRICT kitchen-only projection: zero prices, totals, currency, discounts, taxes, or payment info."""
    return {
        "id": str(order.id),
        "restaurant_id": str(order.restaurant_id),
        "order_number": order.order_number,
        "table_number": order.table_number,
        "status": order.status,
        "customer_notes": order.customer_notes,
        "rejection_reason": order.rejection_reason,
        "version": order.version,
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
        "preparing_at": order.preparing_at.isoformat() if order.preparing_at else None,
        "completed_at": order.completed_at.isoformat() if order.completed_at else None,
        "rejected_at": order.rejected_at.isoformat() if order.rejected_at else None,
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
