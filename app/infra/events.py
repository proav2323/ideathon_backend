"""Real-time Server-Sent Events (SSE) broadcaster."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Any, AsyncGenerator


class EventBroadcaster:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._history: list[dict[str, Any]] = []

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    def publish(self, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
        event = {
            "type": event_type,
            "data": data,
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        self._history.insert(0, event)
        self._history = self._history[:50]
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        for queue in self._subscribers:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                dead.append(queue)
        for queue in dead:
            self._subscribers.discard(queue)
        return event

    async def stream(self, heartbeat_seconds: int = 15) -> AsyncGenerator[str, None]:
        queue = self.subscribe()
        try:
            # Initial connection event
            yield f"event: connected\ndata: {json.dumps({'status': 'live', 'subscribers': len(self._subscribers)})}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
                    yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    yield f"event: heartbeat\ndata: {json.dumps({'timestamp': dt.datetime.now(dt.timezone.utc).isoformat()})}\n\n"
        finally:
            self.unsubscribe(queue)

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        return list(self._history[:limit])


event_broadcaster = EventBroadcaster()
