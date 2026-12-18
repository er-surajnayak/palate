"""Authenticated in-memory speech-to-text dictation endpoint (zero raw audio retention)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel

from backend.app.auth.dependencies import AuthenticatedUser, get_current_user
from backend.app.services.speech import GroqWhisperProvider, SpeechProviderUnavailableError

router = APIRouter(prefix="/audio", tags=["audio"])

_ALLOWED_AUDIO_EXTS = {".webm", ".mp4", ".m4a", ".ogg", ".opus", ".wav", ".mp3", ".mpeg"}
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
    user: AuthenticatedUser = Depends(get_current_user),
):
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

    audio_bytes = await file.read()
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
            provider = GroqWhisperProvider(api_key=cfg.groq_api_key)
        except SpeechProviderUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

    content_type = (file.content_type or "audio/webm").split(";")[0].strip()
    try:
        res = provider.transcribe(
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=content_type,
            language=language,
            prompt="Restaurant menu items, Indian dishes like Masala Dosa, Idli, Vada, Paneer, Biryani, prices in rupees.",
        )
    except SpeechProviderUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return TranscriptionResponse(
        text=res.text,
        language=res.language,
        model=res.model,
        latency_ms=res.latency_ms,
    )
