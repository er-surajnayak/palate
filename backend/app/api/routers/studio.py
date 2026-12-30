"""Authenticated AI Menu Studio routes: sessions, structured proposals, approval, and multimodal ingestion."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.rate_limit import rate_limit_ingestion
from backend.app.auth.dependencies import (
    RestaurantAccessContext,
    RestaurantRole,
    get_db_session,
    require_restaurant_role,
)
from backend.app.db.models import (
    AuditLog,
    IngestionJob,
    Menu,
    MenuRevision,
    MenuStudioSession,
    Restaurant,
)
from backend.app.providers.gemini_client import GeminiMenuExtractor
from backend.app.schemas.menu import RestaurantMenu
from backend.app.schemas.updates import IngestionMode
from backend.app.services.intelligence.provider import (
    GeminiIntelligenceProvider,
    GroqIntelligenceProvider,
    IntelligenceProvider,
    ProviderUnavailableError,
)
from backend.app.services.studio import (
    StudioProposal,
    apply_studio_proposal,
    compile_and_preview_studio_plan,
    plan_studio_instruction,
)
from backend.app.services.subscriptions import EntitlementContext, require_entitlement
from backend.app.storage import ObjectStorage, StorageSecurityError
from backend.app.workers.ingestion_worker import IngestionJobWorker

router = APIRouter(prefix="/restaurants/{restaurant_id}/studio", tags=["studio"])


class StudioSessionCreateRequest(BaseModel):
    menu_id: uuid.UUID | None = None
    title: str = Field(default="Menu Studio Session", min_length=1, max_length=255)


class StudioMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    menu_id: uuid.UUID | None = None


class StudioSessionResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: uuid.UUID
    menu_id: uuid.UUID | None = None
    title: str
    messages: list[dict[str, Any]] = Field(default_factory=list)
    pending_proposal: StudioProposal | None = None
    status: str
    created_at: datetime
    updated_at: datetime


class StudioApplyResponse(BaseModel):
    applied: bool = True
    menu_id: uuid.UUID
    new_revision_number: int
    session: StudioSessionResponse


class StudioIngestResponse(BaseModel):
    job_id: uuid.UUID
    menu_id: uuid.UUID
    job_status: str
    items_extracted: int = 0
    requires_review: bool = False
    resulting_revision_id: uuid.UUID | None = None
    resulting_change_set_id: uuid.UUID | None = None
    warnings: list[str] = Field(default_factory=list)
    session: StudioSessionResponse


def _to_session_response(s: MenuStudioSession) -> StudioSessionResponse:
    prop = StudioProposal.model_validate(s.pending_proposal) if s.pending_proposal else None
    return StudioSessionResponse(
        id=s.id,
        restaurant_id=s.restaurant_id,
        menu_id=s.menu_id,
        title=s.title,
        messages=list(s.messages or []),
        pending_proposal=prop,
        status=s.status,
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


def _get_studio_provider(request: Request) -> IntelligenceProvider:
    injected = getattr(request.app.state, "studio_provider", None) or getattr(
        request.app.state, "intelligence_provider", None
    )
    if injected is not None:
        return injected
    cfg = request.app.state.settings
    try:
        if cfg.groq_api_key:
            return GroqIntelligenceProvider(
                api_key=cfg.groq_api_key,
                model_name=cfg.groq_model_name,
                max_retries=min(cfg.palate_max_retries, 3),
                gemini_api_key=cfg.gemini_api_key,
            )
        return GeminiIntelligenceProvider(
            api_key=cfg.gemini_api_key,
            model_name=cfg.gemini_model,
            cache_dir=cfg.palate_cache_dir / "intelligence",
            max_retries=min(cfg.palate_max_retries, 3),
        )
    except ProviderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Studio provider is unavailable. Check GROQ_API_KEY or GEMINI_API_KEY.",
        ) from exc


def _get_session_row(
    session: Session,
    restaurant_id: uuid.UUID,
    session_id: uuid.UUID,
    user_id: uuid.UUID,
) -> MenuStudioSession:
    row = session.scalar(
        select(MenuStudioSession).where(
            MenuStudioSession.id == session_id,
            MenuStudioSession.restaurant_id == restaurant_id,
            MenuStudioSession.user_id == user_id,
            MenuStudioSession.status == "active",
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Studio session not found.")
    return row


def _load_menu_snapshot(
    session: Session,
    restaurant_id: uuid.UUID,
    menu_id: uuid.UUID | None,
) -> tuple[Menu | None, RestaurantMenu | None]:
    if menu_id is None:
        menu = session.scalar(
            select(Menu)
            .where(Menu.restaurant_id == restaurant_id, Menu.status == "active")
            .order_by(Menu.created_at.asc())
            .limit(1)
        )
    else:
        menu = session.scalar(
            select(Menu).where(Menu.id == menu_id, Menu.restaurant_id == restaurant_id)
        )
    if menu is None:
        return None, None
    rev_id = menu.current_draft_revision_id or menu.current_published_revision_id
    if rev_id is None:
        return menu, None
    rev = session.get(MenuRevision, rev_id)
    return menu, RestaurantMenu.model_validate(rev.snapshot) if rev else None


@router.get("/sessions", response_model=list[StudioSessionResponse])
def list_studio_sessions(
    restaurant_id: uuid.UUID,
    ent: EntitlementContext = Depends(require_entitlement("ai_menu_studio_voice", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=True)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    rows = session.scalars(
        select(MenuStudioSession)
        .where(
            MenuStudioSession.restaurant_id == restaurant_id,
            MenuStudioSession.user_id == access.user.user_id,
            MenuStudioSession.status == "active",
        )
        .order_by(MenuStudioSession.updated_at.desc())
        .limit(20)
    ).all()
    return [_to_session_response(r) for r in rows]


@router.post("/sessions", response_model=StudioSessionResponse, status_code=status.HTTP_201_CREATED)
def create_studio_session(
    restaurant_id: uuid.UUID,
    body: StudioSessionCreateRequest,
    ent: EntitlementContext = Depends(require_entitlement("ai_menu_studio_voice", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    menu, _ = _load_menu_snapshot(session, restaurant_id, body.menu_id)
    row = MenuStudioSession(
        restaurant_id=restaurant_id,
        menu_id=menu.id if menu else body.menu_id,
        user_id=access.user.user_id,
        title=body.title,
        messages=[],
    )
    session.add(row)
    session.flush()
    return _to_session_response(row)


@router.get("/sessions/{session_id}", response_model=StudioSessionResponse)
def get_studio_session(
    restaurant_id: uuid.UUID,
    session_id: uuid.UUID,
    ent: EntitlementContext = Depends(require_entitlement("ai_menu_studio_voice", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=True)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    row = _get_session_row(session, restaurant_id, session_id, access.user.user_id)
    return _to_session_response(row)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_studio_session(
    restaurant_id: uuid.UUID,
    session_id: uuid.UUID,
    ent: EntitlementContext = Depends(require_entitlement("ai_menu_studio_voice", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    row = _get_session_row(session, restaurant_id, session_id, access.user.user_id)
    row.status = "archived"
    row.pending_proposal = None
    session.flush()


@router.post("/sessions/{session_id}/messages", response_model=StudioSessionResponse)
def send_studio_message(
    restaurant_id: uuid.UUID,
    session_id: uuid.UUID,
    body: StudioMessageRequest,
    request: Request,
    ent: EntitlementContext = Depends(require_entitlement("ai_menu_studio_voice", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    row = _get_session_row(session, restaurant_id, session_id, access.user.user_id)
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    target_menu_id = body.menu_id or row.menu_id
    menu, current_snap = _load_menu_snapshot(session, restaurant_id, target_menu_id)
    if menu is not None and row.menu_id is None:
        row.menu_id = menu.id

    provider = _get_studio_provider(request)
    msgs = list(row.messages or [])
    now_iso = datetime.now(timezone.utc).isoformat()
    msgs.append({"role": "user", "text": body.message.strip(), "created_at": now_iso})
    if len(msgs) == 1 and row.title == "Menu Studio Session":
        row.title = body.message.strip()[:80]

    try:
        plan = plan_studio_instruction(
            instruction=body.message.strip(),
            menu=current_snap,
            provider=provider,
            history=msgs[:-1],
        )
    except ProviderUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    proposal, msg_or_clarification = compile_and_preview_studio_plan(
        plan=plan,
        current_menu=current_snap,
        restaurant_id=str(restaurant_id),
        restaurant_name=restaurant.name,
        currency=restaurant.currency,
    )

    if proposal is not None:
        row.pending_proposal = proposal.model_dump(mode="json")
        assistant_text = f"{proposal.summary}\n\nReview the {len(proposal.diffs)} proposed change(s) below and click Approve & Apply when ready."
    else:
        row.pending_proposal = None
        assistant_text = msg_or_clarification or plan.assistant_message

    msgs.append(
        {
            "role": "assistant",
            "text": assistant_text,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "proposal_id": proposal.proposal_id if proposal else None,
        }
    )
    row.messages = msgs
    row.updated_at = datetime.now(timezone.utc)
    session.flush()
    return _to_session_response(row)


@router.post("/sessions/{session_id}/proposals/{proposal_id}/apply", response_model=StudioApplyResponse)
def apply_studio_session_proposal(
    restaurant_id: uuid.UUID,
    session_id: uuid.UUID,
    proposal_id: str,
    ent: EntitlementContext = Depends(require_entitlement("ai_menu_studio_voice", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    row = _get_session_row(session, restaurant_id, session_id, access.user.user_id)
    if not row.pending_proposal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No pending proposal to apply.")
    proposal = StudioProposal.model_validate(row.pending_proposal)
    if proposal.proposal_id != proposal_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proposal ID mismatch.")

    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    menu_id, new_rev_num = apply_studio_proposal(
        session,
        restaurant_id=restaurant_id,
        restaurant_name=restaurant.name,
        currency=restaurant.currency,
        menu_id=row.menu_id,
        proposal=proposal,
        actor=access.user.email,
    )
    proposal.status = "applied"
    row.menu_id = menu_id
    row.pending_proposal = None
    msgs = list(row.messages or [])
    msgs.append(
        {
            "role": "system",
            "text": f"Applied {len(proposal.diffs)} change(s) to draft Revision #{new_rev_num}.",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    row.messages = msgs
    row.updated_at = datetime.now(timezone.utc)

    session.add(
        AuditLog(
            restaurant_id=restaurant_id,
            menu_id=menu_id,
            action="studio_proposal_applied",
            actor=access.user.email,
            details={"proposal_id": proposal_id, "revision_number": new_rev_num, "diff_count": len(proposal.diffs)},
        )
    )
    session.flush()
    return StudioApplyResponse(
        applied=True,
        menu_id=menu_id,
        new_revision_number=new_rev_num,
        session=_to_session_response(row),
    )


@router.post("/sessions/{session_id}/proposals/{proposal_id}/reject", response_model=StudioSessionResponse)
def reject_studio_session_proposal(
    restaurant_id: uuid.UUID,
    session_id: uuid.UUID,
    proposal_id: str,
    ent: EntitlementContext = Depends(require_entitlement("ai_menu_studio_voice", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    access = ent.access
    row = _get_session_row(session, restaurant_id, session_id, access.user.user_id)
    if not row.pending_proposal or row.pending_proposal.get("proposal_id") != proposal_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending proposal not found.")

    row.pending_proposal = None
    msgs = list(row.messages or [])
    msgs.append(
        {
            "role": "system",
            "text": "Proposal rejected. Menu draft was left unchanged.",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    row.messages = msgs
    row.updated_at = datetime.now(timezone.utc)
    session.flush()
    return _to_session_response(row)


@router.post("/sessions/{session_id}/ingest", response_model=StudioIngestResponse)
async def ingest_files_via_studio(
    restaurant_id: uuid.UUID,
    session_id: uuid.UUID,
    request: Request,
    files: list[UploadFile] = File(...),
    mode: Literal["create_new", "merge_update", "full_replacement"] = Form(default="merge_update"),
    instruction: str | None = Form(default=None),
    _: None = Depends(rate_limit_ingestion),
    ent: EntitlementContext = Depends(require_entitlement("ai_menu_studio_voice", minimum_role=RestaurantRole.MANAGER, allow_read_only_on_expired=False)),
    session: Session = Depends(get_db_session),
):
    """Upload menu photos, PDFs, CSV, or Excel directly inside AI Menu Studio."""
    access = ent.access
    row = _get_session_row(session, restaurant_id, session_id, access.user.user_id)
    restaurant = session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    storage: ObjectStorage | None = getattr(request.app.state, "object_storage", None)
    if storage is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Object storage unavailable.")

    menu, _ = _load_menu_snapshot(session, restaurant_id, row.menu_id)
    if menu is None:
        menu = Menu(restaurant_id=restaurant_id, name="Main Menu")
        session.add(menu)
        session.flush()
    row.menu_id = menu.id

    has_existing_draft = menu.current_draft_revision_id is not None
    effective_mode = mode if has_existing_draft else IngestionMode.CREATE_NEW.value

    refs: list[str] = []
    filenames: list[str] = []
    has_vision_files = False
    for f in files:
        fname = f.filename or "upload.bin"
        ext = Path(fname).suffix.lower()
        if ext in {".jpg", ".jpeg", ".png", ".webp", ".pdf"}:
            has_vision_files = True
        content = await f.read()
        try:
            stored = storage.upload_bytes(
                restaurant_id=restaurant_id,
                filename=fname,
                content=content,
                content_type=f.content_type,
            )
        except StorageSecurityError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        filenames.append(stored.original_filename)
        refs.append(stored.storage_key)

    job = IngestionJob(
        restaurant_id=restaurant_id,
        menu_id=menu.id,
        mode=effective_mode,
        status="queued",
        source_filenames=filenames,
        storage_refs=refs,
    )
    session.add(job)
    session.flush()

    cfg = request.app.state.settings
    # Process immediately in-request for deterministic files or when Gemini vision key is configured
    can_run_inline = (not has_vision_files) or bool(cfg.gemini_api_key)
    if can_run_inline:
        extractor = (
            GeminiMenuExtractor(api_key=cfg.gemini_api_key, model_name=cfg.gemini_model)
            if (has_vision_files and cfg.gemini_api_key)
            else None
        )
        worker = IngestionJobWorker(storage=storage, extractor=extractor)
        job = worker.process_job(session, job)

    items_extracted = int((job.extraction_metrics or {}).get("total_items") or 0)
    needs_review = job.status == "needs_review"
    msgs = list(row.messages or [])
    if instruction:
        msgs.append({"role": "user", "text": f"[Uploaded {', '.join(filenames)}] {instruction}", "created_at": datetime.now(timezone.utc).isoformat()})
    else:
        msgs.append({"role": "user", "text": f"[Uploaded {', '.join(filenames)}]", "created_at": datetime.now(timezone.utc).isoformat()})

    if job.status == "completed":
        if job.resulting_change_set_id:
            reply = f"Extracted {items_extracted} item(s) from {', '.join(filenames)} and created a Change Set for review in Change Review."
        else:
            reply = f"Extracted {items_extracted} item(s) from {', '.join(filenames)} into your Menu Draft. Open Menu Editor or Publish & History to review."
    elif needs_review:
        reply = f"Uploaded {', '.join(filenames)}, but column mapping needs confirmation in Import Menu."
    elif job.status == "failed":
        reply = f"Ingestion of {', '.join(filenames)} failed: {job.error_message or 'Unknown error'}."
    else:
        reply = f"Queued {', '.join(filenames)} for processing (Job {job.id})."

    msgs.append({"role": "assistant", "text": reply, "created_at": datetime.now(timezone.utc).isoformat()})
    row.messages = msgs
    row.updated_at = datetime.now(timezone.utc)
    session.flush()

    return StudioIngestResponse(
        job_id=job.id,
        menu_id=menu.id,
        job_status=job.status,
        items_extracted=items_extracted,
        requires_review=needs_review,
        resulting_revision_id=job.resulting_revision_id,
        resulting_change_set_id=job.resulting_change_set_id,
        warnings=list(job.warnings or []),
        session=_to_session_response(row),
    )
