from fastapi.testclient import TestClient

import logging

from backend.app.api.main import ConversationAccessLogFilter, create_app
from backend.app.services.intelligence.provider import GeminiIntelligenceProvider
from backend.app.services.intelligence.schemas import ExtractedTurnIntent


def test_unhandled_conversation_error_is_not_cacheable():
    app = create_app()

    @app.get("/api/v1/public/restaurants/test/conversations/crash")
    def fail():
        raise RuntimeError("simulated failure")

    response = TestClient(app, raise_server_exceptions=False).get(
        "/api/v1/public/restaurants/test/conversations/crash"
    )
    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_conversation_response_is_not_written_to_disk(tmp_path):
    class Models:
        def generate_content(self, **kwargs):
            class Result:
                parsed = ExtractedTurnIntent()
                usage_metadata = None
            return Result()

    class Client:
        models = Models()

    provider = GeminiIntelligenceProvider.__new__(GeminiIntelligenceProvider)
    provider.cache_dir = tmp_path
    provider.model_name = "test"
    provider.prompt_version = "test"
    provider.max_retries = 1
    provider._client = Client()
    provider.generate_structured(system_instruction="test", prompt="private conversation",
                                 schema=ExtractedTurnIntent, cache_namespace="4b_intent")
    assert list(tmp_path.iterdir()) == []


def test_uvicorn_access_log_redacts_conversation_token():
    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                               '%s - "%s %s HTTP/%s" %d',
                               ("127.0.0.1", "GET", "/api/v1/public/restaurants/cafe/conversations/secret/messages?x=1", "1.1", 200), None)
    assert ConversationAccessLogFilter().filter(record)
    assert "secret" not in record.getMessage()
    assert "[redacted]" in record.getMessage()
