"""Multipart menu upload and asynchronous ingestion job routes."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.rate_limit import rate_limit_ingestion
from backend.app.api.schemas import ColumnMappingResumeRequest, IngestionJobResponse
from backend.app.auth.dependencies import (
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_restaurant_role,
)
from backend.app.db.models import AuditLog, IngestionJob
from backend.app.schemas.updates import IngestionMode
from backend.app.services.persistence import MenuLifecycleService
from backend.app.services.subscriptions import EntitlementContext, require_entitlement
from backend.app.storage import ObjectStorage

router = APIRouter(
    prefix="/restaurants/{restaurant_id}/menus/{menu_id}/ingestion-jobs",
    tags=["ingestion"],
)


def _get_storage(request: Request) -> ObjectStorage:
    storage: ObjectStorage | None = getattr(request.app.state, "object_storage", None)
    if storage is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Object storage is not configured.",
        )
    return storage


def _to_job_response(job: IngestionJob) -> IngestionJobResponse:
    return IngestionJobResponse(
        id=job.id,
        restaurant_id=job.restaurant_id,
        menu_id=job.menu_id,
        mode=job.mode,
        status=job.status,
        source_filenames=job.source_filenames,
        extraction_metrics=job.extraction_metrics,
        validation_results=job.validation_results,
        warnings=job.warnings,
        error_message=job.error_message,
        attempt_count=job.attempt_count,
        resulting_revision_id=job.resulting_revision_id,
        resulting_change_set_id=job.resulting_change_set_id,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.post(
    "",
    response_model=IngestionJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit_ingestion)],
)
async def create_ingestion_job(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    request: Request,
    files: list[UploadFile] = File(...),
    mode: IngestionMode = Form(default=IngestionMode.CREATE_NEW),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ent: EntitlementContext = Depends(require_entitlement("menu_management", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    max_files = getattr(request.app.state.settings, "palate_max_upload_files", 20)
    if not files or len(files) > max_files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Provide between 1 and {max_files} menu files.",
        )

    svc = MenuLifecycleService(session)
    menu = svc.menus.get(restaurant_id=restaurant_id, menu_id=menu_id)
    if menu is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Menu not found.")

    if idempotency_key:
        existing = session.scalar(
            select(IngestionJob).where(
                IngestionJob.restaurant_id == restaurant_id,
                IngestionJob.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            return _to_job_response(existing)

    storage = _get_storage(request)
    stored_refs: list[str] = []
    source_names: list[str] = []
    try:
        for upload in files:
            raw = await upload.read()
            stored = storage.upload_bytes(
                restaurant_id=restaurant_id,
                filename=upload.filename or "upload",
                content=raw,
                content_type=upload.content_type,
            )
            stored_refs.append(stored.storage_key)
            source_names.append(stored.original_filename)
    except Exception:
        # Clean up any already-uploaded objects if a later file fails validation
        for key in stored_refs:
            try:
                storage.delete_object(restaurant_id, key)
            except Exception:
                pass
        raise

    job = IngestionJob(
        restaurant_id=restaurant_id,
        menu_id=menu_id,
        mode=mode.value,
        status="queued",
        source_filenames=source_names,
        storage_refs=stored_refs,
        idempotency_key=idempotency_key,
    )
    session.add(job)
    session.flush()

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            action="ingestion_job_queued",
            actor=access.user.email,
            details={"job_id": str(job.id), "mode": mode.value, "files": source_names},
        )
    )
    session.flush()
    return _to_job_response(job)


@router.get("", response_model=list[IngestionJobResponse])
def list_ingestion_jobs(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    jobs = session.scalars(
        select(IngestionJob)
        .where(IngestionJob.restaurant_id == restaurant_id, IngestionJob.menu_id == menu_id)
        .order_by(IngestionJob.created_at.desc())
        .limit(50)
    )
    return [_to_job_response(j) for j in jobs]


@router.get("/{job_id}", response_model=IngestionJobResponse)
def get_ingestion_job(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    job_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.STAFF)),
    session: Session = Depends(get_db_session),
):
    job = session.scalar(
        select(IngestionJob).where(
            IngestionJob.id == job_id,
            IngestionJob.restaurant_id == restaurant_id,
            IngestionJob.menu_id == menu_id,
        )
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ingestion job not found.")
    return _to_job_response(job)


@router.post("/{job_id}/resume", response_model=IngestionJobResponse)
def resume_with_mappings(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    job_id: uuid.UUID,
    body: ColumnMappingResumeRequest,
    ent: EntitlementContext = Depends(require_entitlement("menu_management", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    _ = ent
    job = session.scalar(
        select(IngestionJob)
        .where(
            IngestionJob.id == job_id,
            IngestionJob.restaurant_id == restaurant_id,
            IngestionJob.menu_id == menu_id,
        )
        .with_for_update()
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ingestion job not found.")
    if job.status != "needs_review":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Job '{job_id}' is in status '{job.status}', expected 'needs_review'.",
        )
    job.column_mappings = body.column_mappings
    job.status = "queued"
    job.attempt_count = 0
    session.flush()
    return _to_job_response(job)


@router.post("/{job_id}/cancel", response_model=IngestionJobResponse)
def cancel_ingestion_job(
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID,
    job_id: uuid.UUID,
    access: RestaurantAccessContext = Depends(require_restaurant_role(RestaurantRole.MANAGER)),
    session: Session = Depends(get_db_session),
):
    job = session.scalar(
        select(IngestionJob)
        .where(
            IngestionJob.id == job_id,
            IngestionJob.restaurant_id == restaurant_id,
            IngestionJob.menu_id == menu_id,
        )
        .with_for_update()
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ingestion job not found.")
    if job.status in {"completed", "failed", "cancelled"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel job in terminal status '{job.status}'.",
        )
    job.status = "cancelled"
    job.completed_at = datetime.now(timezone.utc)
    job.locked_until = None
    session.flush()
    return _to_job_response(job)
