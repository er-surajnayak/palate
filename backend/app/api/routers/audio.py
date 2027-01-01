"""Speech-to-text dictation endpoints (zero raw audio retention).

Two auth contracts share one Whisper pipeline:

- Owner/staff: ``POST /audio/transcribe`` behind account auth and the
  ``ai_menu_studio_voice`` entitlement (menu-studio dictation).
- Guest: ``POST /public/restaurants/{slug}/audio/transcribe`` for Ask Palate
  voice ordering. Guests have no account, so the caller must present an
  existing guest session for that restaurant: the Ask Palate conversation
  session (``X-Palate-Session-Token``, same header as conversations) and/or
  the table order session (``X-Palate-Order-Session``, same header as
  orders). No new token type and no schema change: both sessions already
  exist, are restaurant-scoped, expire, and (for orders) are table-scoped.
  The restaurant must also hold the ``ask_palate_ai_concierge`` entitlement,
  exactly like guest conversation turns.
"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
import re

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_db_session
from backend.app.db.models import Restaurant
from backend.app.services.intelligence.service import (
    ConversationalIntelligenceService,
    SessionExpiredError,
    SessionNotFoundError,
)
from backend.app.services.orders import (
    OrderAuthError,
    OrderForbiddenError,
    normalize_table_key,
    validate_order_session,
)
from backend.app.services.speech import (
    GroqWhisperProvider,
    SpeechAudioDecodeError,
    SpeechProviderRateLimitError,
    SpeechProviderTimeoutError,
    SpeechProviderUnavailableError,
    normalize_restaurant_transcript,
)
from backend.app.services.subscriptions import (
    AccountEntitlementContext,
    enforce_public_restaurant_entitlement,
    require_account_entitlement,
)

router = APIRouter(prefix="/audio", tags=["audio"])
guest_router = APIRouter(prefix="/public/restaurants", tags=["audio"])
RequireAudioEntitlement = require_account_entitlement("ai_menu_studio_voice")

# Minimal non-sentence vocabulary list (no prose/example sentences) to bias Indian dish spelling
_INDIAN_MENU_VOCAB_HINT = "Dosa, Masala Dosa, Idli, Vada, Paneer, Biryani, Tikka, Masala, Rupees."

_ALLOWED_AUDIO_EXTS = {".webm", ".mp4", ".m4a", ".ogg", ".opus", ".wav", ".mp3", ".mpeg"}
_ALLOWED_AUDIO_MIMES = {
    "audio/webm",
    "video/webm",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/ogg",
    "audio/opus",
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/mpeg",
    "audio/mp3",
    "application/octet-stream",
}
_MAX_AUDIO_BYTES = 5 * 1024 * 1024  # 5 MB (~60s compressed audio)
# BCP-47-ish language tag ("en", "hi", "en-IN") or "auto"; anything else is
# rejected instead of being forwarded to the provider.
_LANGUAGE_RE = re.compile(r"^(auto|[a-z]{2,3}(-[A-Za-z]{2,4})?)$")


class TranscriptionResponse(BaseModel):
    text: str
    language: str | None = None
    model: str
    latency_ms: float


def _validate_language(language: str | None) -> str | None:
    cleaned = (language or "").strip()
    if not cleaned:
        return None
    if len(cleaned) > 16 or not _LANGUAGE_RE.match(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported language. Use a language code such as 'en' or 'hi', or omit it.",
        )
    return cleaned


async def _transcribe_upload(
    request: Request,
    file: UploadFile,
    language: str | None,
) -> TranscriptionResponse:
    """Shared validation + Whisper call for owner and guest dictation."""
    language = _validate_language(language)

    filename = file.filename or "dictation.webm"
    ext = Path(filename).suffix.lower() or ".webm"
    if ext not in _ALLOWED_AUDIO_EXTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported audio format '{ext}'. Supported: webm, mp4, m4a, ogg, wav, mp3.",
        )

    content_type = (file.content_type or "audio/webm").split(";")[0].strip().lower()
    if content_type not in _ALLOWED_AUDIO_MIMES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported audio MIME type '{content_type}'.",
        )

    audio_bytes = await file.read(_MAX_AUDIO_BYTES + 1)
    if not audio_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Audio recording is empty.")
    if len(audio_bytes) > _MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Recording exceeds 5 MB limit (please keep dictation under 60 seconds).",
        )

    provider = getattr(request.app.state, "stt_provider", None)
    if provider is None:
        cfg = request.app.state.settings
        try:
            provider = GroqWhisperProvider(
                api_key=cfg.groq_api_key,
                model_name=cfg.groq_whisper_model,
            )
        except SpeechProviderUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

    lang_norm = (language or "").strip().lower()
    vocab_hint = _INDIAN_MENU_VOCAB_HINT if lang_norm in {"", "auto", "en"} else None

    try:
        res = await asyncio.to_thread(
            provider.transcribe,
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=content_type,
            language=language,
            prompt=vocab_hint,
        )
    except SpeechProviderTimeoutError as exc:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail=str(exc)) from exc
    except SpeechProviderRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except SpeechAudioDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except SpeechProviderUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    normalized = normalize_restaurant_transcript(res.text)
    return TranscriptionResponse(
        text=normalized.text,
        language=res.language,
        model=res.model,
        latency_ms=res.latency_ms,
    )


@router.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe_dictation(
    request: Request,
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
    ent: AccountEntitlementContext = Depends(RequireAudioEntitlement),
):
    user = ent.user
    limiter = getattr(request.app.state, "chat_rate_limiter", None)
    if limiter is not None:
        limiter.check(f"stt:{user.user_id}")
    return await _transcribe_upload(request, file, language)


def _guest_rate_limit_key(request: Request, slug: str, token: str) -> str:
    # Hash the session token: raw guest tokens never enter limiter keys/logs.
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
    client_ip = request.client.host if request.client else "unknown"
    return f"guest-stt:{slug}:{digest}:{client_ip}"


@guest_router.post("/{slug}/audio/transcribe", response_model=TranscriptionResponse)
async def transcribe_guest_dictation(
    slug: str,
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
    table_number: str | None = Form(default=None, max_length=32),
    x_palate_session_token: str | None = Header(default=None, alias="X-Palate-Session-Token"),
    x_palate_order_session: str | None = Header(default=None, alias="X-Palate-Order-Session"),
    session: Session = Depends(get_db_session, scope="function"),
):
    """Guest Whisper transcription for Ask Palate voice ordering.

    Auth: a live conversation session and/or order session for this
    restaurant (both are validated when both are sent). When ``table_number``
    is supplied it must match the session's table. Rate-limited per session
    + IP before any audio is read or the provider is called.
    """
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"

    conversation_token = (x_palate_session_token or "").strip()
    order_token = (x_palate_order_session or "").strip()
    if not conversation_token and not order_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Guest session required. Start an Ask Palate session and retry.",
        )

    limiter = getattr(request.app.state, "guest_stt_rate_limiter", None) or getattr(
        request.app.state, "chat_rate_limiter", None
    )
    if limiter is not None:
        limiter.check(_guest_rate_limit_key(request, slug, conversation_token or order_token))

    restaurant = session.scalar(
        select(Restaurant).where(Restaurant.slug == slug, Restaurant.status == "active")
    )
    if restaurant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    enforce_public_restaurant_entitlement(
        session, request, restaurant, "ask_palate_ai_concierge"
    )

    expected_table_key = (
        normalize_table_key(table_number) if table_number and table_number.strip() else None
    )

    if conversation_token:
        try:
            conv = ConversationalIntelligenceService(session).get_session(
                slug=slug, session_token=conversation_token
            )
        except (SessionNotFoundError, SessionExpiredError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Guest session is invalid or expired. Start a new Ask Palate session.",
            ) from exc
        if (
            expected_table_key is not None
            and conv.table_number
            and normalize_table_key(conv.table_number) != expected_table_key
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Guest session does not match this table.",
            )

    if order_token:
        try:
            validate_order_session(
                session,
                restaurant_id=restaurant.id,
                session_token=order_token,
                expected_table_key=expected_table_key,
            )
        except OrderAuthError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Order session is invalid or expired.",
            ) from exc
        except OrderForbiddenError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Order session does not match this table.",
            ) from exc

    return await _transcribe_upload(request, file, language)
