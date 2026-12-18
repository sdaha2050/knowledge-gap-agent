"""Minimal in-memory asyncio pub/sub used by the SSE endpoint (/api/stream).

Every SSE client gets its own bounded queue; slow clients drop events rather
than slowing the pipeline down.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Set

from pydantic import BaseModel


class EventBus:
    def __init__(self, maxsize: int = 500) -> None:
        self._subs: Set[asyncio.Queue] = set()
        self._maxsize = maxsize
        self.published = 0

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=self._maxsize)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    @property
    def subscriber_count(self) -> int:
        return len(self._subs)

    def publish(self, event: str, data: Any) -> None:
        if isinstance(data, BaseModel):
            data = data.model_dump(mode="json")
        payload = f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"
        self.published += 1
        for q in list(self._subs):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass  # drop for slow consumer


bus = EventBus()
