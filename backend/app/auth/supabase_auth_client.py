"""Supabase Auth client wrapper for email/password, recovery, verification, refresh, and OAuth readiness."""

from __future__ import annotations

import time
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx


class AuthClientError(RuntimeError):
    """Raised when the upstream auth provider rejects a request."""


class AuthProviderClient(Protocol):
    def sign_up(self, email: str, password: str, full_name: str | None = None, redirect_to: str | None = None) -> dict[str, Any]: ...
    def sign_in_with_password(self, email: str, password: str) -> dict[str, Any]: ...
    def refresh_session(self, refresh_token: str) -> dict[str, Any]: ...
    def recover_password(self, email: str, redirect_to: str | None = None) -> dict[str, Any]: ...
    def get_google_oauth_url(self, redirect_to: str) -> str: ...
    def google_provider_enabled(self) -> bool: ...


class SupabaseAuthClient:
    """Thin HTTP client for Supabase GoTrue endpoints (never exposes service-role keys)."""

    def __init__(
        self,
        supabase_url: str,
        anon_key: str,
        timeout_seconds: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = f"{supabase_url.rstrip('/')}/auth/v1"
        self.anon_key = anon_key
        self.timeout_seconds = timeout_seconds
        self._transport = transport
        self._google_ready_cache: tuple[float, bool] | None = None

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self.anon_key,
            "Content-Type": "application/json",
        }

    def _post(self, path: str, json_body: dict[str, Any]) -> dict[str, Any]:
        with httpx.Client(timeout=self.timeout_seconds, transport=self._transport) as client:
            resp = client.post(f"{self.base_url}{path}", headers=self._headers(), json=json_body)
        if resp.status_code >= 400:
            raise AuthClientError(f"Auth provider error ({resp.status_code}): {resp.text}")
        return resp.json() if resp.text else {}

    def sign_up(
        self, email: str, password: str, full_name: str | None = None, redirect_to: str | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"email": email, "password": password}
        if full_name:
            body["data"] = {"full_name": full_name}
        path = "/signup"
        if redirect_to:
            path += "?" + urlencode({"redirect_to": redirect_to})
        return self._post(path, body)

    def sign_in_with_password(self, email: str, password: str) -> dict[str, Any]:
        return self._post("/token?grant_type=password", {"email": email, "password": password})

    def refresh_session(self, refresh_token: str) -> dict[str, Any]:
        return self._post("/token?grant_type=refresh_token", {"refresh_token": refresh_token})

    def recover_password(self, email: str, redirect_to: str | None = None) -> dict[str, Any]:
        path = "/recover"
        if redirect_to:
            path += "?" + urlencode({"redirect_to": redirect_to})
        return self._post(path, {"email": email})

    def get_google_oauth_url(self, redirect_to: str) -> str:
        qs = urlencode({"provider": "google", "redirect_to": redirect_to})
        return f"{self.base_url}/authorize?{qs}"

    def sign_out(self, access_token: str) -> None:
        headers = {**self._headers(), "Authorization": f"Bearer {access_token}"}
        with httpx.Client(timeout=self.timeout_seconds, transport=self._transport) as client:
            client.post(f"{self.base_url}/logout", headers=headers)


    def google_provider_enabled(self) -> bool:
        """True only when the Google provider is actually enabled in Supabase.

        Checks GoTrue ``GET /auth/v1/settings`` (``external.google``) with the
        anon apikey, short timeout, 60s cache, safe fallback to False. Merely
        having SUPABASE_URL/anon key configured does not prove Google works.
        """
        now = time.monotonic()
        if self._google_ready_cache and now - self._google_ready_cache[0] < 60.0:
            return self._google_ready_cache[1]
        ready = False
        try:
            with httpx.Client(
                timeout=min(3.0, self.timeout_seconds), transport=self._transport
            ) as client:
                resp = client.get(f"{self.base_url}/settings", headers=self._headers())
            if resp.status_code == 200:
                external = resp.json().get("external") or {}
                ready = bool(external.get("google"))
        except Exception:
            ready = False
        self._google_ready_cache = (now, ready)
        return ready
