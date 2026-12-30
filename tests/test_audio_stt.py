"""Unit and API tests for audio upload, Groq Whisper STT, and safe restaurant normalization."""

from __future__ import annotations

import io
import math
import struct
from types import SimpleNamespace
from unittest.mock import patch
import wave

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.api.routers.audio import (
    _INDIAN_MENU_VOCAB_HINT,
    RequireAudioEntitlement,
    router as audio_router,
)
from backend.app.auth.dependencies import get_current_user
from backend.app.core.config import Settings
from backend.app.services.speech.normalizer import normalize_restaurant_transcript
from backend.app.services.speech.stt_provider import (
    GroqWhisperProvider,
    SpeechAudioDecodeError,
    SpeechProviderRateLimitError,
    SpeechProviderTimeoutError,
    SpeechProviderUnavailableError,
    TranscriptionResult,
    _is_prompt_echo,
    is_silent_wav,
)


def make_synthetic_wav(
    duration_sec: float = 0.25,
    sample_rate: int = 16000,
    freq_hz: float = 440.0,
    amplitude: int = 16000,
) -> bytes:
    """Generate a valid 16-bit mono PCM WAV fixture in memory (amplitude=0 for pure silence)."""
    buf = io.BytesIO()
    n_samples = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(amplitude * math.sin(2.0 * math.pi * freq_hz * i / sample_rate)) if amplitude else 0
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class _FakeProvider:
    model_name = "whisper-large-v3-turbo"

    def __init__(self, text: str = "Add Masala Dosa for 120 rupees", error: Exception | None = None):
        self._text = text
        self._error = error
        self.calls: list[dict] = []

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str,
        language: str | None = None,
        prompt: str | None = None,
    ) -> TranscriptionResult:
        self.calls.append(
            {
                "size": len(audio_bytes),
                "filename": filename,
                "content_type": content_type,
                "language": language,
                "prompt": prompt,
            }
        )
        if self._error is not None:
            raise self._error
        return TranscriptionResult(
            text=self._text,
            language=language or "en",
            model=self.model_name,
            latency_ms=42.5,
        )


def _build_test_app(provider=None, authenticated: bool = True) -> FastAPI:
    app = FastAPI()
    app.include_router(audio_router, prefix="/api/v1")
    app.state.stt_provider = provider
    app.state.settings = SimpleNamespace(groq_api_key="", groq_whisper_model="whisper-large-v3-turbo")
    if authenticated:
        fake_user = SimpleNamespace(
            user_id="test-user-1",
            email="owner@cafestories.local",
            account_role="standard",
        )
        app.dependency_overrides[get_current_user] = lambda: fake_user
        app.dependency_overrides[RequireAudioEntitlement] = lambda: SimpleNamespace(
            user=fake_user,
            subscription=None,
            resolved=None,
        )
    return app


def test_default_whisper_model_remains_turbo():
    assert Settings().groq_whisper_model == "whisper-large-v3-turbo"
    assert GroqWhisperProvider(api_key="test-key").model_name == "whisper-large-v3-turbo"


def test_is_silent_wav_detects_silence_and_allows_speech():
    assert is_silent_wav(make_synthetic_wav(amplitude=0)) is True
    assert is_silent_wav(make_synthetic_wav(amplitude=10)) is True
    assert is_silent_wav(make_synthetic_wav(amplitude=16000)) is False
    assert is_silent_wav(b"\x1a\x45\xdf\xa3not-a-wav") is False


def test_prompt_echo_guard_rejects_vocab_echo_and_preserves_commands():
    assert _is_prompt_echo("Dosa, Masala Dosa, Idli, Vada, Paneer, Biryani", _INDIAN_MENU_VOCAB_HINT) is True
    assert _is_prompt_echo("Add masala dosa and paneer tikka for ₹250.", _INDIAN_MENU_VOCAB_HINT) is False
    assert _is_prompt_echo("Add dosa.", _INDIAN_MENU_VOCAB_HINT) is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Add those of 500 rupees.", "Add dosa for ₹500."),
        ("Add panir biryani for 300 rupees.", "Add paneer biryani for ₹300."),
        ("Add two masala doses for 80 rupees.", "Add two masala dosas for ₹80."),
        ("Add two idlies for 40 rupees.", "Add two idlis for ₹40."),
        ("Change paneer tikka price to 250 rupees.", "Change paneer tikka price to ₹250."),
        ("Add chicken biriyani for Rs. 180.", "Add chicken biryani for ₹180."),
        ("Add combo for 1,500 rupees", "Add combo for ₹1,500"),
        ("Add tea for 49.50 rupees", "Add tea for ₹49.50"),
        # False-correction protection tests
        ("Please check those of the remaining tables.", "Please check those of the remaining tables."),
        ("Remove those of the old items.", "Remove those of the old items."),
        ("Take two doses after lunch.", "Take two doses after lunch."),
        ("Panir biryani Rp. 300.000.", "Paneer biryani Rp. 300.000."),
        ("Hello.", "Hello."),
        ("Table 5 needs water.", "Table 5 needs water."),
        ("Increase all prices by 10%.", "Increase all prices by 10%."),
    ],
)
def test_normalize_restaurant_transcript(raw: str, expected: str):
    res = normalize_restaurant_transcript(raw)
    assert res.text == expected
    assert res.raw_text == raw


def test_groq_provider_requires_api_key():
    with pytest.raises(SpeechProviderUnavailableError, match="GROQ_API_KEY"):
        GroqWhisperProvider(api_key="")


def test_groq_provider_short_circuits_silent_wav_without_http_call():
    provider = GroqWhisperProvider(api_key="test-key")
    silent_wav = make_synthetic_wav(duration_sec=1.0, amplitude=0)
    with patch("backend.app.services.speech.stt_provider.httpx.post") as mock_post:
        res = provider.transcribe(
            audio_bytes=silent_wav,
            filename="silence.wav",
            content_type="audio/wav",
            language="en",
        )
    assert res.text == ""
    assert not mock_post.called


def test_groq_provider_happy_path_and_preserves_short_utterances():
    provider = GroqWhisperProvider(api_key="test-key")
    wav_bytes = make_synthetic_wav()

    for phrase in ("Add dosa for ₹5.", "Add dosa.", "Delete item.", "Hello."):
        fake_resp = httpx.Response(200, json={"text": f"  {phrase}  ", "language": "en"})
        with patch("backend.app.services.speech.stt_provider.httpx.post", return_value=fake_resp) as mock_post:
            res = provider.transcribe(
                audio_bytes=wav_bytes,
                filename="dictation.wav",
                content_type="audio/wav",
                language="en",
            )
        assert res.text == phrase
        assert res.language == "en"
        assert res.model == "whisper-large-v3-turbo"
        assert mock_post.call_args.kwargs["data"]["temperature"] == "0"
        assert "prompt" not in mock_post.call_args.kwargs["data"]


def test_groq_provider_filters_degenerate_and_no_speech_segments():
    provider = GroqWhisperProvider(api_key="test-key")
    wav_bytes = make_synthetic_wav()

    degenerate_resp = httpx.Response(
        200,
        json={
            "text": "Ii-Jun, Ii-Jun, Ii-Jun, Ii-Jun.",
            "language": "en",
            "segments": [
                {"text": "Ii-Jun, Ii-Jun, Ii-Jun, Ii-Jun.", "compression_ratio": 2.1, "avg_logprob": -0.6},
                {"text": "Thank you.", "no_speech_prob": 0.85, "compression_ratio": 0.6, "avg_logprob": -0.3},
                {"text": "dosa dosa dosa dosa dosa", "compression_ratio": 1.1, "avg_logprob": -0.4},
                {"text": ".", "compression_ratio": 0.2, "avg_logprob": -0.5},
            ],
        },
    )
    with patch("backend.app.services.speech.stt_provider.httpx.post", return_value=degenerate_resp):
        res = provider.transcribe(audio_bytes=wav_bytes, filename="noise.wav", content_type="audio/wav")
    assert res.text == ""


def test_groq_provider_timeout_and_error_mapping():
    provider = GroqWhisperProvider(api_key="test-key")
    wav_bytes = make_synthetic_wav()

    with patch(
        "backend.app.services.speech.stt_provider.httpx.post",
        side_effect=httpx.ReadTimeout("timed out"),
    ):
        with pytest.raises(SpeechProviderTimeoutError, match="timed out"):
            provider.transcribe(audio_bytes=wav_bytes, filename="a.wav", content_type="audio/wav")

    with patch(
        "backend.app.services.speech.stt_provider.httpx.post",
        return_value=httpx.Response(429, json={"error": "rate_limit"}),
    ):
        with pytest.raises(SpeechProviderRateLimitError, match="rate limit"):
            provider.transcribe(audio_bytes=wav_bytes, filename="a.wav", content_type="audio/wav")

    with patch(
        "backend.app.services.speech.stt_provider.httpx.post",
        return_value=httpx.Response(400, json={"error": "bad_audio"}),
    ):
        with pytest.raises(SpeechAudioDecodeError, match="could not be transcribed"):
            provider.transcribe(audio_bytes=wav_bytes, filename="a.wav", content_type="audio/wav")

    with patch(
        "backend.app.services.speech.stt_provider.httpx.post",
        return_value=httpx.Response(502, text="Bad Gateway"),
    ):
        with pytest.raises(SpeechProviderUnavailableError, match="HTTP 502"):
            provider.transcribe(audio_bytes=wav_bytes, filename="a.wav", content_type="audio/wav")


def test_audio_transcribe_endpoint_validation_normalization_and_vocab_hint():
    fake = _FakeProvider(text="Add panir biryani for 300 rupees.")
    client = TestClient(_build_test_app(provider=fake))
    wav_bytes = make_synthetic_wav()

    # Unsupported extension -> 400
    r_bad_ext = client.post(
        "/api/v1/audio/transcribe",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert r_bad_ext.status_code == 400

    # Unsupported MIME type with valid audio extension -> 400
    for bad_mime in ("text/plain", "application/json", "image/png"):
        r_bad_mime = client.post(
            "/api/v1/audio/transcribe",
            files={"file": ("dictation.webm", wav_bytes, bad_mime)},
        )
        assert r_bad_mime.status_code == 400
        assert "mime" in r_bad_mime.json()["detail"].lower()

    # Empty recording -> 400
    r_empty = client.post(
        "/api/v1/audio/transcribe",
        files={"file": ("dictation.webm", b"", "audio/webm")},
    )
    assert r_empty.status_code == 400
    assert "empty" in r_empty.json()["detail"].lower()

    # Oversized upload (> 5 MB) -> 413
    r_large = client.post(
        "/api/v1/audio/transcribe",
        files={"file": ("dictation.webm", b"x" * (5 * 1024 * 1024 + 10), "audio/webm")},
    )
    assert r_large.status_code == 413

    # Happy path with codec-parameterized content-type, vocab hint for en, and normalization
    r_ok = client.post(
        "/api/v1/audio/transcribe",
        files={"file": ("dictation.webm", wav_bytes, "audio/webm;codecs=opus")},
        data={"language": "en"},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert set(body.keys()) == {"text", "language", "model", "latency_ms"}
    assert body["text"] == "Add paneer biryani for ₹300."
    assert body["model"] == "whisper-large-v3-turbo"
    assert fake.calls[-1]["content_type"] == "audio/webm"
    assert fake.calls[-1]["language"] == "en"
    assert fake.calls[-1]["prompt"] == _INDIAN_MENU_VOCAB_HINT

    # Auto language also receives vocab hint
    r_auto = client.post(
        "/api/v1/audio/transcribe",
        files={"file": ("dictation.wav", wav_bytes, "audio/wav")},
        data={"language": "auto"},
    )
    assert r_auto.status_code == 200
    assert fake.calls[-1]["prompt"] == _INDIAN_MENU_VOCAB_HINT

    # Non-English scripts (hi, kn) omit Latin vocab hint
    for non_en in ("hi", "kn"):
        r_lang = client.post(
            "/api/v1/audio/transcribe",
            files={"file": ("dictation.wav", wav_bytes, "audio/wav")},
            data={"language": non_en},
        )
        assert r_lang.status_code == 200
        assert fake.calls[-1]["prompt"] is None


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (SpeechProviderTimeoutError("Voice transcription timed out. Please try again."), 504),
        (SpeechProviderRateLimitError("Voice transcription rate limit reached."), 429),
        (SpeechAudioDecodeError("Audio could not be transcribed."), 400),
        (SpeechProviderUnavailableError("Voice transcription service unreachable."), 503),
    ],
)
def test_audio_transcribe_endpoint_structured_error_mapping(error: Exception, expected_status: int):
    fake = _FakeProvider(error=error)
    client = TestClient(_build_test_app(provider=fake))
    wav_bytes = make_synthetic_wav()

    resp = client.post(
        "/api/v1/audio/transcribe",
        files={"file": ("dictation.wav", wav_bytes, "audio/wav")},
    )
    assert resp.status_code == expected_status
    assert resp.json()["detail"]
