"""Mocked unit tests for GeminiMenuExtractor retry, rate-limit, and error handling."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from PIL import Image
import pytest
from google.genai import errors as genai_errors

from backend.app.providers.gemini_client import (
    ExtractionError,
    GeminiMenuExtractor,
    RateLimitError,
)
from backend.app.schemas.extraction import PageExtractionResult


def _dummy_image(tmp_path: Path) -> Path:
    path = tmp_path / "page1.jpg"
    Image.new("RGB", (50, 50), color="white").save(path, format="JPEG")
    return path


def _make_api_error(code: int, message: str) -> genai_errors.APIError:
    err = genai_errors.APIError.__new__(genai_errors.APIError)
    Exception.__init__(err, message)
    err.code = code
    err.message = message
    return err


def test_gemini_retries_on_rate_limit_then_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("backend.app.providers.gemini_client.time.sleep", lambda _: None)
    extractor = GeminiMenuExtractor(api_key="test-key", max_retries=3, initial_backoff_seconds=0.1)

    parsed_ok = PageExtractionResult(page_number=1, image_filename="page1.jpg")
    ok_response = SimpleNamespace(
        parsed=parsed_ok,
        text=None,
        usage_metadata=SimpleNamespace(
            prompt_token_count=100,
            candidates_token_count=50,
            total_token_count=150,
        ),
    )

    mock_generate = MagicMock(
        side_effect=[
            _make_api_error(429, "RESOURCE_EXHAUSTED"),
            ok_response,
        ]
    )
    extractor._client = SimpleNamespace(models=SimpleNamespace(generate_content=mock_generate))

    out = extractor.extract_page(_dummy_image(tmp_path), page_number=1, mime_type="image/jpeg")
    assert out.attempts == 2
    assert out.input_tokens == 100
    assert out.output_tokens == 50
    assert out.total_tokens == 150
    assert mock_generate.call_count == 2


def test_gemini_exhausted_rate_limit_raises_rate_limit_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("backend.app.providers.gemini_client.time.sleep", lambda _: None)
    extractor = GeminiMenuExtractor(api_key="test-key", max_retries=2, initial_backoff_seconds=0.1)

    mock_generate = MagicMock(side_effect=_make_api_error(429, "RESOURCE_EXHAUSTED"))
    extractor._client = SimpleNamespace(models=SimpleNamespace(generate_content=mock_generate))

    with pytest.raises(RateLimitError, match="rate limit exceeded"):
        extractor.extract_page(_dummy_image(tmp_path), page_number=1, mime_type="image/jpeg")
    assert mock_generate.call_count == 2


def test_gemini_transient_503_retries_and_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("backend.app.providers.gemini_client.time.sleep", lambda _: None)
    extractor = GeminiMenuExtractor(api_key="test-key", max_retries=3, initial_backoff_seconds=0.1)

    parsed_ok = PageExtractionResult(page_number=1, image_filename="page1.jpg")
    ok_response = SimpleNamespace(parsed=parsed_ok, text=None, usage_metadata=None)
    mock_generate = MagicMock(side_effect=[_make_api_error(503, "Service Unavailable"), ok_response])
    extractor._client = SimpleNamespace(models=SimpleNamespace(generate_content=mock_generate))

    out = extractor.extract_page(_dummy_image(tmp_path), page_number=1, mime_type="image/jpeg")
    assert out.attempts == 2


def test_gemini_non_transient_400_fails_without_retrying(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("backend.app.providers.gemini_client.time.sleep", lambda _: None)
    extractor = GeminiMenuExtractor(api_key="test-key", max_retries=3, initial_backoff_seconds=0.1)

    mock_generate = MagicMock(side_effect=_make_api_error(400, "Bad Request"))
    extractor._client = SimpleNamespace(models=SimpleNamespace(generate_content=mock_generate))

    with pytest.raises(ExtractionError, match="Gemini API error"):
        extractor.extract_page(_dummy_image(tmp_path), page_number=1, mime_type="image/jpeg")
    assert mock_generate.call_count == 1


def test_gemini_invalid_json_retries_until_exhausted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("backend.app.providers.gemini_client.time.sleep", lambda _: None)
    extractor = GeminiMenuExtractor(api_key="test-key", max_retries=2, initial_backoff_seconds=0.1)

    bad_response = SimpleNamespace(parsed=None, text="{not valid json", usage_metadata=None)
    mock_generate = MagicMock(return_value=bad_response)
    extractor._client = SimpleNamespace(models=SimpleNamespace(generate_content=mock_generate))

    with pytest.raises(ExtractionError, match="after 2 attempt"):
        extractor.extract_page(_dummy_image(tmp_path), page_number=1, mime_type="image/jpeg")
    assert mock_generate.call_count == 2
