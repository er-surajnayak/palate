from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.app.api.main import create_app
from backend.app.core.config import Settings
from backend.app.services.intelligence.fastpath import route
from backend.app.services.intelligence.provider import GeminiIntelligenceProvider, ProviderUnavailableError
from backend.app.services.intelligence.schemas import DiningPreferences, ExtractedTurnIntent
from backend.app.services.intelligence.service import exact_comparison
from backend.app.services.intelligence.retrieval import filter_eligible_items
from tests.test_phase4b_conversations import _build_test_menu


def test_matching_and_scope():
    menu = _build_test_menu()
    prefs = DiningPreferences()
    rows = filter_eligible_items(menu, prefs, [])
    rows[0][0].original_name = "Black Tea/Coffee"
    rows[1][0].original_name = "Masala Tea"
    query = "Compare Black Tea/Coffee and Masala Tea"
    assert route(query, menu, prefs)[0] == "compare"
    assert exact_comparison(query, rows) == rows[:2]
    assert not exact_comparison(query, rows[1:])
    assert route("Price of Masala Tea?", menu, prefs)[2] == [rows[1][0].item_id]
    assert route("Show dishes under ₹100", menu, prefs)[0] == "budget"
    assert route("Remove the budget limit", menu, prefs)[0] == "remove"
    assert route("Price of Tea", menu, prefs)[0] == "ambiguous"
    assert route("We have a peanut allergy and a budget of ₹100", menu, prefs) is None


@pytest.mark.parametrize(("code", "expected"), [(429, 1), (503, 2)])
def test_generation_attempt_budget(code, expected, tmp_path, monkeypatch, caplog):
    attempts = []

    def fail(**kwargs):
        attempts.append(1)
        from google.genai.errors import APIError
        raise APIError(code, {"error": {"message": "sensitive upstream detail"}})

    monkeypatch.setattr("backend.app.services.intelligence.provider.genai.Client",
                        lambda **kwargs: SimpleNamespace(models=SimpleNamespace(generate_content=fail)))
    provider = GeminiIntelligenceProvider(api_key="synthetic", cache_dir=tmp_path, max_retries=10)
    with pytest.raises(ProviderUnavailableError):
        provider.generate_structured(system_instruction="test", prompt="test", schema=ExtractedTurnIntent,
                                     cache_namespace="4b_intent")
    assert len(attempts) == expected
    assert f"upstream_status={code}" in caplog.text
    assert "sensitive upstream detail" not in caplog.text
    assert not list(tmp_path.iterdir())


def test_production_blocks_legacy_paths_and_allows_header_preflight():
    app = create_app(settings=Settings(_env_file=None, PALATE_ENV="production", PALATE_ENABLE_DEV_AUTH=False))
    root = "/api/v1/public/restaurants/test/conversations"
    with TestClient(app) as client:
        for suffix in ("", "/messages", "/messages/stream"):
            result = client.post(root + "/synthetic-secret" + suffix)
            assert result.status_code == 404
            assert result.headers["cache-control"] == "no-store"
        result = client.options(root + "/messages", headers={
            "Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-Palate-Session-Token",
        })
        assert result.status_code == 200


def test_unavailable_provider_still_serves_validated_comparison():
    from uuid import uuid4
    from backend.app.db.models import ConversationSession
    from backend.app.services.intelligence.service import ConversationalIntelligenceService

    menu = _build_test_menu()
    rows = filter_eligible_items(menu, DiningPreferences(), [])
    rows[0][0].original_name = "Black Tea/Coffee"
    rows[1][0].original_name = "Masala Tea"
    mid = uuid4()
    service = ConversationalIntelligenceService(SimpleNamespace(flush=lambda: None))
    session = ConversationSession(session_token="fixture", menu_id=mid, preferences={}, messages=[])
    service.get_session = lambda **kwargs: session
    service._resolve_published = lambda *args: (
        SimpleNamespace(id=mid, name="Test"), SimpleNamespace(id=mid),
        SimpleNamespace(id=mid, revision_number=1), menu, None,
    )
    result = service.send_message(slug="test", session_token="fixture",
                                  message_text="Compare Black Tea/Coffee and Masala Tea")
    assert [card.name for card in result.comparison.items] == ["Black Tea/Coffee", "Masala Tea"]
    assert result.telemetry.llm_attempts == 0 and not result.telemetry.final_violations
    result = service.send_message(slug="test", session_token="fixture",
                                  message_text="Compare Masala Tea and an invented dish")
    assert result.status == "clarification" and not result.recommendations


@pytest.mark.parametrize("suffix", ["", "/stream"])
def test_complex_outage_offers_recovery_without_unsafe_cards(monkeypatch, suffix):
    from uuid import uuid4
    from backend.app.auth.dependencies import get_db_session
    from backend.app.db.models import ConversationSession
    from backend.app.services.intelligence.service import ConversationalIntelligenceService
    from tests.test_phase4b_conversations import FakeIntelligenceProvider

    menu_id = uuid4()
    app = create_app(settings=Settings(_env_file=None),
                     intelligence_provider=FakeIntelligenceProvider(fail_llm=True))
    app.dependency_overrides[get_db_session] = lambda: SimpleNamespace()
    session = ConversationSession(session_token="fixture", menu_id=menu_id, preferences={}, messages=[])
    monkeypatch.setattr(
        "backend.app.api.routers.conversations._enforce_ask_palate_entitlement",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(ConversationalIntelligenceService, "get_session", lambda self, **kwargs: session)
    monkeypatch.setattr(ConversationalIntelligenceService, "_resolve_published", lambda *args: (
        SimpleNamespace(id=menu_id, name="Test"), SimpleNamespace(id=menu_id),
        SimpleNamespace(id=uuid4(), revision_number=1), _build_test_menu(), None,
    ))
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/public/restaurants/test/conversations/messages" + suffix,
            headers={"X-Palate-Session-Token": "fixture"},
            json={"message": "Plan dinner for three with peanut allergies"},
        )
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert "retry" in response.json()["detail"].lower()
    assert "browse the menu" in response.json()["detail"].lower()
    assert "recommendations" not in response.json()
    assert not session.messages


def test_staging_api_denies_direct_requests_without_proxy_token(monkeypatch):
    monkeypatch.setenv("PALATE_STAGING_PROXY_TOKEN", "test-token-for-restricted-staging")
    app = create_app(settings=Settings(_env_file=None))

    @app.get("/staging-test")
    def staging_test():
        return {"ok": True}

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        denied = client.get("/staging-test")
        assert denied.status_code == 403
        assert denied.headers["cache-control"] == "no-store"
        assert client.get("/staging-test", headers={
            "X-Palate-Staging-Proxy-Token": "test-token-for-restricted-staging",
        }).json() == {"ok": True}


def test_readiness_reports_database_outage_without_details():
    from sqlalchemy.exc import OperationalError

    def fail(_):
        raise OperationalError("private statement", {}, RuntimeError("private connection detail"))

    session = SimpleNamespace(execute=fail, close=lambda: None)
    app = create_app(settings=Settings(_env_file=None), session_factory=lambda: session)
    with TestClient(app) as client:
        response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["detail"] == "Database is unavailable."
