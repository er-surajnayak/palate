"""Unauthenticated public conversational AI endpoints for anonymous customer sessions."""

from __future__ import annotations

from datetime import datetime
import json
from typing import Iterator, Literal
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_db_session
from backend.app.db.models import ConversationSession, EmbeddingSyncJob, Menu, MenuRevision, Restaurant
from backend.app.services.subscriptions import enforce_public_restaurant_entitlement
from backend.app.schemas.menu import RestaurantMenu
from backend.app.services.intelligence.embedding_sync import (
    enqueue_embedding_sync_job,
    run_embedding_sync_background,
)
from backend.app.services.intelligence.provider import (
    IntelligenceProvider,
    ProviderUnavailableError,
    resolve_intelligence_provider,
)
from backend.app.services.intelligence.schemas import ConversationalTurnResponse, DiningPreferences
from backend.app.services.intelligence.service import (
    ConversationalIntelligenceService,
    SessionExpiredError,
    SessionNotFoundError,
)

router = APIRouter(prefix="/public/restaurants", tags=["conversations"])


class CreateConversationRequest(BaseModel):
    menu_id: uuid.UUID | None = None
    table_number: str | None = Field(default=None, max_length=32)


class ConversationSessionResponse(BaseModel):
    session_token: str
    restaurant_id: uuid.UUID
    menu_id: uuid.UUID
    published_revision_number: int | None = None
    table_number: str | None = None
    status: str
    preferences: DiningPreferences
    messages: list[dict] = Field(default_factory=list)
    created_at: datetime
    expires_at: datetime


class SendConversationMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=600)
    client_request_id: str | None = Field(default=None, max_length=64)


_NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate",
    "Pragma": "no-cache",
    "Referrer-Policy": "no-referrer",
}


def _apply_no_store_headers(response: Response) -> None:
    for key, value in _NO_STORE_HEADERS.items():
        response.headers[key] = value


def _get_provider(request: Request) -> IntelligenceProvider | None:
    return resolve_intelligence_provider(request)


def _enforce_chat_rate_limit(request: Request, session_token: str | None = None) -> None:
    limiter = getattr(request.app.state, "chat_rate_limiter", None)
    if limiter is None:
        return
    client_ip = request.client.host if request.client else "unknown"
    try:
        limiter.check(f"chat:ip:{client_ip}")
        if session_token:
            limiter.check(f"chat:sess:{session_token}")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc


def _enforce_ask_palate_entitlement(
    session: Session,
    request: Request,
    slug: str,
) -> None:
    restaurant = session.scalar(select(Restaurant).where(Restaurant.slug == slug))
    if restaurant is None:
        return
    enforce_public_restaurant_entitlement(
        session, request, restaurant, "ask_palate_ai_concierge"
    )


@router.post("/{slug}/conversations", response_model=ConversationSessionResponse, status_code=status.HTTP_201_CREATED)
def create_conversation_session(
    slug: str,
    request: Request,
    response: Response,
    body: CreateConversationRequest | None = None,
    session: Session = Depends(get_db_session, scope="function"),
):
    _enforce_chat_rate_limit(request)
    _apply_no_store_headers(response)
    _enforce_ask_palate_entitlement(session, request, slug)
    svc = ConversationalIntelligenceService(session)
    req = body or CreateConversationRequest()
    try:
        conv = svc.create_session(slug=slug, menu_id=req.menu_id, table_number=req.table_number)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ConversationSessionResponse(
        session_token=conv.session_token,
        restaurant_id=conv.restaurant_id,
        menu_id=conv.menu_id,
        published_revision_number=conv.published_revision_number,
        table_number=conv.table_number,
        status=conv.status,
        preferences=DiningPreferences.model_validate(conv.preferences or {}),
        messages=list(conv.messages or []),
        created_at=conv.created_at,
        expires_at=conv.expires_at,
    )


def _require_header_token(x_palate_session_token: str | None) -> str:
    if not x_palate_session_token or not x_palate_session_token.strip():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-Palate-Session-Token header.")
    return x_palate_session_token.strip()


@router.get("/{slug}/conversations/session", response_model=ConversationSessionResponse)
def get_conversation_session_by_header(
    slug: str,
    request: Request,
    response: Response,
    x_palate_session_token: str | None = Header(default=None),
    session: Session = Depends(get_db_session, scope="function"),
):
    return get_conversation_session(
        slug=slug,
        session_token=_require_header_token(x_palate_session_token),
        request=request,
        response=response,
        session=session,
    )


def _schedule_lazy_embedding_recovery(
    *,
    session: Session,
    session_token: str,
    request: Request,
    background_tasks: BackgroundTasks | None,
) -> None:
    if background_tasks is None:
        return
    settings = getattr(request.app.state, "settings", None)
    session_factory = getattr(request.app.state, "session_factory", None)
    if settings is None or session_factory is None or not getattr(settings, "gemini_api_key", ""):
        return
    conv = session.scalar(
        select(ConversationSession).where(ConversationSession.session_token == session_token)
    )
    if conv is None:
        return
    menu_row = session.get(Menu, conv.menu_id)
    if menu_row is None or menu_row.current_published_revision_id is None:
        return
    active_job = session.scalar(
        select(EmbeddingSyncJob).where(
            EmbeddingSyncJob.menu_id == menu_row.id,
            EmbeddingSyncJob.revision_id == menu_row.current_published_revision_id,
            EmbeddingSyncJob.status.in_(["queued", "running"]),
        )
    )
    if active_job is not None:
        if active_job.status == "queued":
            background_tasks.add_task(run_embedding_sync_background, session_factory, active_job.id, settings)
        return
    rev = session.get(MenuRevision, menu_row.current_published_revision_id)
    if rev is None:
        return
    job, _ = enqueue_embedding_sync_job(
        session,
        restaurant_id=menu_row.restaurant_id,
        menu_id=menu_row.id,
        revision_id=rev.id,
        revision_number=rev.revision_number,
        menu=RestaurantMenu.model_validate(rev.snapshot),
    )
    if job is not None and job.status == "queued":
        background_tasks.add_task(run_embedding_sync_background, session_factory, job.id, settings)


@router.post("/{slug}/conversations/messages", response_model=ConversationalTurnResponse)
def send_conversation_message_by_header(
    slug: str,
    body: SendConversationMessageRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    x_palate_session_token: str | None = Header(default=None),
    session: Session = Depends(get_db_session, scope="function"),
):
    return send_conversation_message(
        slug=slug,
        session_token=_require_header_token(x_palate_session_token),
        body=body,
        request=request,
        response=response,
        background_tasks=background_tasks,
        session=session,
    )


@router.post("/{slug}/conversations/messages/stream")
def stream_conversation_message_by_header(
    slug: str,
    body: SendConversationMessageRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    x_palate_session_token: str | None = Header(default=None),
    session: Session = Depends(get_db_session, scope="function"),
):
    return stream_conversation_message(
        slug=slug,
        session_token=_require_header_token(x_palate_session_token),
        body=body,
        request=request,
        background_tasks=background_tasks,
        session=session,
    )


@router.delete("/{slug}/conversations/session", response_model=ConversationSessionResponse)
def reset_or_end_conversation_by_header(
    slug: str,
    request: Request,
    response: Response,
    end: bool = Query(default=False),
    x_palate_session_token: str | None = Header(default=None),
    session: Session = Depends(get_db_session, scope="function"),
):
    return reset_or_end_conversation(
        slug=slug,
        session_token=_require_header_token(x_palate_session_token),
        request=request,
        response=response,
        end=end,
        session=session,
    )


class ConversationInteractionEventRequest(BaseModel):
    event_type: Literal["recommendation_click", "shortlist_add"]
    item_id: str = Field(..., min_length=1, max_length=128)


@router.post("/{slug}/conversations/events", status_code=status.HTTP_202_ACCEPTED)
def record_conversation_interaction_event(
    slug: str,
    body: ConversationInteractionEventRequest,
    request: Request,
    response: Response,
    x_palate_session_token: str | None = Header(default=None),
    session: Session = Depends(get_db_session, scope="function"),
):
    _enforce_chat_rate_limit(request, x_palate_session_token)
    _apply_no_store_headers(response)
    token = _require_header_token(x_palate_session_token)
    svc = ConversationalIntelligenceService(session)
    try:
        conv = svc.get_session(slug=slug, session_token=token)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc

    from backend.app.services.analytics.ai_telemetry import record_ai_event

    record_ai_event(
        session,
        restaurant_id=conv.restaurant_id,
        menu_id=conv.menu_id,
        session_id=conv.id,
        event_type=body.event_type,
        accepted_item_id=body.item_id,
    )
    return {"status": "recorded"}


@router.get("/{slug}/conversations/{session_token}", response_model=ConversationSessionResponse)
def get_conversation_session(
    slug: str,
    session_token: str,
    request: Request,
    response: Response,
    session: Session = Depends(get_db_session, scope="function"),
):
    _enforce_chat_rate_limit(request, session_token)
    _apply_no_store_headers(response)
    svc = ConversationalIntelligenceService(session)
    try:
        conv = svc.get_session(slug=slug, session_token=session_token)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    return ConversationSessionResponse(
        session_token=conv.session_token,
        restaurant_id=conv.restaurant_id,
        menu_id=conv.menu_id,
        published_revision_number=conv.published_revision_number,
        table_number=conv.table_number,
        status=conv.status,
        preferences=DiningPreferences.model_validate(conv.preferences or {}),
        messages=list(conv.messages or []),
        created_at=conv.created_at,
        expires_at=conv.expires_at,
    )


@router.post("/{slug}/conversations/{session_token}/messages", response_model=ConversationalTurnResponse)
def send_conversation_message(
    slug: str,
    session_token: str,
    body: SendConversationMessageRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_db_session, scope="function"),
):
    _enforce_chat_rate_limit(request, session_token)
    _apply_no_store_headers(response)
    _enforce_ask_palate_entitlement(session, request, slug)
    provider = _get_provider(request)
    svc = ConversationalIntelligenceService(session, provider=provider)
    arch = request.app.state.settings.palate_ai_architecture
    try:
        result = svc.send_message(
            slug=slug,
            session_token=session_token,
            message_text=body.message,
            architecture=arch,
            client_request_id=body.client_request_id,
        )
        _schedule_lazy_embedding_recovery(
            session=session,
            session_token=session_token,
            request=request,
            background_tasks=background_tasks,
        )
        return result
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    except ProviderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The dining assistant is temporarily unavailable. Retry shortly or browse the menu directly.",
        ) from exc


@router.post("/{slug}/conversations/{session_token}/messages/stream")
def stream_conversation_message(
    slug: str,
    session_token: str,
    body: SendConversationMessageRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_db_session, scope="function"),
):
    """SSE stream emitting ONLY deterministically validated recommendations (never raw LLM tokens)."""
    _enforce_chat_rate_limit(request, session_token)
    _enforce_ask_palate_entitlement(session, request, slug)
    provider = _get_provider(request)
    svc = ConversationalIntelligenceService(session, provider=provider)
    arch = request.app.state.settings.palate_ai_architecture
    try:
        result = svc.send_message(
            slug=slug,
            session_token=session_token,
            message_text=body.message,
            architecture=arch,
            client_request_id=body.client_request_id,
        )
        _schedule_lazy_embedding_recovery(
            session=session,
            session_token=session_token,
            request=request,
            background_tasks=background_tasks,
        )
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    except ProviderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The dining assistant is temporarily unavailable. Retry shortly or browse the menu directly.",
        ) from exc

    def _event_stream() -> Iterator[str]:
        yield f"event: status\ndata: {json.dumps({'stage': 'validated'})}\n\n"
        yield f"event: validated_response\ndata: {result.model_dump_json()}\n\n"
        yield f"event: done\ndata: {json.dumps({'status': result.status})}\n\n"

    return StreamingResponse(_event_stream(), media_type="text/event-stream", headers=_NO_STORE_HEADERS)


@router.delete("/{slug}/conversations/{session_token}", response_model=ConversationSessionResponse)
def reset_or_end_conversation(
    slug: str,
    session_token: str,
    request: Request,
    response: Response,
    end: bool = Query(default=False),
    session: Session = Depends(get_db_session, scope="function"),
):
    _enforce_chat_rate_limit(request, session_token)
    _apply_no_store_headers(response)
    svc = ConversationalIntelligenceService(session)
    try:
        conv = svc.reset_or_end_session(slug=slug, session_token=session_token, end=end)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SessionExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    return ConversationSessionResponse(
        session_token=conv.session_token,
        restaurant_id=conv.restaurant_id,
        menu_id=conv.menu_id,
        published_revision_number=conv.published_revision_number,
        table_number=conv.table_number,
        status=conv.status,
        preferences=DiningPreferences.model_validate(conv.preferences or {}),
        messages=list(conv.messages or []),
        created_at=conv.created_at,
        expires_at=conv.expires_at,
    )
