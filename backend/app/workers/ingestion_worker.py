"""Lightweight PostgreSQL-backed asynchronous ingestion job worker (no Redis/Celery)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import tempfile
import time
import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import get_settings
from backend.app.db.models import IngestionJob, Restaurant
from backend.app.db.session import create_db_engine, create_session_factory, session_scope
from backend.app.providers.gemini_client import GeminiMenuExtractor, MenuExtractorProvider
from backend.app.schemas.menu import RestaurantMenu
from backend.app.schemas.updates import IngestionMode
from backend.app.services.ingestion.cache import ExtractionCache
from backend.app.services.ingestion.comparator import compare_menus
from backend.app.services.ingestion.universal_ingestor import UniversalMenuIngestor
from backend.app.services.persistence import MenuLifecycleService
from backend.app.storage import LocalObjectStorage, ObjectStorage, SupabaseObjectStorage

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class IngestionJobWorker:
    """Claims queued or stale-leased ingestion jobs atomically via FOR UPDATE SKIP LOCKED."""

    def __init__(
        self,
        *,
        storage: ObjectStorage,
        extractor: MenuExtractorProvider | None = None,
        cache: ExtractionCache | None = None,
        worker_id: str | None = None,
        lease_seconds: int = 120,
    ) -> None:
        self.storage = storage
        self.extractor = extractor
        self.cache = cache
        self.worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        self.lease_seconds = lease_seconds
        self.ingestor = UniversalMenuIngestor(extractor=extractor, cache=cache)

    def claim_next_job(self, session: Session) -> IngestionJob | None:
        """Atomically claim one queued job or recover a stale-leased processing job."""
        now = _utcnow()

        # Fail any processing jobs whose lease expired and exhausted max_attempts
        expired_stmt = (
            select(IngestionJob)
            .where(
                IngestionJob.status == "processing",
                IngestionJob.locked_until < now,
                IngestionJob.attempt_count >= IngestionJob.max_attempts,
            )
            .with_for_update(skip_locked=True)
        )
        for expired in session.scalars(expired_stmt):
            expired.status = "failed"
            expired.error_message = "Worker lease expired after max attempts."
            expired.completed_at = now
            expired.locked_until = None

        claim_stmt = (
            select(IngestionJob)
            .where(
                or_(
                    IngestionJob.status == "queued",
                    and_(
                        IngestionJob.status == "processing",
                        IngestionJob.locked_until < now,
                        IngestionJob.attempt_count < IngestionJob.max_attempts,
                    ),
                )
            )
            .order_by(IngestionJob.created_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        job = session.scalar(claim_stmt)
        if job is None:
            return None

        job.status = "processing"
        job.worker_id = self.worker_id
        job.attempt_count += 1
        job.heartbeat_at = now
        job.locked_until = now + timedelta(seconds=self.lease_seconds)
        session.flush()
        return job

    def process_job(self, session: Session, job: IngestionJob) -> IngestionJob:
        """Execute ingestion for a claimed job, updating status, draft/changeset, and metrics."""
        now = _utcnow()
        restaurant = session.get(Restaurant, job.restaurant_id)
        if restaurant is None:
            job.status = "failed"
            job.error_message = f"Restaurant '{job.restaurant_id}' not found."
            job.completed_at = now
            job.locked_until = None
            return job

        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_root = Path(tmp_dir)
                local_paths: list[Path] = []
                for idx, storage_key in enumerate(job.storage_refs):
                    raw_bytes = self.storage.download_bytes(job.restaurant_id, storage_key)
                    orig_name = (
                        job.source_filenames[idx]
                        if idx < len(job.source_filenames)
                        else Path(storage_key).name
                    )
                    local_file = tmp_root / f"{idx}_{Path(orig_name).name}"
                    local_file.write_bytes(raw_bytes)
                    local_paths.append(local_file)

                mode = IngestionMode(job.mode)
                result = self.ingestor.ingest(
                    restaurant_id=str(job.restaurant_id),
                    restaurant_name=restaurant.name,
                    file_paths=local_paths,
                    mode=mode,
                    default_currency=restaurant.currency,
                    column_mappings=job.column_mappings or None,
                )

                job.extraction_metrics = result.report.model_dump(mode="json")
                job.warnings = result.warnings

                if result.mapping_previews and any(p.requires_confirmation for p in result.mapping_previews):
                    job.status = "needs_review"
                    job.validation_results = {
                        "mapping_previews": [p.model_dump(mode="json") for p in result.mapping_previews],
                        "rejected_files": result.rejected_files,
                    }
                    job.locked_until = None
                    job.heartbeat_at = _utcnow()
                    session.flush()
                    return job

                job.validation_results = {
                    "rejected_files": result.rejected_files,
                    "ambiguities_count": len(result.draft_menu.ambiguities),
                }

                svc = MenuLifecycleService(session)
                if job.menu_id is not None:
                    menu = svc.menus.get(restaurant_id=job.restaurant_id, menu_id=job.menu_id)
                    if menu is None:
                        raise LookupError(f"Menu '{job.menu_id}' not found.")

                    if mode == IngestionMode.CREATE_NEW or menu.current_draft_revision_id is None:
                        rev = svc.persist_draft_revision(
                            restaurant_id=job.restaurant_id,
                            menu_id=menu.id,
                            menu_snapshot=result.draft_menu,
                            change_reason=f"Async ingestion job {job.id}",
                            actor=self.worker_id,
                        )
                        job.resulting_revision_id = rev.id
                    else:
                        draft_rev = svc.revisions.get_by_id(
                            restaurant_id=job.restaurant_id,
                            menu_id=menu.id,
                            revision_id=menu.current_draft_revision_id,
                        )
                        existing_menu = RestaurantMenu.model_validate(draft_rev.snapshot)
                        cs = compare_menus(existing_menu, result.draft_menu, mode=mode)
                        cs_rec = svc.persist_change_set(
                            restaurant_id=job.restaurant_id,
                            menu_id=menu.id,
                            change_set=cs,
                            idempotency_key=f"job-{job.id}",
                        )
                        job.resulting_change_set_id = cs_rec.id

                job.status = "completed"
                job.completed_at = _utcnow()
                job.locked_until = None
                job.heartbeat_at = _utcnow()
                session.flush()
                return job

        except Exception as exc:
            logger.exception("Ingestion job %s failed", job.id)
            job.error_message = str(exc)
            if job.attempt_count >= job.max_attempts:
                job.status = "failed"
                job.completed_at = _utcnow()
                job.locked_until = None
            else:
                # Requeue with short backoff via locked_until
                job.status = "queued"
                job.locked_until = None
            session.flush()
            return job

    def run_once(self, session: Session) -> IngestionJob | None:
        """Claim and process at most one job. Returns the processed job or None."""
        job = self.claim_next_job(session)
        if job is None:
            return None
        return self.process_job(session, job)


def build_default_worker() -> tuple[IngestionJobWorker, sessionmaker[Session]]:
    settings = get_settings()
    engine = create_db_engine(settings)
    factory = create_session_factory(engine)

    if settings.palate_storage_backend == "supabase":
        storage: ObjectStorage = SupabaseObjectStorage(
            supabase_url=settings.supabase_url,
            service_role_key=settings.supabase_service_role_key,
            bucket=settings.supabase_storage_bucket,
            max_size_mb=settings.palate_max_file_size_mb,
        )
    else:
        storage = LocalObjectStorage(
            root_dir=settings.palate_local_storage_dir,
            max_size_mb=settings.palate_max_file_size_mb,
        )

    extractor = (
        GeminiMenuExtractor(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            max_retries=settings.palate_max_retries,
        )
        if settings.gemini_api_key
        else None
    )
    cache = ExtractionCache(settings.palate_cache_dir)
    worker = IngestionJobWorker(storage=storage, extractor=extractor, cache=cache)
    return worker, factory


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    worker, factory = build_default_worker()
    logger.info("Starting Palate ingestion worker (%s)...", worker.worker_id)
    while True:
        with session_scope(factory) as session:
            processed = worker.run_once(session)
        if processed is None:
            time.sleep(2.0)


if __name__ == "__main__":
    raise SystemExit(main())
