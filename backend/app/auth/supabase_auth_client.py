"""Supabase Auth client wrapper for email/password, recovery, verification, refresh, and OAuth readiness."""

from __future__ import annotations

from typing import Any, Protocol
from urllib.parse import urlencode

import httpx


class AuthClientError(RuntimeError):
    """Raised when the upstream auth provider rejects a request."""


class AuthProviderClient(Protocol):
    def sign_up(self, email: str, password: str, full_name: str | None = None) -> dict[str, Any]: ...
    def sign_in_with_password(self, email: str, password: str) -> dict[str, Any]: ...
    def refresh_session(self, refresh_token: str) -> dict[str, Any]: ...
    def recover_password(self, email: str) -> dict[str, Any]: ...
    def get_google_oauth_url(self, redirect_to: str) -> str: ...


class SupabaseAuthClient:
    """Thin HTTP client for Supabase GoTrue endpoints (never exposes service-role keys)."""

    def __init__(self, supabase_url: str, anon_key: str, timeout_seconds: float = 10.0) -> None:
        self.base_url = f"{supabase_url.rstrip('/')}/auth/v1"
        self.anon_key = anon_key
        self.timeout_seconds = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self.anon_key,
            "Content-Type": "application/json",
        }

    def _post(self, path: str, json_body: dict[str, Any]) -> dict[str, Any]:
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(f"{self.base_url}{path}", headers=self._headers(), json=json_body)
        if resp.status_code >= 400:
            raise AuthClientError(f"Auth provider error ({resp.status_code}): {resp.text}")
        return resp.json() if resp.text else {}

    def sign_up(self, email: str, password: str, full_name: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"email": email, "password": password}
        if full_name:
            body["data"] = {"full_name": full_name}
        return self._post("/signup", body)

    def sign_in_with_password(self, email: str, password: str) -> dict[str, Any]:
        return self._post("/token?grant_type=password", {"email": email, "password": password})

    def refresh_session(self, refresh_token: str) -> dict[str, Any]:
        return self._post("/token?grant_type=refresh_token", {"refresh_token": refresh_token})

    def recover_password(self, email: str) -> dict[str, Any]:
        return self._post("/recover", {"email": email})

    def get_google_oauth_url(self, redirect_to: str) -> str:
        qs = urlencode({"provider": "google", "redirect_to": redirect_to})
        return f"{self.base_url}/authorize?{qs}"

    def sign_out(self, access_token: str) -> None:
        headers = {**self._headers(), "Authorization": f"Bearer {access_token}"}
        with httpx.Client(timeout=self.timeout_seconds) as client:
            client.post(f"{self.base_url}/logout", headers=headers)
