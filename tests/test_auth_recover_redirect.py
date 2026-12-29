"""Recovery/signup redirect_to: forwarded to GoTrue only for allowlisted origins+paths."""

from __future__ import annotations

from types import SimpleNamespace

import httpx

from backend.app.api.routers.auth import _validated_redirect
from backend.app.auth.supabase_auth_client import SupabaseAuthClient


def _request(origins: str):
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace(palate_cors_origins=origins)))
    )


ORIGINS = "https://palate-staging.nayaklabs-ai.workers.dev,http://localhost:3000"


def test_allowlisted_reset_password_redirect_passes():
    url = "https://palate-staging.nayaklabs-ai.workers.dev/reset-password"
    assert _validated_redirect(_request(ORIGINS), url) == url


def test_foreign_origin_rejected():
    assert _validated_redirect(_request(ORIGINS), "https://evil.example/reset-password") is None


def test_wrong_path_and_query_rejected():
    req = _request(ORIGINS)
    assert _validated_redirect(req, "https://palate-staging.nayaklabs-ai.workers.dev/dashboard") is None
    assert (
        _validated_redirect(req, "https://palate-staging.nayaklabs-ai.workers.dev/reset-password?next=/x")
        is None
    )
    assert _validated_redirect(req, None) is None


def test_recover_forwards_redirect_to_gotrue():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["redirect_to"] = request.url.params.get("redirect_to")
        return httpx.Response(200, json={})

    client = SupabaseAuthClient(
        "https://example.supabase.co", "anon-key-for-tests", transport=httpx.MockTransport(handler)
    )
    client.recover_password("owner@example.com", "https://app.example/reset-password")
    assert seen == {"path": "/auth/v1/recover", "redirect_to": "https://app.example/reset-password"}
