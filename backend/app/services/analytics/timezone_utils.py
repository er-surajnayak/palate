"""Timezone-aware date window helpers for restaurant-facing analytics and BI."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def resolve_restaurant_tz(tz_name: str | None) -> tuple[ZoneInfo, str]:
    candidate = (tz_name or "").strip() or "Asia/Kolkata"
    try:
        return ZoneInfo(candidate), candidate
    except ZoneInfoNotFoundError:
        try:
            return ZoneInfo("Asia/Kolkata"), "Asia/Kolkata"
        except ZoneInfoNotFoundError:
            return ZoneInfo("UTC"), "UTC"


@dataclass(frozen=True)
class DateWindow:
    tz: ZoneInfo
    tz_name: str
    start_date: date
    end_date: date
    start_utc: datetime
    end_utc: datetime
    prev_start_utc: datetime
    prev_end_utc: datetime
    days: int


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw or not raw.strip():
        return None
    s = raw.strip()
    if len(s) >= 10:
        return date.fromisoformat(s[:10])
    return date.fromisoformat(s)


def resolve_date_window(
    tz_name: str | None,
    *,
    days: int = 30,
    date_from: str | None = None,
    date_to: str | None = None,
) -> DateWindow:
    """Resolve local-timezone inclusive date range [start_date, end_date] into UTC bounds."""
    tz, resolved_name = resolve_restaurant_tz(tz_name)
    now_local = datetime.now(timezone.utc).astimezone(tz)
    parsed_from = _parse_iso_date(date_from)
    parsed_to = _parse_iso_date(date_to)

    if parsed_from is not None or parsed_to is not None:
        end_d = parsed_to or now_local.date()
        start_d = parsed_from or (end_d - timedelta(days=max(0, days - 1)))
        if start_d > end_d:
            start_d, end_d = end_d, start_d
        span_days = max(1, (end_d - start_d).days + 1)
        if span_days > 366:
            start_d = end_d - timedelta(days=365)
            span_days = 366
    else:
        span_days = max(1, min(366, int(days)))
        end_d = now_local.date()
        start_d = end_d - timedelta(days=span_days - 1)

    start_local = datetime.combine(start_d, time.min, tzinfo=tz)
    end_local = datetime.combine(end_d, time(23, 59, 59, 999999), tzinfo=tz)
    prev_end_d = start_d - timedelta(days=1)
    prev_start_d = prev_end_d - timedelta(days=span_days - 1)
    prev_start_local = datetime.combine(prev_start_d, time.min, tzinfo=tz)
    prev_end_local = datetime.combine(prev_end_d, time(23, 59, 59, 999999), tzinfo=tz)

    return DateWindow(
        tz=tz,
        tz_name=resolved_name,
        start_date=start_d,
        end_date=end_d,
        start_utc=start_local.astimezone(timezone.utc),
        end_utc=end_local.astimezone(timezone.utc),
        prev_start_utc=prev_start_local.astimezone(timezone.utc),
        prev_end_utc=prev_end_local.astimezone(timezone.utc),
        days=span_days,
    )
