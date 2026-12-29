"""Multi-restaurant portfolio analytics strictly scoped to authorized OWNER/MANAGER memberships."""

from __future__ import annotations

from datetime import timedelta, timezone
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.db.models import Bill, Order, QrVisitEvent, Restaurant, RestaurantMembership
from backend.app.services.analytics.timezone_utils import resolve_date_window

_BILLABLE_STATUSES = {"finalized", "partially_paid", "paid", "refunded"}


def get_portfolio_analytics(
    session: Session,
    *,
    user_id: uuid.UUID,
    days: int = 30,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """Batch-aggregate KPIs across all restaurants where the user is OWNER or MANAGER."""
    rows = session.execute(
        select(Restaurant, RestaurantMembership.role)
        .join(RestaurantMembership, RestaurantMembership.restaurant_id == Restaurant.id)
        .where(
            RestaurantMembership.user_id == user_id,
            RestaurantMembership.role.in_(["owner", "manager"]),
            Restaurant.status == "active",
        )
        .order_by(Restaurant.created_at.asc())
    ).all()

    window = resolve_date_window("UTC", days=days, date_from=date_from, date_to=date_to)

    if not rows:
        return {
            "window_days": window.days,
            "date_from": window.start_date.isoformat(),
            "date_to": window.end_date.isoformat(),
            "restaurant_count": 0,
            "total_orders": 0,
            "total_billed_revenue_minor": 0,
            "total_order_value_minor": 0,
            "total_qr_visits": 0,
            "restaurants": [],
            "daily_series": [],
        }

    rest_ids = [r.id for r, _ in rows]

    order_rows = session.execute(
        select(
            Order.restaurant_id,
            Order.status,
            Order.total_minor,
            Order.created_at,
        ).where(
            Order.restaurant_id.in_(rest_ids),
            Order.created_at >= window.start_utc,
            Order.created_at <= window.end_utc,
        )
    ).all()

    bill_rows = session.execute(
        select(
            Bill.restaurant_id,
            Bill.grand_total_minor,
            Bill.created_at,
        ).where(
            Bill.restaurant_id.in_(rest_ids),
            Bill.created_at >= window.start_utc,
            Bill.created_at <= window.end_utc,
            Bill.status.in_(_BILLABLE_STATUSES),
        )
    ).all()

    qr_counts = dict(
        session.execute(
            select(QrVisitEvent.restaurant_id, func.count(QrVisitEvent.id))
            .where(
                QrVisitEvent.restaurant_id.in_(rest_ids),
                QrVisitEvent.event_type == "qr_landing",
                QrVisitEvent.occurred_at >= window.start_utc,
                QrVisitEvent.occurred_at <= window.end_utc,
            )
            .group_by(QrVisitEvent.restaurant_id)
        ).all()
    )

    per_rest: dict[uuid.UUID, dict[str, int]] = {
        rid: {"orders_count": 0, "completed_orders": 0, "order_value_minor": 0, "billed_revenue_minor": 0, "billed_count": 0}
        for rid in rest_ids
    }
    daily: dict[str, dict[str, int]] = {}
    cur = window.start_date
    while cur <= window.end_date:
        daily[cur.isoformat()] = {"orders_count": 0, "billed_revenue_minor": 0}
        cur += timedelta(days=1)

    for rid, status_val, total_minor, created_at in order_rows:
        b = per_rest[rid]
        if status_val not in {"rejected", "cancelled"}:
            b["orders_count"] += 1
            b["order_value_minor"] += int(total_minor or 0)
            if status_val in {"kitchen_completed", "closed"}:
                b["completed_orders"] += 1
            dt = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
            dk = dt.astimezone(timezone.utc).date().isoformat()
            if dk in daily:
                daily[dk]["orders_count"] += 1

    for rid, grand_total, created_at in bill_rows:
        b = per_rest[rid]
        b["billed_count"] += 1
        b["billed_revenue_minor"] += int(grand_total or 0)
        dt = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
        dk = dt.astimezone(timezone.utc).date().isoformat()
        if dk in daily:
            daily[dk]["billed_revenue_minor"] += int(grand_total or 0)

    out_rests: list[dict[str, Any]] = []
    tot_orders = 0
    tot_order_val = 0
    tot_billed = 0
    tot_qr = 0

    for r, role in rows:
        m = per_rest[r.id]
        qr = int(qr_counts.get(r.id, 0) or 0)
        aov = (
            (m["order_value_minor"] + m["orders_count"] // 2) // m["orders_count"]
            if m["orders_count"]
            else 0
        )
        tot_orders += m["orders_count"]
        tot_order_val += m["order_value_minor"]
        tot_billed += m["billed_revenue_minor"]
        tot_qr += qr
        out_rests.append(
            {
                "restaurant_id": str(r.id),
                "name": r.name,
                "slug": r.slug,
                "role": role,
                "currency": r.currency,
                "city": r.city,
                "orders_count": m["orders_count"],
                "completed_orders": m["completed_orders"],
                "order_value_minor": m["order_value_minor"],
                "billed_revenue_minor": m["billed_revenue_minor"],
                "average_order_value_minor": aov,
                "qr_visits": qr,
            }
        )

    out_rests.sort(key=lambda x: (-x["billed_revenue_minor"], -x["order_value_minor"], x["name"].lower()))
    return {
        "window_days": window.days,
        "date_from": window.start_date.isoformat(),
        "date_to": window.end_date.isoformat(),
        "restaurant_count": len(out_rests),
        "total_orders": tot_orders,
        "total_order_value_minor": tot_order_val,
        "total_billed_revenue_minor": tot_billed,
        "total_qr_visits": tot_qr,
        "restaurants": out_rests,
        "daily_series": [{"date": k, **v} for k, v in sorted(daily.items())],
    }
