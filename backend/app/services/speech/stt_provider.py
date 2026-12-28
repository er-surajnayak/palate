"""Reusable speech-to-text provider abstraction and Groq Whisper STT adapter."""

from __future__ import annotations

from dataclasses import dataclass
import io
import logging
import re
import struct
import time
from typing import Protocol
import wave

import httpx

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)
_SILENCE_WAV_THRESHOLD = 0.001
_NO_SPEECH_PROB_THRESHOLD = 0.65
_COMPRESSION_RATIO_THRESHOLD = 1.8
_AVG_LOGPROB_THRESHOLD = -1.0


class SpeechProviderUnavailableError(RuntimeError):
    """Raised when the STT provider is unconfigured, timed out, or unavailable."""


class SpeechProviderTimeoutError(SpeechProviderUnavailableError):
    """Raised when the STT provider request times out."""


class SpeechProviderRateLimitError(SpeechProviderUnavailableError):
    """Raised when the STT provider returns HTTP 429 rate limiting."""


class SpeechAudioDecodeError(SpeechProviderUnavailableError):
    """Raised when the STT provider rejects the uploaded audio payload (HTTP 400)."""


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


def is_silent_wav(audio_bytes: bytes, threshold: float = _SILENCE_WAV_THRESHOLD) -> bool:
    """Return True if bytes represent a valid PCM WAV whose peak amplitude is below threshold.

    Returns False on non-WAV or unparseable payloads so valid compressed formats proceed untouched.
    """
    if len(audio_bytes) < 44 or audio_bytes[:4] != b"RIFF" or audio_bytes[8:12] != b"WAVE":
        return False
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            sampwidth = wf.getsampwidth()
            n_frames = wf.getnframes()
            if n_frames <= 0:
                return True
            raw = wf.readframes(n_frames)
    except (wave.Error, EOFError, ValueError):
        return False

    if not raw:
        return True

    peak = 0
    if sampwidth == 1:
        max_int = 128.0
        for sample in raw:
            amp = abs(sample - 128)
            if amp > peak:
                peak = amp
    elif sampwidth == 2:
        max_int = 32768.0
        usable = (len(raw) // 2) * 2
        if usable == 0:
            return True
        for (sample,) in struct.iter_unpack("<h", raw[:usable]):
            amp = abs(sample)
            if amp > peak:
                peak = amp
    elif sampwidth == 4:
        max_int = 2147483648.0
        usable = (len(raw) // 4) * 4
        if usable == 0:
            return True
        for (sample,) in struct.iter_unpack("<i", raw[:usable]):
            amp = abs(sample)
            if amp > peak:
                peak = amp
    else:
        return False

    return (peak / max_int) < threshold


def _is_repetitive_hallucination(text: str) -> bool:
    """Detect looping hallucination strings without rejecting short legitimate commands."""
    words = [w.lower() for w in _WORD_RE.findall(text)]
    if len(words) < 4:
        return False
    unique_ratio = len(set(words)) / len(words)
    return unique_ratio <= 0.35


def _is_degenerate_segment(seg: dict) -> bool:
    seg_text = (seg.get("text") or "").strip()
    if not seg_text or not any(ch.isalnum() for ch in seg_text):
        return True
    no_speech_prob = seg.get("no_speech_prob")
    if isinstance(no_speech_prob, (int, float)) and no_speech_prob >= _NO_SPEECH_PROB_THRESHOLD:
        return True
    comp = seg.get("compression_ratio")
    if isinstance(comp, (int, float)) and comp >= _COMPRESSION_RATIO_THRESHOLD:
        return True
    avg_lp = seg.get("avg_logprob")
    if isinstance(avg_lp, (int, float)) and avg_lp < _AVG_LOGPROB_THRESHOLD:
        return True
    if _is_repetitive_hallucination(seg_text):
        return True
    return False


def _is_prompt_echo(text: str, prompt: str | None) -> bool:
    """Reject outputs that merely echo back a vocabulary-list prompt."""
    if not prompt:
        return False
    prompt_words = {w.lower() for w in _WORD_RE.findall(prompt)}
    if not prompt_words:
        return False
    out_words = [w.lower() for w in _WORD_RE.findall(text)]
    if len(out_words) < 4:
        return False
    overlap = sum(1 for w in out_words if w in prompt_words)
    return (overlap / len(out_words)) >= 0.8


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

        # Short-circuit pure-silence WAVs before hitting Groq to avoid Whisper silence hallucinations
        is_wav = content_type.lower() in {"audio/wav", "audio/x-wav", "audio/wave"} or filename.lower().endswith(".wav")
        if is_wav and is_silent_wav(audio_bytes):
            return TranscriptionResult(
                text="",
                language=language if language and language != "auto" else None,
                model=self.model_name,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        data: dict[str, str] = {
            "model": self.model_name,
            "response_format": "verbose_json",
            "temperature": "0",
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
        except httpx.TimeoutException as exc:
            logger.warning("Groq Whisper request timed out")
            raise SpeechProviderTimeoutError(
                "Voice transcription timed out. Please try again."
            ) from exc
        except Exception as exc:
            logger.warning("Groq Whisper transport error: %s", type(exc).__name__)
            raise SpeechProviderUnavailableError("Voice transcription service unreachable.") from exc

        if resp.status_code == 429:
            logger.warning("Groq Whisper rate limited (HTTP 429)")
            raise SpeechProviderRateLimitError(
                "Voice transcription rate limit reached. Please wait a moment and try again."
            )
        if resp.status_code == 400:
            logger.warning("Groq Whisper rejected audio payload (HTTP 400)")
            raise SpeechAudioDecodeError(
                "Audio could not be transcribed. Please try recording again."
            )
        if resp.status_code >= 400:
            logger.warning("Groq Whisper HTTP %s", resp.status_code)
            raise SpeechProviderUnavailableError(f"Voice transcription failed (HTTP {resp.status_code}).")

        payload = resp.json()
        raw_text = (payload.get("text") or "").strip()
        segments = payload.get("segments")
        if isinstance(segments, list) and segments:
            kept = [
                (seg.get("text") or "").strip()
                for seg in segments
                if isinstance(seg, dict) and not _is_degenerate_segment(seg)
            ]
            text = " ".join(kept).strip()
        else:
            if not any(ch.isalnum() for ch in raw_text) or _is_repetitive_hallucination(raw_text):
                text = ""
            else:
                text = raw_text

        if text and _is_prompt_echo(text, prompt):
            logger.warning("Groq Whisper prompt echo filtered")
            text = ""

        return TranscriptionResult(
            text=text,
            language=payload.get("language"),
            model=self.model_name,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
