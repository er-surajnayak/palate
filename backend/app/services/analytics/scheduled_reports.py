"""Scheduled report configuration CRUD and execution tracking (in-app archive, no paid email provider)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Restaurant, ScheduledReportConfig, ScheduledReportRun
from backend.app.services.analytics.exports import generate_analytics_export
from backend.app.services.analytics.timezone_utils import resolve_date_window

_CADENCE_DELTAS = {
    "daily": timedelta(days=1),
    "weekly": timedelta(days=7),
    "monthly": timedelta(days=30),
}


def _next_run(cadence: str, from_dt: datetime) -> datetime:
    return from_dt + _CADENCE_DELTAS.get(cadence, timedelta(days=7))


def serialize_scheduled_config(
    cfg: ScheduledReportConfig,
    recent_runs: list[ScheduledReportRun] | None = None,
) -> dict[str, Any]:
    return {
        "id": str(cfg.id),
        "restaurant_id": str(cfg.restaurant_id),
        "name": cfg.name,
        "report_category": cfg.report_category,
        "export_format": cfg.export_format,
        "cadence": cfg.cadence,
        "window_days": int(cfg.window_days),
        "timezone": cfg.timezone,
        "delivery_mode": cfg.delivery_mode,
        "recipient_label": cfg.recipient_label,
        "is_active": bool(cfg.is_active),
        "last_run_at": cfg.last_run_at.isoformat() if cfg.last_run_at else None,
        "next_run_at": cfg.next_run_at.isoformat() if cfg.next_run_at else None,
        "created_by": cfg.created_by,
        "created_at": cfg.created_at.isoformat(),
        "recent_runs": [
            {
                "id": str(r.id),
                "status": r.status,
                "report_category": r.report_category,
                "export_format": r.export_format,
                "row_count": int(r.row_count),
                "summary_payload": dict(r.summary_payload or {}),
                "error_message": r.error_message,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            for r in (recent_runs or [])
        ],
    }


def list_scheduled_reports(session: Session, *, restaurant_id: uuid.UUID) -> list[dict[str, Any]]:
    configs = list(
        session.scalars(
            select(ScheduledReportConfig)
            .where(ScheduledReportConfig.restaurant_id == restaurant_id)
            .order_by(ScheduledReportConfig.created_at.desc())
        ).all()
    )
    if not configs:
        return []
    runs = list(
        session.scalars(
            select(ScheduledReportRun)
            .where(
                ScheduledReportRun.restaurant_id == restaurant_id,
                ScheduledReportRun.config_id.in_([c.id for c in configs]),
            )
            .order_by(ScheduledReportRun.created_at.desc())
            .limit(100)
        ).all()
    )
    runs_by_cfg: dict[uuid.UUID, list[ScheduledReportRun]] = {}
    for r in runs:
        lst = runs_by_cfg.setdefault(r.config_id, [])
        if len(lst) < 5:
            lst.append(r)
    return [serialize_scheduled_config(c, runs_by_cfg.get(c.id, [])) for c in configs]


def create_scheduled_report(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    name: str,
    report_category: str,
    export_format: str,
    cadence: str,
    window_days: int,
    timezone_name: str,
    recipient_label: str | None,
    actor_email: str,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    cfg = ScheduledReportConfig(
        restaurant_id=restaurant_id,
        name=name.strip()[:160],
        report_category=report_category,
        export_format=export_format,
        cadence=cadence,
        window_days=max(1, min(365, int(window_days))),
        timezone=timezone_name or "Asia/Kolkata",
        delivery_mode="in_app_archive",
        recipient_label=recipient_label.strip()[:255] if recipient_label and recipient_label.strip() else None,
        is_active=True,
        next_run_at=_next_run(cadence, now),
        created_by=actor_email,
        created_at=now,
        updated_at=now,
    )
    session.add(cfg)
    session.flush()
    return serialize_scheduled_config(cfg, [])


def update_scheduled_report(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    config_id: uuid.UUID,
    updates: dict[str, Any],
) -> dict[str, Any] | None:
    cfg = session.scalar(
        select(ScheduledReportConfig).where(
            ScheduledReportConfig.id == config_id,
            ScheduledReportConfig.restaurant_id == restaurant_id,
        )
    )
    if cfg is None:
        return None
    for key in ("name", "report_category", "export_format", "cadence", "window_days", "recipient_label", "is_active"):
        if key in updates and updates[key] is not None:
            setattr(cfg, key, updates[key])
    cfg.updated_at = datetime.now(timezone.utc)
    if "cadence" in updates and updates["cadence"] is not None:
        cfg.next_run_at = _next_run(cfg.cadence, cfg.updated_at)
    session.flush()
    return serialize_scheduled_config(cfg, [])


def delete_scheduled_report(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    config_id: uuid.UUID,
) -> bool:
    cfg = session.scalar(
        select(ScheduledReportConfig).where(
            ScheduledReportConfig.id == config_id,
            ScheduledReportConfig.restaurant_id == restaurant_id,
        )
    )
    if cfg is None:
        return False
    session.delete(cfg)
    session.flush()
    return True


def execute_scheduled_report_run(
    session: Session,
    *,
    restaurant: Restaurant,
    config_id: uuid.UUID,
    cfg: ScheduledReportConfig | None = None,
    failure_backoff_seconds: int | None = None,
) -> dict[str, Any] | None:
    if cfg is None:
        cfg = session.scalar(
            select(ScheduledReportConfig).where(
                ScheduledReportConfig.id == config_id,
                ScheduledReportConfig.restaurant_id == restaurant.id,
            )
        )
    if cfg is None:
        return None

    started = datetime.now(timezone.utc)
    run = ScheduledReportRun(
        restaurant_id=restaurant.id,
        config_id=cfg.id,
        status="queued",
        report_category=cfg.report_category,
        export_format=cfg.export_format,
        row_count=0,
        summary_payload={},
        started_at=started,
        created_at=started,
    )
    session.add(run)
    session.flush()

    try:
        with session.begin_nested():
            window = resolve_date_window(cfg.timezone, days=cfg.window_days)
            content, _mime, filename, row_count = generate_analytics_export(
                session,
                restaurant=restaurant,
                category=cfg.report_category,  # type: ignore[arg-type]
                fmt=cfg.export_format,  # type: ignore[arg-type]
                window=window,
            )
            completed = datetime.now(timezone.utc)
            run.status = "completed"
            run.row_count = row_count
            run.summary_payload = {
                "filename": filename,
                "byte_size": len(content),
                "date_from": window.start_date.isoformat(),
                "date_to": window.end_date.isoformat(),
                "delivery_mode": cfg.delivery_mode,
            }
            run.completed_at = completed
            cfg.last_run_at = completed
            cfg.next_run_at = _next_run(cfg.cadence, completed)
    except Exception as exc:
        failed_at = datetime.now(timezone.utc)
        run.status = "failed"
        run.error_message = str(exc)[:500]
        run.completed_at = failed_at
        if failure_backoff_seconds is not None and failure_backoff_seconds > 0:
            cfg.next_run_at = failed_at + timedelta(seconds=failure_backoff_seconds)

    session.flush()
    return {
        "id": str(run.id),
        "config_id": str(cfg.id),
        "status": run.status,
        "report_category": run.report_category,
        "export_format": run.export_format,
        "row_count": int(run.row_count),
        "summary_payload": dict(run.summary_payload or {}),
        "error_message": run.error_message,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
    }


def claim_next_due_scheduled_report(
    session: Session,
    *,
    now: datetime | None = None,
) -> ScheduledReportConfig | None:
    """Atomically claim one due active scheduled report config via FOR UPDATE SKIP LOCKED."""
    current = now or datetime.now(timezone.utc)
    stmt = (
        select(ScheduledReportConfig)
        .where(
            ScheduledReportConfig.is_active.is_(True),
            ScheduledReportConfig.next_run_at.is_not(None),
            ScheduledReportConfig.next_run_at <= current,
        )
        .order_by(ScheduledReportConfig.next_run_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    return session.scalar(stmt)


def run_next_due_scheduled_report(
    session: Session,
    *,
    now: datetime | None = None,
    failure_backoff_seconds: int = 900,
) -> dict[str, Any] | None:
    """Claim and execute at most one due scheduled report. Safe for concurrent workers."""
    cfg = claim_next_due_scheduled_report(session, now=now)
    if cfg is None:
        return None
    restaurant = session.get(Restaurant, cfg.restaurant_id)
    if restaurant is None:
        failed_at = now or datetime.now(timezone.utc)
        cfg.is_active = False
        cfg.updated_at = failed_at
        session.flush()
        return {
            "config_id": str(cfg.id),
            "status": "failed",
            "error_message": f"Restaurant '{cfg.restaurant_id}' not found.",
        }
    return execute_scheduled_report_run(
        session,
        restaurant=restaurant,
        config_id=cfg.id,
        cfg=cfg,
        failure_backoff_seconds=failure_backoff_seconds,
    )
