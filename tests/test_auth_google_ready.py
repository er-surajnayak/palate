"""google_oauth_ready must reflect the Supabase Google provider, not just config."""

from __future__ import annotations

import httpx

from backend.app.auth.supabase_auth_client import SupabaseAuthClient


def _client(handler) -> SupabaseAuthClient:
    return SupabaseAuthClient(
        "https://example.supabase.co",
        "anon-key-for-tests",
        transport=httpx.MockTransport(handler),
    )


def test_google_enabled_when_settings_say_so():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/auth/v1/settings"
        assert request.headers["apikey"] == "anon-key-for-tests"
        return httpx.Response(200, json={"external": {"google": True, "email": True}})

    assert _client(handler).google_provider_enabled() is True


def test_google_disabled_when_provider_off():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"external": {"google": False, "email": True}})

    assert _client(handler).google_provider_enabled() is False


def test_google_not_ready_on_http_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"msg": "boom"})

    assert _client(handler).google_provider_enabled() is False


def test_google_not_ready_on_network_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    assert _client(handler).google_provider_enabled() is False


def test_google_ready_result_is_cached():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, json={"external": {"google": True}})

    client = _client(handler)
    assert client.google_provider_enabled() is True
    assert client.google_provider_enabled() is True
    assert calls["n"] == 1
