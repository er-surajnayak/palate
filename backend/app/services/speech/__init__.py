"""Speech-to-text provider abstraction and Groq Whisper implementation."""

from backend.app.services.speech.stt_provider import (
    GroqWhisperProvider,
    SpeechProviderUnavailableError,
    SpeechToTextProvider,
    TranscriptionResult,
)

__all__ = [
    "GroqWhisperProvider",
    "SpeechProviderUnavailableError",
    "SpeechToTextProvider",
    "TranscriptionResult",
]
