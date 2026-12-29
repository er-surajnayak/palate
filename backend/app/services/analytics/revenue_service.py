"""Revenue and order analytics with strict separation of order value, billed value, and existing payments."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Bill, Order, PaymentRecord, RefundRecord
from backend.app.services.analytics.timezone_utils import DateWindow

_BILLABLE_STATUSES = {"finalized", "partially_paid", "paid", "refunded"}
_PAYMENT_HOLD_NOTE = (
    "Offline payment development is on hold; recorded collections reflect existing payment records only."
)


def _to_local(dt: datetime, tz) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz)


def _pct_growth_bps(current: int, previous: int) -> int | None:
    if previous <= 0:
        return None
    return ((current - previous) * 10_000 + previous // 2) // previous


def get_revenue_analytics(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    currency: str,
    window: DateWindow,
) -> dict[str, Any]:
    """Compute restaurant-local revenue & order trends from orders and finalized bills."""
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
                Bill.status != "void",
            )
        ).all()
    )
    prev_bills = list(
        session.scalars(
            select(Bill.grand_total_minor).where(
                Bill.restaurant_id == restaurant_id,
                Bill.created_at >= window.prev_start_utc,
                Bill.created_at <= window.prev_end_utc,
                Bill.status.in_(_BILLABLE_STATUSES),
            )
        ).all()
    )
    payments = list(
        session.scalars(
            select(PaymentRecord).where(
                PaymentRecord.restaurant_id == restaurant_id,
                PaymentRecord.recorded_at >= window.start_utc,
                PaymentRecord.recorded_at <= window.end_utc,
                PaymentRecord.status != "voided",
            )
        ).all()
    )
    refunds = list(
        session.scalars(
            select(RefundRecord).where(
                RefundRecord.restaurant_id == restaurant_id,
                RefundRecord.created_at >= window.start_utc,
                RefundRecord.created_at <= window.end_utc,
            )
        ).all()
    )

    total_orders = len(orders)
    completed_orders = sum(1 for o in orders if o.status == "kitchen_completed")
    closed_orders = sum(1 for o in orders if o.status == "closed")
    rejected_orders = sum(1 for o in orders if o.status == "rejected")
    cancelled_orders = sum(1 for o in orders if o.status == "cancelled")
    non_rejected_orders = [o for o in orders if o.status not in {"rejected", "cancelled"}]
    order_value_minor = sum(int(o.total_minor or 0) for o in non_rejected_orders)

    finalized_bills = [b for b in bills if b.status in _BILLABLE_STATUSES]
    gross_billed_minor = sum(int(b.grand_total_minor or 0) for b in finalized_bills)
    total_refunds_minor = sum(int(r.amount_minor or 0) for r in refunds)
    net_billed_minor = max(0, gross_billed_minor - total_refunds_minor)
    gross_collections_minor = sum(int(p.amount_minor or 0) for p in payments)
    recorded_collections_minor = max(0, gross_collections_minor - total_refunds_minor)

    prev_gross_billed = sum(int(gt or 0) for gt in prev_bills)
    revenue_growth_bps = _pct_growth_bps(gross_billed_minor, prev_gross_billed)

    aov_order_minor = (
        (order_value_minor + len(non_rejected_orders) // 2) // len(non_rejected_orders)
        if non_rejected_orders
        else 0
    )
    avg_bill_minor = (
        (gross_billed_minor + len(finalized_bills) // 2) // len(finalized_bills)
        if finalized_bills
        else 0
    )

    daily: dict[str, dict[str, int]] = {}
    cur = window.start_date
    while cur <= window.end_date:
        daily[cur.isoformat()] = {
            "orders_count": 0,
            "order_value_minor": 0,
            "billed_revenue_minor": 0,
            "billed_count": 0,
        }
        cur += timedelta(days=1)

    weekly: dict[str, dict[str, int]] = {}
    monthly: dict[str, dict[str, int]] = {}
    peak_hours = [{"hour": h, "orders_count": 0, "order_value_minor": 0} for h in range(24)]

    for o in orders:
        loc = _to_local(o.created_at, window.tz)
        d_key = loc.date().isoformat()
        iso_y, iso_w, _ = loc.isocalendar()
        w_key = f"{iso_y}-W{iso_w:02d}"
        m_key = loc.strftime("%Y-%m")
        is_valid = o.status not in {"rejected", "cancelled"}
        val = int(o.total_minor or 0) if is_valid else 0

        if d_key in daily:
            daily[d_key]["orders_count"] += 1
            daily[d_key]["order_value_minor"] += val
        w_bucket = weekly.setdefault(
            w_key, {"orders_count": 0, "order_value_minor": 0, "billed_revenue_minor": 0}
        )
        w_bucket["orders_count"] += 1
        w_bucket["order_value_minor"] += val
        m_bucket = monthly.setdefault(
            m_key, {"orders_count": 0, "order_value_minor": 0, "billed_revenue_minor": 0}
        )
        m_bucket["orders_count"] += 1
        m_bucket["order_value_minor"] += val

        if is_valid:
            peak_hours[loc.hour]["orders_count"] += 1
            peak_hours[loc.hour]["order_value_minor"] += val

    for b in finalized_bills:
        loc = _to_local(b.created_at, window.tz)
        d_key = loc.date().isoformat()
        iso_y, iso_w, _ = loc.isocalendar()
        w_key = f"{iso_y}-W{iso_w:02d}"
        m_key = loc.strftime("%Y-%m")
        gt = int(b.grand_total_minor or 0)
        if d_key in daily:
            daily[d_key]["billed_revenue_minor"] += gt
            daily[d_key]["billed_count"] += 1
        weekly.setdefault(
            w_key, {"orders_count": 0, "order_value_minor": 0, "billed_revenue_minor": 0}
        )["billed_revenue_minor"] += gt
        monthly.setdefault(
            m_key, {"orders_count": 0, "order_value_minor": 0, "billed_revenue_minor": 0}
        )["billed_revenue_minor"] += gt

    return {
        "restaurant_id": str(restaurant_id),
        "currency": currency,
        "timezone": window.tz_name,
        "date_from": window.start_date.isoformat(),
        "date_to": window.end_date.isoformat(),
        "window_days": window.days,
        "total_orders": total_orders,
        "completed_orders": completed_orders,
        "closed_orders": closed_orders,
        "cancelled_orders": cancelled_orders,
        "rejected_orders": rejected_orders,
        "billed_orders": len(finalized_bills),
        "order_value_minor": order_value_minor,
        "gross_billed_minor": gross_billed_minor,
        "net_billed_minor": net_billed_minor,
        "recorded_collections_minor": recorded_collections_minor,
        "has_payment_records": len(payments) > 0 or len(refunds) > 0,
        "payment_tracking_note": _PAYMENT_HOLD_NOTE,
        "average_order_value_minor": aov_order_minor,
        "average_bill_value_minor": avg_bill_minor,
        "previous_gross_billed_minor": prev_gross_billed,
        "revenue_growth_bps": revenue_growth_bps,
        "daily_series": [{"date": k, **v} for k, v in sorted(daily.items())],
        "weekly_series": [{"week": k, **v} for k, v in sorted(weekly.items())],
        "monthly_series": [{"month": k, **v} for k, v in sorted(monthly.items())],
        "peak_hours": peak_hours,
    }
