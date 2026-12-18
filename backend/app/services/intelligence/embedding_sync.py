"""Durable PostgreSQL-backed embedding synchronization lifecycle with lease, dedup, and observability."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import time
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.db.models import EmbeddingSyncJob, Menu, MenuItemEmbedding, MenuRevision
from backend.app.schemas.menu import RestaurantMenu
from backend.app.services.intelligence.provider import (
    GeminiIntelligenceProvider,
    IntelligenceProvider,
    ProviderUnavailableError,
)
from backend.app.services.intelligence.retrieval import (
    compute_semantic_fingerprint,
    iter_active_items,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmbeddingCoverage:
    total_eligible: int
    valid_count: int
    missing_count: int
    stale_count: int
    obsolete_item_ids: list[str]
    missing_or_stale: list[tuple[str, str, str]]  # (item_id, semantic_text, content_fingerprint)


def compute_embedding_coverage(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    menu: RestaurantMenu,
    embedding_model: str = "gemini-embedding-001",
) -> EmbeddingCoverage:
    existing_rows = {
        row.item_id: row
        for row in session.scalars(
            select(MenuItemEmbedding).where(
                MenuItemEmbedding.restaurant_id == restaurant_id,
                MenuItemEmbedding.menu_id == menu_id,
                MenuItemEmbedding.embedding_model == embedding_model,
            )
        ).all()
    }

    active_items = list(iter_active_items(menu))
    active_ids = {item.item_id for item, _, _ in active_items}
    obsolete_ids = [iid for iid in existing_rows if iid not in active_ids]

    valid_count = 0
    missing_count = 0
    stale_count = 0
    missing_or_stale: list[tuple[str, str, str]] = []

    for item, cat_name, sub_name in active_items:
        text, fp = compute_semantic_fingerprint(item, cat_name, sub_name)
        row = existing_rows.get(item.item_id)
        if row is not None and row.content_fingerprint == fp and row.vector:
            valid_count += 1
        elif row is None or not row.vector:
            missing_count += 1
            missing_or_stale.append((item.item_id, text, fp))
        else:
            stale_count += 1
            missing_or_stale.append((item.item_id, text, fp))

    return EmbeddingCoverage(
        total_eligible=len(active_items),
        valid_count=valid_count,
        missing_count=missing_count,
        stale_count=stale_count,
        obsolete_item_ids=obsolete_ids,
        missing_or_stale=missing_or_stale,
    )


def enqueue_embedding_sync_job(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    revision_id: uuid.UUID,
    revision_number: int,
    menu: RestaurantMenu,
    embedding_model: str = "gemini-embedding-001",
) -> tuple[EmbeddingSyncJob | None, bool]:
    """Idempotently enqueue a durable embedding sync job if coverage is incomplete.

    Returns (job, created_new). Also prunes obsolete vectors and supersedes older queued jobs.
    """
    cov = compute_embedding_coverage(
        session,
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        menu=menu,
        embedding_model=embedding_model,
    )

    # Prune obsolete dish embeddings no longer in the published menu
    if cov.obsolete_item_ids:
        session.execute(
            delete(MenuItemEmbedding).where(
                MenuItemEmbedding.restaurant_id == restaurant_id,
                MenuItemEmbedding.menu_id == menu_id,
                MenuItemEmbedding.embedding_model == embedding_model,
                MenuItemEmbedding.item_id.in_(cov.obsolete_item_ids),
            )
        )

    # If 100% covered (e.g. price-only or availability-only change), no external sync needed
    if not cov.missing_or_stale:
        session.flush()
        return None, False

    # Supersede queued jobs for older revisions of this menu
    now = datetime.now(timezone.utc)
    older_queued = session.scalars(
        select(EmbeddingSyncJob).where(
            EmbeddingSyncJob.menu_id == menu_id,
            EmbeddingSyncJob.embedding_model == embedding_model,
            EmbeddingSyncJob.revision_id != revision_id,
            EmbeddingSyncJob.status == "queued",
        )
    ).all()
    for old_job in older_queued:
        old_job.status = "failed"
        old_job.last_error = "superseded_by_newer_revision"
        old_job.updated_at = now

    existing = session.scalar(
        select(EmbeddingSyncJob).where(
            EmbeddingSyncJob.menu_id == menu_id,
            EmbeddingSyncJob.revision_id == revision_id,
            EmbeddingSyncJob.embedding_model == embedding_model,
            EmbeddingSyncJob.status.in_(["queued", "running"]),
        )
    )
    if existing is not None:
        return existing, False

    job = EmbeddingSyncJob(
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        revision_id=revision_id,
        revision_number=revision_number,
        embedding_model=embedding_model,
        status="queued",
        total_items=cov.total_eligible,
        valid_items=cov.valid_count,
        synced_items=0,
        missing_items=cov.missing_count,
        stale_items=cov.stale_count,
        created_at=now,
        updated_at=now,
    )
    try:
        with session.begin_nested():
            session.add(job)
            session.flush()
        return job, True
    except IntegrityError:
        existing_after = session.scalar(
            select(EmbeddingSyncJob).where(
                EmbeddingSyncJob.menu_id == menu_id,
                EmbeddingSyncJob.revision_id == revision_id,
                EmbeddingSyncJob.embedding_model == embedding_model,
                EmbeddingSyncJob.status.in_(["queued", "running"]),
            )
        )
        return existing_after, False


def _is_permanent_config_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in (
            "not configured",
            "api_key_invalid",
            "invalid api key",
            "permission_denied",
            "unauthorized",
            "401",
            "403",
        )
    )


def process_embedding_sync_job(
    session: Session,
    *,
    job_id: uuid.UUID,
    provider: IntelligenceProvider | None,
    worker_id: str = "api-bg",
    batch_size: int = 50,
    lease_seconds: int = 90,
) -> EmbeddingSyncJob | None:
    """Claim and process a durable embedding sync job in bounded batches with stale-revision protection."""
    now = datetime.now(timezone.utc)
    job = session.scalar(
        select(EmbeddingSyncJob)
        .where(
            EmbeddingSyncJob.id == job_id,
            EmbeddingSyncJob.status.in_(["queued", "running"]),
        )
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    if job.next_retry_at and job.next_retry_at > now:
        return job
    if job.locked_until and job.locked_until > now and job.status == "running":
        return job

    job.status = "running"
    job.worker_id = worker_id
    job.locked_until = now + timedelta(seconds=lease_seconds)
    job.attempt_count += 1
    job.updated_at = now
    session.flush()

    menu_row = session.get(Menu, job.menu_id)
    if menu_row is None or menu_row.current_published_revision_id is None:
        job.status = "failed"
        job.last_error = "menu_not_published"
        job.locked_until = None
        session.flush()
        return job

    if menu_row.current_published_revision_id != job.revision_id:
        job.status = "failed"
        job.last_error = "stale_revision"
        job.locked_until = None
        session.flush()
        return job

    rev = session.get(MenuRevision, job.revision_id)
    if rev is None:
        job.status = "failed"
        job.last_error = "revision_missing"
        job.locked_until = None
        session.flush()
        return job

    snapshot = RestaurantMenu.model_validate(rev.snapshot)
    cov = compute_embedding_coverage(
        session,
        restaurant_id=job.restaurant_id,
        menu_id=job.menu_id,
        menu=snapshot,
        embedding_model=job.embedding_model,
    )

    if cov.obsolete_item_ids:
        session.execute(
            delete(MenuItemEmbedding).where(
                MenuItemEmbedding.restaurant_id == job.restaurant_id,
                MenuItemEmbedding.menu_id == job.menu_id,
                MenuItemEmbedding.embedding_model == job.embedding_model,
                MenuItemEmbedding.item_id.in_(cov.obsolete_item_ids),
            )
        )

    if not cov.missing_or_stale:
        job.status = "completed"
        job.total_items = cov.total_eligible
        job.valid_items = cov.valid_count
        job.missing_items = 0
        job.stale_items = 0
        job.locked_until = None
        job.completed_at = datetime.now(timezone.utc)
        job.updated_at = job.completed_at
        session.flush()
        return job

    if provider is None:
        job.status = "failed"
        job.last_error = "embedding_provider_unconfigured"
        job.locked_until = None
        session.flush()
        return job

    t0 = time.perf_counter()
    batch = cov.missing_or_stale[: max(1, batch_size)]
    try:
        vectors, _ = provider.embed_texts([text for _, text, _ in batch])
        if len(vectors) != len(batch) or not all(vectors):
            raise ProviderUnavailableError("Incomplete embedding batch returned by provider.")

        # Re-check published revision right before writing vectors to prevent stale overwrite
        session.refresh(menu_row)
        if menu_row.current_published_revision_id != job.revision_id:
            job.status = "failed"
            job.last_error = "stale_revision_during_sync"
            job.locked_until = None
            session.flush()
            return job

        existing_map = {
            row.item_id: row
            for row in session.scalars(
                select(MenuItemEmbedding).where(
                    MenuItemEmbedding.restaurant_id == job.restaurant_id,
                    MenuItemEmbedding.menu_id == job.menu_id,
                    MenuItemEmbedding.embedding_model == job.embedding_model,
                    MenuItemEmbedding.item_id.in_([iid for iid, _, _ in batch]),
                )
            ).all()
        }
        for (item_id, _, fp), vec in zip(batch, vectors):
            row = existing_map.get(item_id)
            if row is None:
                session.add(
                    MenuItemEmbedding(
                        restaurant_id=job.restaurant_id,
                        menu_id=job.menu_id,
                        item_id=item_id,
                        content_fingerprint=fp,
                        embedding_model=job.embedding_model,
                        vector=vec,
                    )
                )
            else:
                row.content_fingerprint = fp
                row.vector = vec

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        job.api_calls += 1
        job.synced_items += len(batch)
        job.latency_ms = elapsed_ms
        remaining = len(cov.missing_or_stale) - len(batch)
        job.total_items = cov.total_eligible
        job.valid_items = cov.valid_count + len(batch)
        job.missing_items = max(0, remaining)
        job.stale_items = 0
        job.locked_until = None
        job.last_error = None
        done_at = datetime.now(timezone.utc)
        job.updated_at = done_at
        if remaining <= 0:
            job.status = "completed"
            job.completed_at = done_at
        else:
            job.status = "queued"
            job.next_retry_at = done_at
        session.flush()
        return job
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        job.latency_ms = elapsed_ms
        job.locked_until = None
        job.last_error = f"{type(exc).__name__}: {str(exc)[:240]}"
        job.updated_at = datetime.now(timezone.utc)
        if _is_permanent_config_error(exc) or job.attempt_count >= job.max_attempts:
            job.status = "failed"
        else:
            backoff_sec = min(120, 15 * (2 ** (job.attempt_count - 1)))
            job.status = "queued"
            job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff_sec)
        session.flush()
        return job


def run_embedding_sync_background(session_factory, job_id: uuid.UUID, settings: Settings) -> None:
    """FastAPI BackgroundTasks entrypoint executing bounded embedding sync from durable DB job."""
    if session_factory is None or not settings.gemini_api_key:
        return
    try:
        provider = GeminiIntelligenceProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            cache_dir=settings.palate_cache_dir / "intelligence",
            max_retries=1,
        )
    except Exception:
        return

    for _ in range(6):  # Bounded batches per background invocation (up to 300 dishes)
        session = session_factory()
        try:
            job = process_embedding_sync_job(session, job_id=job_id, provider=provider, batch_size=50)
            session.commit()
            if job is None or job.status != "queued":
                break
        except Exception:
            session.rollback()
            logger.warning("Background embedding sync failed for job %s", job_id)
            break
        finally:
            session.close()


def get_embedding_observability(
    session: Session,
    *,
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    embedding_model: str = "gemini-embedding-001",
) -> dict:
    menu_row = session.scalar(
        select(Menu).where(Menu.id == menu_id, Menu.restaurant_id == restaurant_id)
    )
    total_eligible = 0
    valid_embeddings = 0
    missing_embeddings = 0
    stale_embeddings = 0
    if menu_row and menu_row.current_published_revision_id:
        rev = session.get(MenuRevision, menu_row.current_published_revision_id)
        if rev is not None:
            cov = compute_embedding_coverage(
                session,
                restaurant_id=restaurant_id,
                menu_id=menu_id,
                menu=RestaurantMenu.model_validate(rev.snapshot),
                embedding_model=embedding_model,
            )
            total_eligible = cov.total_eligible
            valid_embeddings = cov.valid_count
            missing_embeddings = cov.missing_count
            stale_embeddings = cov.stale_count

    pending_jobs = int(
        session.scalar(
            select(func.count(EmbeddingSyncJob.id)).where(
                EmbeddingSyncJob.restaurant_id == restaurant_id,
                EmbeddingSyncJob.menu_id == menu_id,
                EmbeddingSyncJob.status.in_(["queued", "running"]),
            )
        )
        or 0
    )
    failed_jobs = int(
        session.scalar(
            select(func.count(EmbeddingSyncJob.id)).where(
                EmbeddingSyncJob.restaurant_id == restaurant_id,
                EmbeddingSyncJob.menu_id == menu_id,
                EmbeddingSyncJob.status == "failed",
                EmbeddingSyncJob.last_error != "superseded_by_newer_revision",
            )
        )
        or 0
    )
    last_job = session.scalar(
        select(EmbeddingSyncJob)
        .where(
            EmbeddingSyncJob.restaurant_id == restaurant_id,
            EmbeddingSyncJob.menu_id == menu_id,
        )
        .order_by(EmbeddingSyncJob.created_at.desc())
        .limit(1)
    )
    last_synced = session.scalar(
        select(EmbeddingSyncJob.completed_at)
        .where(
            EmbeddingSyncJob.restaurant_id == restaurant_id,
            EmbeddingSyncJob.menu_id == menu_id,
            EmbeddingSyncJob.status == "completed",
        )
        .order_by(EmbeddingSyncJob.completed_at.desc())
        .limit(1)
    )
    sample_vec = session.scalar(
        select(MenuItemEmbedding.vector)
        .where(
            MenuItemEmbedding.restaurant_id == restaurant_id,
            MenuItemEmbedding.menu_id == menu_id,
            MenuItemEmbedding.embedding_model == embedding_model,
        )
        .limit(1)
    )
    return {
        "restaurant_id": restaurant_id,
        "menu_id": menu_id,
        "embedding_model": embedding_model,
        "dimensions": len(sample_vec) if isinstance(sample_vec, list) else 0,
        "total_eligible": total_eligible,
        "valid_embeddings": valid_embeddings,
        "missing_embeddings": missing_embeddings,
        "stale_embeddings": stale_embeddings,
        "pending_jobs": pending_jobs,
        "failed_jobs": failed_jobs,
        "last_synced_at": last_synced,
        "last_job_status": last_job.status if last_job else None,
        "last_error": last_job.last_error if last_job else None,
        "last_latency_ms": last_job.latency_ms if last_job else None,
    }
