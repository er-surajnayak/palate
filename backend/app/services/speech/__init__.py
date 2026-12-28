"""Speech-to-text provider abstraction, normalizer, and Groq Whisper implementation."""

from backend.app.services.speech.normalizer import (
    NormalizedTranscript,
    normalize_restaurant_transcript,
)
from backend.app.services.speech.stt_provider import (
    GroqWhisperProvider,
    SpeechAudioDecodeError,
    SpeechProviderRateLimitError,
    SpeechProviderTimeoutError,
    SpeechProviderUnavailableError,
    SpeechToTextProvider,
    TranscriptionResult,
    is_silent_wav,
)

__all__ = [
    "GroqWhisperProvider",
    "NormalizedTranscript",
    "SpeechAudioDecodeError",
    "SpeechProviderRateLimitError",
    "SpeechProviderTimeoutError",
    "SpeechProviderUnavailableError",
    "SpeechToTextProvider",
    "TranscriptionResult",
    "is_silent_wav",
    "normalize_restaurant_transcript",
]
