"""Env-gated unhandled-error alerting hook (generic webhook, no paid signup).

Set ``PALATE_ERROR_ALERT_WEBHOOK_URL`` to any HTTPS webhook that accepts a
JSON POST (for example a free Slack/Discord incoming webhook or a self-hosted
receiver). When the variable is unset or blank this module is a strict no-op:
no network call is made and request handling is unchanged.

Payloads are deliberately minimal and sanitized: service, environment,
request id, HTTP method, route template, status code, exception class name
and timestamp. Exception messages, stack traces, headers, bodies, query
strings and concrete URL paths (which can carry session tokens) are never
sent. Alert delivery is fire-and-forget with a short timeout, a per
route+error cooldown, and every delivery failure is swallowed so alerting
can never break or delay the API response.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import time
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

import httpx

logger = logging.getLogger(__name__)

# Sender signature: (url, payload, timeout_seconds) -> awaitable.
AlertSender = Callable[[str, dict[str, Any], float], Awaitable[None]]


async def _httpx_sender(url: str, payload: dict[str, Any], timeout_seconds: float) -> None:
    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        response = await client.post(url, json=payload)
        response.raise_for_status()


def _is_allowed_webhook_url(url: str) -> bool:
    """HTTPS anywhere; plain HTTP only for loopback (local receivers/tests)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme == "https" and parts.hostname:
        return True
    return parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1", "::1"}


class ErrorAlerter:
    """Fire-and-forget webhook alerter for unhandled (500) API errors."""

    def __init__(
        self,
        webhook_url: str = "",
        *,
        environment: str = "local",
        timeout_seconds: float = 2.0,
        cooldown_seconds: float = 60.0,
        sender: AlertSender | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        cleaned = (webhook_url or "").strip()
        self._url = cleaned if cleaned and _is_allowed_webhook_url(cleaned) else ""
        if cleaned and not self._url:
            # Never log the URL itself; it may embed a webhook secret.
            logger.warning(
                "PALATE_ERROR_ALERT_WEBHOOK_URL is set but not an allowed "
                "HTTPS (or loopback HTTP) URL; error alerting disabled."
            )
        self._environment = environment
        self._timeout = max(0.1, float(timeout_seconds))
        self._cooldown = max(0.0, float(cooldown_seconds))
        self._sender: AlertSender = sender or _httpx_sender
        self._clock = clock
        self._last_sent: dict[str, float] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    @classmethod
    def from_settings(cls, settings: Any) -> "ErrorAlerter":
        return cls(
            getattr(settings, "palate_error_alert_webhook_url", "") or "",
            environment=getattr(settings, "palate_env", "local") or "local",
            timeout_seconds=getattr(settings, "palate_error_alert_timeout_seconds", 2.0),
            cooldown_seconds=getattr(settings, "palate_error_alert_cooldown_seconds", 60.0),
        )

    @property
    def enabled(self) -> bool:
        return bool(self._url)

    def build_payload(
        self,
        *,
        request_id: str | None,
        method: str,
        route_template: str | None,
        error_type: str,
        status_code: int = 500,
    ) -> dict[str, Any]:
        route = route_template or "unknown"
        summary = (
            f"Palate API unhandled error: {error_type} on {method} {route} "
            f"(env={self._environment}, request_id={request_id or 'unknown'})"
        )
        return {
            # `text` (Slack) and `content` (Discord) make free incoming
            # webhooks work with zero extra setup; structured fields serve
            # generic/self-hosted receivers.
            "text": summary,
            "content": summary,
            "event": "palate.unhandled_error",
            "service": "palate-api",
            "environment": self._environment,
            "request_id": request_id,
            "method": method,
            "route": route,
            "status_code": status_code,
            "error_type": error_type,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
        }

    def notify_unhandled_error(
        self,
        *,
        request_id: str | None,
        method: str,
        route_template: str | None,
        error_type: str,
        status_code: int = 500,
    ) -> bool:
        """Schedule an alert without blocking; returns True if scheduled.

        No-op (False) when unconfigured, inside the cooldown window for the
        same route+error, or when no event loop is running.
        """
        if not self._url:
            return False
        key = f"{method} {route_template or 'unknown'} {error_type}"
        now = self._clock()
        last = self._last_sent.get(key)
        if last is not None and now - last < self._cooldown:
            return False
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False
        self._last_sent[key] = now
        payload = self.build_payload(
            request_id=request_id,
            method=method,
            route_template=route_template,
            error_type=error_type,
            status_code=status_code,
        )
        task = loop.create_task(self._deliver(payload))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return True

    async def _deliver(self, payload: dict[str, Any]) -> None:
        try:
            await self._sender(self._url, payload, self._timeout)
        except Exception as exc:  # alerting must never surface to requests
            logger.warning("Error alert webhook delivery failed (%s).", type(exc).__name__)
