"""Reusable speech-to-text provider abstraction and Groq Whisper STT adapter."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import time
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)


class SpeechProviderUnavailableError(RuntimeError):
    """Raised when the STT provider is unconfigured, timed out, or unavailable."""


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    language: str | None
    model: str
    latency_ms: float


class SpeechToTextProvider(Protocol):
    model_name: str

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult: ...


class GroqWhisperProvider:
    """Groq Whisper STT implementation (zero audio retention)."""

    def __init__(self, *, api_key: str, model_name: str = "whisper-large-v3-turbo") -> None:
        if not api_key:
            raise SpeechProviderUnavailableError("GROQ_API_KEY is not configured for voice dictation.")
        self.api_key = api_key
        self.model_name = model_name

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult:
        t0 = time.perf_counter()
        data: dict[str, str] = {
            "model": self.model_name,
            "response_format": "verbose_json",
        }
        if language and language.strip() and language != "auto":
            data["language"] = language.strip()
        if prompt and prompt.strip():
            data["prompt"] = prompt.strip()[:400]

        try:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": (filename, audio_bytes, content_type)},
                data=data,
                timeout=20.0,
            )
        except Exception as exc:
            logger.warning("Groq Whisper transport error: %s", type(exc).__name__)
            raise SpeechProviderUnavailableError("Voice transcription service unreachable.") from exc

        if resp.status_code >= 400:
            logger.warning("Groq Whisper HTTP %s", resp.status_code)
            raise SpeechProviderUnavailableError(f"Voice transcription failed (HTTP {resp.status_code}).")

        payload = resp.json()
        return TranscriptionResult(
            text=(payload.get("text") or "").strip(),
            language=payload.get("language"),
            model=self.model_name,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
