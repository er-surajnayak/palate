"""Authenticated in-memory speech-to-text dictation endpoint (zero raw audio retention)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel

from backend.app.auth.dependencies import AuthenticatedUser, get_current_user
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
    require_account_entitlement,
)

router = APIRouter(prefix="/audio", tags=["audio"])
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


class TranscriptionResponse(BaseModel):
    text: str
    language: str | None = None
    model: str
    latency_ms: float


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
