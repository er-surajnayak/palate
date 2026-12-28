"""Table-level performance analytics combining orders, finalized bills, dining duration, and QR visits."""

from __future__ import annotations

from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Bill, Order, QrVisitEvent, RestaurantTable
from backend.app.services.analytics.timezone_utils import DateWindow

_BILLABLE_STATUSES = {"finalized", "partially_paid", "paid", "refunded"}


def get_table_analytics(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    currency: str,
    window: DateWindow,
) -> dict[str, Any]:
    """Compute per-table order volume, revenue, dining duration, turnover, and QR conversion."""
    tables = list(
        session.scalars(
            select(RestaurantTable).where(RestaurantTable.restaurant_id == restaurant_id)
        ).all()
    )
    table_by_id = {t.id: t for t in tables}

    orders = list(
        session.scalars(
            select(Order).where(
                Order.restaurant_id == restaurant_id,
                Order.created_at >= window.start_utc,
                Order.created_at <= window.end_utc,
            )
        ).all()
    )
    bills = list(
        session.scalars(
            select(Bill).where(
                Bill.restaurant_id == restaurant_id,
                Bill.created_at >= window.start_utc,
                Bill.created_at <= window.end_utc,
                Bill.status.in_(_BILLABLE_STATUSES),
            )
        ).all()
    )
    qr_events = list(
        session.scalars(
            select(QrVisitEvent).where(
                QrVisitEvent.restaurant_id == restaurant_id,
                QrVisitEvent.occurred_at >= window.start_utc,
                QrVisitEvent.occurred_at <= window.end_utc,
            )
        ).all()
    )

    bill_by_order = {b.order_id: b for b in bills}

    buckets: dict[str, dict[str, Any]] = {}

    def ensure_bucket(key: str, *, table_id: uuid.UUID | None, name: str, section: str | None = None, is_archived: bool = False) -> dict[str, Any]:
        return buckets.setdefault(
            key,
            {
                "table_id": str(table_id) if table_id else None,
                "table_name": name,
                "section": section,
                "is_archived": is_archived,
                "orders_count": 0,
                "billed_count": 0,
                "order_value_minor": 0,
                "billed_revenue_minor": 0,
                "qr_visits": 0,
                "menu_views": 0,
                "_duration_sum_min": 0,
                "_duration_count": 0,
            },
        )

    for tbl in tables:
        if not tbl.is_archived:
            ensure_bucket(str(tbl.id), table_id=tbl.id, name=tbl.name, section=tbl.section, is_archived=False)

    for o in orders:
        tbl = table_by_id.get(o.table_id) if o.table_id else None
        key = str(tbl.id) if tbl else f"name:{(o.table_key or o.table_number).lower()}"
        label = tbl.name if tbl else o.table_number
        b = ensure_bucket(
            key,
            table_id=tbl.id if tbl else None,
            name=label,
            section=tbl.section if tbl else None,
            is_archived=bool(tbl.is_archived) if tbl else False,
        )
        if o.status not in {"rejected", "cancelled"}:
            b["orders_count"] += 1
            b["order_value_minor"] += int(o.total_minor or 0)
            bill = bill_by_order.get(o.id)
            if bill is not None:
                b["billed_count"] += 1
                b["billed_revenue_minor"] += int(bill.grand_total_minor or 0)
            end_ts = o.closed_at or o.completed_at
            if end_ts and o.created_at and end_ts >= o.created_at:
                mins = int((end_ts - o.created_at).total_seconds() // 60)
                if 0 < mins <= 720:
                    b["_duration_sum_min"] += mins
                    b["_duration_count"] += 1

    for ev in qr_events:
        tbl = table_by_id.get(ev.table_id) if ev.table_id else None
        key = str(tbl.id) if tbl else "general_qr"
        label = tbl.name if tbl else "General Restaurant QR"
        b = ensure_bucket(
            key,
            table_id=tbl.id if tbl else None,
            name=label,
            section=tbl.section if tbl else None,
            is_archived=bool(tbl.is_archived) if tbl else False,
        )
        if ev.event_type == "qr_landing":
            b["qr_visits"] += 1
        elif ev.event_type == "menu_view":
            b["menu_views"] += 1

    out: list[dict[str, Any]] = []
    for raw in buckets.values():
        orders_count = raw["orders_count"]
        billed_count = raw["billed_count"]
        billed_rev = raw["billed_revenue_minor"]
        avg_bill = (billed_rev + billed_count // 2) // billed_count if billed_count else 0
        avg_dur = (
            (raw["_duration_sum_min"] + raw["_duration_count"] // 2) // raw["_duration_count"]
            if raw["_duration_count"]
            else None
        )
        # Turnover per day scaled x100 as integer (e.g. 250 = 2.50 orders/day)
        turnover_x100 = (
            (orders_count * 100 + window.days // 2) // window.days if window.days > 0 else 0
        )
        visit_to_order_bps = (
            min(10_000, (orders_count * 10_000 + raw["qr_visits"] // 2) // raw["qr_visits"])
            if raw["qr_visits"] > 0
            else None
        )
        out.append(
            {
                "table_id": raw["table_id"],
                "table_name": raw["table_name"],
                "section": raw["section"],
                "is_archived": raw["is_archived"],
                "orders_count": orders_count,
                "billed_count": billed_count,
                "order_value_minor": raw["order_value_minor"],
                "billed_revenue_minor": billed_rev,
                "average_bill_minor": avg_bill,
                "avg_dining_duration_minutes": avg_dur,
                "turnover_per_day_x100": turnover_x100,
                "qr_visits": raw["qr_visits"],
                "menu_views": raw["menu_views"],
                "visit_to_order_bps": visit_to_order_bps,
            }
        )

    out.sort(key=lambda x: (-x["billed_revenue_minor"], -x["order_value_minor"], -x["orders_count"], x["table_name"].lower()))
    return {
        "restaurant_id": str(restaurant_id),
        "currency": currency,
        "timezone": window.tz_name,
        "date_from": window.start_date.isoformat(),
        "date_to": window.end_date.isoformat(),
        "window_days": window.days,
        "tables": out,
    }
