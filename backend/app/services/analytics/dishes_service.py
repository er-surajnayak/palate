"""Dish and category sales analytics excluding rejected items from actual revenue."""

from __future__ import annotations

from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Menu, MenuItemIndex, Order, OrderItem
from backend.app.services.analytics.timezone_utils import DateWindow


def _load_item_categories(session: Session, restaurant_id: uuid.UUID) -> dict[str, str]:
    menu = session.scalar(
        select(Menu)
        .where(Menu.restaurant_id == restaurant_id, Menu.status == "active")
        .order_by(Menu.created_at.asc())
        .limit(1)
    )
    if menu is None:
        return {}
    rev_id = menu.current_published_revision_id or menu.current_draft_revision_id
    if rev_id is None:
        return {}
    rows = session.execute(
        select(MenuItemIndex.persistent_item_id, MenuItemIndex.category_name).where(
            MenuItemIndex.restaurant_id == restaurant_id,
            MenuItemIndex.revision_id == rev_id,
        )
    ).all()
    return {item_id: (cat or "Uncategorized") for item_id, cat in rows}


def get_dish_analytics(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    currency: str,
    window: DateWindow,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Aggregate dish performance, category mix, rejected counts, and prior-window trends."""
    category_map = _load_item_categories(session, restaurant_id)

    current_rows = session.execute(
        select(
            OrderItem.item_id,
            OrderItem.item_name,
            OrderItem.quantity,
            OrderItem.line_total_minor,
            OrderItem.status,
            Order.status,
        )
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            OrderItem.restaurant_id == restaurant_id,
            Order.restaurant_id == restaurant_id,
            Order.created_at >= window.start_utc,
            Order.created_at <= window.end_utc,
        )
    ).all()

    prev_rows = session.execute(
        select(OrderItem.item_id, OrderItem.quantity, OrderItem.line_total_minor)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            OrderItem.restaurant_id == restaurant_id,
            Order.restaurant_id == restaurant_id,
            Order.created_at >= window.prev_start_utc,
            Order.created_at <= window.prev_end_utc,
            Order.status.notin_(["rejected", "cancelled"]),
            OrderItem.status != "rejected",
        )
    ).all()

    prev_rev_by_item: dict[str, int] = {}
    for item_id, _qty, line_total in prev_rows:
        prev_rev_by_item[item_id] = prev_rev_by_item.get(item_id, 0) + int(line_total or 0)

    buckets: dict[str, dict[str, Any]] = {}
    total_revenue_minor = 0
    total_quantity_sold = 0
    total_rejected_qty = 0

    for item_id, item_name, qty, line_total, item_status, order_status in current_rows:
        b = buckets.setdefault(
            item_id,
            {
                "item_id": item_id,
                "item_name": item_name,
                "category": category_map.get(item_id, "Uncategorized"),
                "quantity_sold": 0,
                "rejected_quantity": 0,
                "revenue_minor": 0,
            },
        )
        q = int(qty or 0)
        if item_status == "rejected" or order_status in {"rejected", "cancelled"}:
            b["rejected_quantity"] += q
            total_rejected_qty += q
        else:
            rev = int(line_total or 0)
            b["quantity_sold"] += q
            b["revenue_minor"] += rev
            total_quantity_sold += q
            total_revenue_minor += rev

    all_items: list[dict[str, Any]] = []
    categories: dict[str, dict[str, Any]] = {}

    for item_id, b in buckets.items():
        rev = b["revenue_minor"]
        prev_rev = prev_rev_by_item.get(item_id, 0)
        share_bps = (
            (rev * 10_000 + total_revenue_minor // 2) // total_revenue_minor
            if total_revenue_minor > 0
            else 0
        )
        trend_delta_bps = (
            ((rev - prev_rev) * 10_000 + prev_rev // 2) // prev_rev
            if prev_rev > 0
            else None
        )
        entry = {
            **b,
            "revenue_share_bps": share_bps,
            "previous_revenue_minor": prev_rev,
            "trend_delta_bps": trend_delta_bps,
        }
        all_items.append(entry)
        cat = categories.setdefault(
            b["category"],
            {"category": b["category"], "quantity_sold": 0, "revenue_minor": 0, "item_count": 0},
        )
        cat["quantity_sold"] += b["quantity_sold"]
        cat["revenue_minor"] += rev
        cat["item_count"] += 1

    all_items.sort(key=lambda x: (-x["revenue_minor"], -x["quantity_sold"], x["item_name"].lower()))
    sold_items = [it for it in all_items if it["quantity_sold"] > 0]
    best_selling = sold_items[:10]
    least_selling = sorted(sold_items, key=lambda x: (x["quantity_sold"], x["revenue_minor"]))[:10]
    category_list = sorted(
        [
            {
                **c,
                "revenue_share_bps": (
                    (c["revenue_minor"] * 10_000 + total_revenue_minor // 2) // total_revenue_minor
                    if total_revenue_minor > 0
                    else 0
                ),
            }
            for c in categories.values()
        ],
        key=lambda x: -x["revenue_minor"],
    )

    page = all_items[offset : offset + max(1, min(limit, 200))]
    return {
        "restaurant_id": str(restaurant_id),
        "currency": currency,
        "timezone": window.tz_name,
        "date_from": window.start_date.isoformat(),
        "date_to": window.end_date.isoformat(),
        "total_quantity_sold": total_quantity_sold,
        "total_rejected_quantity": total_rejected_qty,
        "total_revenue_minor": total_revenue_minor,
        "total_items": len(all_items),
        "offset": offset,
        "limit": limit,
        "best_selling": best_selling,
        "least_selling": least_selling,
        "category_performance": category_list,
        "items": page,
    }
