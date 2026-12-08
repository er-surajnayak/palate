"""Configurable sliding-window rate limiter for ingestion and sensitive endpoints."""

from __future__ import annotations

from collections import defaultdict, deque
import threading
import time

from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-key sliding-window rate limiter."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 60) -> None:
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1, window_seconds)
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._hits[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Please retry shortly.",
                )
            dq.append(now)


def rate_limit_ingestion(request: Request) -> None:
    limiter: SlidingWindowRateLimiter | None = getattr(request.app.state, "ingest_rate_limiter", None)
    if limiter is None:
        return
    client_host = request.client.host if request.client else "unknown"
    restaurant_id = request.path_params.get("restaurant_id", "global")
    limiter.check(f"ingest:{restaurant_id}:{client_host}")
