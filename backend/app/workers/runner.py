"""Unified production worker: ingestion jobs + due scheduled reports.

Run with:
    python -m backend.app.workers.runner

Environment variables:
    PALATE_WORKER_ID                       Optional worker identifier (default: auto-generated).
    PALATE_WORKER_POLL_SECONDS             Idle sleep between ingestion checks (default: 2.0).
    PALATE_WORKER_REPORT_POLL_SECONDS      Interval between due scheduled-report scans (default: 30.0).
    PALATE_WORKER_LEASE_SECONDS            Ingestion job lease duration in seconds (default: 120).
    PALATE_WORKER_FAILURE_BACKOFF_SECONDS  Retry backoff after a failed scheduled report (default: 900).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
import os
import signal
import socket
import threading
import time
from typing import Any, Callable
import uuid

from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import get_settings
from backend.app.db.session import session_scope
from backend.app.services.analytics.scheduled_reports import run_next_due_scheduled_report
from backend.app.workers.ingestion_worker import IngestionJobWorker, build_default_worker

logger = logging.getLogger(__name__)


def _log_event(level: int, event: str, **fields: Any) -> None:
    payload = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        **fields,
    }
    logger.log(level, json.dumps(payload, default=str, sort_keys=True))


@dataclass(frozen=True)
class WorkerConfig:
    worker_id: str
    poll_seconds: float = 2.0
    report_poll_seconds: float = 30.0
    lease_seconds: int = 120
    failure_backoff_seconds: int = 900

    @classmethod
    def from_env(cls) -> "WorkerConfig":
        raw_id = os.getenv("PALATE_WORKER_ID", "").strip()
        host = socket.gethostname() or "host"
        worker_id = raw_id or f"worker-{host}-{uuid.uuid4().hex[:8]}"
        return cls(
            worker_id=worker_id,
            poll_seconds=max(0.1, float(os.getenv("PALATE_WORKER_POLL_SECONDS", "2.0"))),
            report_poll_seconds=max(1.0, float(os.getenv("PALATE_WORKER_REPORT_POLL_SECONDS", "30.0"))),
            lease_seconds=max(30, int(os.getenv("PALATE_WORKER_LEASE_SECONDS", "120"))),
            failure_backoff_seconds=max(60, int(os.getenv("PALATE_WORKER_FAILURE_BACKOFF_SECONDS", "900"))),
        )


class UnifiedWorkerRunner:
    """Runs ingestion jobs and due scheduled reports in a single process with graceful shutdown."""

    def __init__(
        self,
        *,
        ingestion_worker: IngestionJobWorker,
        session_factory: sessionmaker[Session],
        config: WorkerConfig,
        report_runner: Callable[..., dict[str, Any] | None] = run_next_due_scheduled_report,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ingestion_worker = ingestion_worker
        self.session_factory = session_factory
        self.config = config
        self.report_runner = report_runner
        self.clock = clock
        self._stop_event = threading.Event()
        self._last_report_scan: float = float("-inf")

    def request_shutdown(self, signum: int | None = None, _frame: Any = None) -> None:
        _log_event(
            logging.INFO,
            "worker_shutdown_requested",
            worker_id=self.config.worker_id,
            signal=signum,
        )
        self._stop_event.set()

    def run_iteration(self) -> tuple[bool, bool]:
        """Run one pass: claim at most one ingestion job, and scan due reports if interval elapsed.

        Returns (processed_ingestion_job, processed_scheduled_report).
        """
        processed_job = False
        processed_report = False

        try:
            with session_scope(self.session_factory) as session:
                job = self.ingestion_worker.run_once(session)
            if job is not None:
                processed_job = True
                _log_event(
                    logging.INFO,
                    "ingestion_job_processed",
                    worker_id=self.config.worker_id,
                    job_id=str(job.id),
                    status=job.status,
                    attempt_count=job.attempt_count,
                )
        except Exception as exc:
            _log_event(
                logging.ERROR,
                "ingestion_iteration_error",
                worker_id=self.config.worker_id,
                error=type(exc).__name__,
                detail=str(exc)[:300],
            )

        now_mono = self.clock()
        if (now_mono - self._last_report_scan) >= self.config.report_poll_seconds:
            self._last_report_scan = now_mono
            try:
                with session_scope(self.session_factory) as session:
                    run_result = self.report_runner(
                        session,
                        failure_backoff_seconds=self.config.failure_backoff_seconds,
                    )
                if run_result is not None:
                    processed_report = True
                    _log_event(
                        logging.INFO,
                        "scheduled_report_processed",
                        worker_id=self.config.worker_id,
                        config_id=run_result.get("config_id"),
                        run_id=run_result.get("id"),
                        status=run_result.get("status"),
                        row_count=run_result.get("row_count"),
                    )
            except Exception as exc:
                _log_event(
                    logging.ERROR,
                    "scheduled_report_iteration_error",
                    worker_id=self.config.worker_id,
                    error=type(exc).__name__,
                    detail=str(exc)[:300],
                )

        return processed_job, processed_report

    def run_forever(self) -> int:
        _log_event(
            logging.INFO,
            "worker_started",
            worker_id=self.config.worker_id,
            poll_seconds=self.config.poll_seconds,
            report_poll_seconds=self.config.report_poll_seconds,
            lease_seconds=self.config.lease_seconds,
            failure_backoff_seconds=self.config.failure_backoff_seconds,
        )
        while not self._stop_event.is_set():
            processed_job, processed_report = self.run_iteration()
            if not processed_job and not processed_report:
                self._stop_event.wait(timeout=self.config.poll_seconds)

        _log_event(logging.INFO, "worker_stopped", worker_id=self.config.worker_id)
        return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    config = WorkerConfig.from_env()
    settings = get_settings()
    ingestion_worker, factory = build_default_worker()
    ingestion_worker.worker_id = config.worker_id
    ingestion_worker.lease_seconds = config.lease_seconds

    runner = UnifiedWorkerRunner(
        ingestion_worker=ingestion_worker,
        session_factory=factory,
        config=config,
    )
    signal.signal(signal.SIGTERM, runner.request_shutdown)
    signal.signal(signal.SIGINT, runner.request_shutdown)

    if settings.palate_env == "production":
        _log_event(
            logging.INFO,
            "worker_production_config",
            worker_id=config.worker_id,
            storage_backend=settings.palate_storage_backend,
        )
    return runner.run_forever()


if __name__ == "__main__":
    raise SystemExit(main())
