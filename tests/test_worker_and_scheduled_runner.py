"""Unit tests for due scheduled-report selection, claim idempotency, and unified worker loop."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import uuid

from sqlalchemy.dialects import postgresql

from backend.app.services.analytics.scheduled_reports import (
    claim_next_due_scheduled_report,
    run_next_due_scheduled_report,
)
from backend.app.workers.runner import UnifiedWorkerRunner, WorkerConfig


def _fake_session_factory(session: object):
    @contextmanager
    def _ctx():
        yield session

    class _Factory:
        def __call__(self):
            return session

    factory = _Factory()
    return factory, _ctx


def test_claim_next_due_scheduled_report_returns_none_when_empty() -> None:
    session = MagicMock()
    session.scalar.return_value = None

    result = claim_next_due_scheduled_report(session, now=datetime(2026, 12, 30, tzinfo=timezone.utc))

    assert result is None
    stmt = session.scalar.call_args[0][0]
    compiled = str(stmt.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE SKIP LOCKED" in compiled
    assert "scheduled_report_configs.is_active IS true" in compiled
    assert "scheduled_report_configs.next_run_at <= " in compiled


def test_run_next_due_scheduled_report_idempotent_after_claim() -> None:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    rest_id = uuid.uuid4()
    cfg = SimpleNamespace(
        id=uuid.uuid4(),
        restaurant_id=rest_id,
        report_category="revenue",
        export_format="csv",
        cadence="daily",
        window_days=7,
        timezone="Asia/Kolkata",
        delivery_mode="in_app_archive",
        is_active=True,
        last_run_at=None,
        next_run_at=now - timedelta(minutes=5),
    )
    restaurant = SimpleNamespace(id=rest_id, name="Test Bistro")

    session = MagicMock()
    session.get.return_value = restaurant
    session.begin_nested.return_value.__enter__ = lambda s: s
    session.begin_nested.return_value.__exit__ = lambda s, *a: False

    # First call claims cfg; second call sees no due report (None)
    session.scalar.side_effect = [cfg, None]

    with (
        patch(
            "backend.app.services.analytics.scheduled_reports.generate_analytics_export",
            return_value=(b"a,b\n1,2\n", "text/csv", "rev.csv", 1),
        ),
        patch(
            "backend.app.services.analytics.scheduled_reports.resolve_date_window",
            return_value=SimpleNamespace(
                start_date=now.date() - timedelta(days=7),
                end_date=now.date(),
            ),
        ),
    ):
        first = run_next_due_scheduled_report(session, now=now)
        second = run_next_due_scheduled_report(session, now=now)

    assert first is not None
    assert first["status"] == "completed"
    assert first["row_count"] == 1
    assert cfg.last_run_at is not None
    assert cfg.next_run_at > now
    assert second is None


def test_run_next_due_scheduled_report_applies_backoff_on_failure() -> None:
    now = datetime.now(timezone.utc)
    rest_id = uuid.uuid4()
    cfg = SimpleNamespace(
        id=uuid.uuid4(),
        restaurant_id=rest_id,
        report_category="revenue",
        export_format="csv",
        cadence="daily",
        window_days=7,
        timezone="Asia/Kolkata",
        delivery_mode="in_app_archive",
        is_active=True,
        last_run_at=None,
        next_run_at=now - timedelta(minutes=1),
    )
    restaurant = SimpleNamespace(id=rest_id, name="Test Bistro")

    session = MagicMock()
    session.get.return_value = restaurant
    session.scalar.return_value = cfg
    session.begin_nested.return_value.__enter__ = lambda s: s
    session.begin_nested.return_value.__exit__ = lambda s, *a: False

    with patch(
        "backend.app.services.analytics.scheduled_reports.generate_analytics_export",
        side_effect=RuntimeError("boom"),
    ):
        result = run_next_due_scheduled_report(session, now=now, failure_backoff_seconds=900)

    assert result is not None
    assert result["status"] == "failed"
    assert result["error_message"] == "boom"
    assert cfg.next_run_at > now


def test_run_next_due_scheduled_report_deactivates_missing_restaurant() -> None:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    cfg = SimpleNamespace(
        id=uuid.uuid4(),
        restaurant_id=uuid.uuid4(),
        is_active=True,
        updated_at=now - timedelta(days=1),
    )
    session = MagicMock()
    session.scalar.return_value = cfg
    session.get.return_value = None

    result = run_next_due_scheduled_report(session, now=now)

    assert result is not None
    assert result["status"] == "failed"
    assert cfg.is_active is False


def test_unified_worker_runner_interval_and_graceful_shutdown() -> None:
    fake_job = SimpleNamespace(id=uuid.uuid4(), status="completed", attempt_count=1)
    ingestion_worker = MagicMock()
    ingestion_worker.run_once.side_effect = [fake_job, None]

    report_calls: list[int] = []

    def fake_report_runner(_session, **_kwargs):
        report_calls.append(1)
        return {"id": "r1", "config_id": "c1", "status": "completed", "row_count": 3}

    times = iter([100.0, 110.0])  # Second call is only +10s (< report_poll_seconds=30)
    session = MagicMock()
    factory = MagicMock()

    runner = UnifiedWorkerRunner(
        ingestion_worker=ingestion_worker,
        session_factory=factory,
        config=WorkerConfig(worker_id="w-test", poll_seconds=0.1, report_poll_seconds=30.0),
        report_runner=fake_report_runner,
        clock=lambda: next(times),
    )

    with patch("backend.app.workers.runner.session_scope") as mock_scope:
        mock_scope.return_value.__enter__.return_value = session
        mock_scope.return_value.__exit__.return_value = False

        p1 = runner.run_iteration()
        p2 = runner.run_iteration()

    assert p1 == (True, True)
    assert p2 == (False, False)
    assert len(report_calls) == 1

    # Graceful shutdown
    runner.request_shutdown(15)
    assert runner.run_forever() == 0


def test_unified_worker_runner_survives_iteration_errors() -> None:
    ingestion_worker = MagicMock()
    ingestion_worker.run_once.side_effect = RuntimeError("db glitch")

    def failing_report_runner(_session, **_kwargs):
        raise RuntimeError("report glitch")

    session = MagicMock()
    runner = UnifiedWorkerRunner(
        ingestion_worker=ingestion_worker,
        session_factory=MagicMock(),
        config=WorkerConfig(worker_id="w-err", poll_seconds=0.1, report_poll_seconds=30.0),
        report_runner=failing_report_runner,
        clock=lambda: 100.0,
    )

    with patch("backend.app.workers.runner.session_scope") as mock_scope:
        mock_scope.return_value.__enter__.return_value = session
        mock_scope.return_value.__exit__.return_value = False
        result = runner.run_iteration()

    assert result == (False, False)
