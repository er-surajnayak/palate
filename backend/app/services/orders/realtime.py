"""In-process asyncio pub/sub broker for real-time order synchronization across Chef KDS & Owner."""

from __future__ import annotations

import asyncio
from collections import defaultdict
import threading
from typing import Any
import uuid


class OrderEventBroker:
    """Thread-safe per-restaurant fan-out broker for SSE clients (Chef & Owner sessions)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = defaultdict(set)

    def subscribe(self, restaurant_id: uuid.UUID) -> asyncio.Queue[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=128)
        key = str(restaurant_id)
        with self._lock:
            self._subscribers[key].add((loop, queue))
        return queue

    def unsubscribe(self, restaurant_id: uuid.UUID, queue: asyncio.Queue[dict[str, Any]]) -> None:
        key = str(restaurant_id)
        with self._lock:
            subs = self._subscribers.get(key)
            if not subs:
                return
            to_remove = [pair for pair in subs if pair[1] is queue]
            for pair in to_remove:
                subs.discard(pair)
            if not subs:
                self._subscribers.pop(key, None)

    def publish(self, restaurant_id: uuid.UUID, event: dict[str, Any]) -> None:
        """Fan out an order event safely from either sync worker threads or async coroutines."""
        key = str(restaurant_id)
        with self._lock:
            targets = list(self._subscribers.get(key, ()))
        for loop, queue in targets:
            if loop.is_closed():
                continue

            def _enqueue(q: asyncio.Queue = queue, payload: dict[str, Any] = event) -> None:
                try:
                    q.put_nowait(payload)
                except asyncio.QueueFull:
                    try:
                        q.get_nowait()
                        q.put_nowait(payload)
                    except (asyncio.QueueEmpty, asyncio.QueueFull):
                        pass

            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                _enqueue()
            else:
                try:
                    loop.call_soon_threadsafe(_enqueue)
                except RuntimeError:
                    pass
