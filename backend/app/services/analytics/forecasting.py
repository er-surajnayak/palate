"""Explainable deterministic demand forecasting (requires >= 14 days of order history)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Order, OrderItem
from backend.app.services.analytics.timezone_utils import resolve_restaurant_tz

MIN_HISTORY_DAYS = 14


def compute_demand_forecast(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    currency: str,
    tz_name: str | None = None,
    horizon_days: int = 7,
) -> dict[str, Any]:
    """Deterministic rolling 4-week day-of-week moving average forecast (zero LLM calls)."""
    tz, resolved_tz = resolve_restaurant_tz(tz_name)
    now_local = datetime.now(timezone.utc).astimezone(tz)
    lookback_start = (now_local - timedelta(days=60)).astimezone(timezone.utc)

    orders = list(
        session.scalars(
            select(Order).where(
                Order.restaurant_id == restaurant_id,
                Order.created_at >= lookback_start,
                Order.status.notin_(["rejected", "cancelled"]),
            )
        ).all()
    )

    daily_orders: dict[date, int] = defaultdict(int)
    daily_value: dict[date, int] = defaultdict(int)
    for o in orders:
        dt = o.created_at if o.created_at.tzinfo else o.created_at.replace(tzinfo=timezone.utc)
        d = dt.astimezone(tz).date()
        daily_orders[d] += 1
        daily_value[d] += int(o.total_minor or 0)

    history_days = len(daily_orders)
    if history_days < MIN_HISTORY_DAYS:
        return {
            "restaurant_id": str(restaurant_id),
            "currency": currency,
            "timezone": resolved_tz,
            "eligible": False,
            "is_estimate": True,
            "history_days": history_days,
            "min_required_days": MIN_HISTORY_DAYS,
            "confidence": "insufficient_data",
            "trend_adjustment_bps": 0,
            "forecast_days": [],
            "expected_popular_dishes": [],
            "limitations": [
                f"At least {MIN_HISTORY_DAYS} days of genuine order history are required before presenting demand forecasts (currently {history_days} days)."
            ],
        }

    # Build 28-day rolling day-of-week buckets
    today = now_local.date()
    dow_orders: dict[int, list[int]] = defaultdict(list)
    dow_values: dict[int, list[int]] = defaultdict(list)
    last14_sum = 0
    prior14_sum = 0

    for offset in range(1, 29):
        d = today - timedelta(days=offset)
        cnt = daily_orders.get(d, 0)
        val = daily_value.get(d, 0)
        dow_orders[d.weekday()].append(cnt)
        dow_values[d.weekday()].append(val)
        if offset <= 14:
            last14_sum += cnt
        else:
            prior14_sum += cnt

    # Conservative clamped trend adjustment (-25% to +25%)
    if prior14_sum > 0:
        raw_trend_bps = ((last14_sum - prior14_sum) * 10_000) // prior14_sum
        trend_bps = max(-2500, min(2500, raw_trend_bps))
    else:
        trend_bps = 0

    confidence = "low" if history_days < 28 else ("medium" if history_days < 56 else "high")
    forecast_days: list[dict[str, Any]] = []
    horizon = max(1, min(14, int(horizon_days)))

    for step in range(1, horizon + 1):
        target_d = today + timedelta(days=step)
        samples_o = dow_orders.get(target_d.weekday()) or [0]
        samples_v = dow_values.get(target_d.weekday()) or [0]
        avg_o = sum(samples_o) / len(samples_o)
        avg_v = sum(samples_v) // len(samples_v)
        adj_o = max(0, int(round(avg_o * (10_000 + trend_bps) / 10_000)))
        adj_v = max(0, (avg_v * (10_000 + trend_bps)) // 10_000)
        spread = max(1, (adj_o * 20) // 100) if adj_o > 0 else 1
        forecast_days.append(
            {
                "date": target_d.isoformat(),
                "weekday": target_d.strftime("%a"),
                "expected_orders": adj_o,
                "low_orders": max(0, adj_o - spread),
                "high_orders": adj_o + spread,
                "expected_order_value_minor": adj_v,
            }
        )

    # Top expected popular dishes from recent 28 days velocity
    recent_28_utc = (now_local - timedelta(days=28)).astimezone(timezone.utc)
    item_rows = session.execute(
        select(OrderItem.item_id, OrderItem.item_name, OrderItem.quantity)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            OrderItem.restaurant_id == restaurant_id,
            Order.restaurant_id == restaurant_id,
            Order.created_at >= recent_28_utc,
            Order.status.notin_(["rejected", "cancelled"]),
            OrderItem.status != "rejected",
        )
    ).all()
    qty_by_item: dict[str, tuple[str, int]] = {}
    for iid, iname, q in item_rows:
        prev_name, prev_q = qty_by_item.get(iid, (iname, 0))
        qty_by_item[iid] = (prev_name, prev_q + int(q or 0))
    popular = sorted(
        [
            {
                "item_id": iid,
                "item_name": name,
                "recent_28d_quantity": qty,
                "expected_next_7d_quantity": max(0, (qty * horizon + 14) // 28),
            }
            for iid, (name, qty) in qty_by_item.items()
        ],
        key=lambda x: -x["recent_28d_quantity"],
    )[:8]

    return {
        "restaurant_id": str(restaurant_id),
        "currency": currency,
        "timezone": resolved_tz,
        "eligible": True,
        "is_estimate": True,
        "history_days": history_days,
        "min_required_days": MIN_HISTORY_DAYS,
        "confidence": confidence,
        "trend_adjustment_bps": trend_bps,
        "forecast_days": forecast_days,
        "expected_popular_dishes": popular,
        "limitations": [
            "Estimates are based on a rolling 4-week day-of-week moving average and are NOT actual sales.",
            "External events, holidays, weather, and menu price changes are not modeled.",
        ],
    }
