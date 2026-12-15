"""Per-run event bus with durable sequencing and fan-out.

Every event is persisted before it is delivered, so a client that reconnects
with ``Last-Event-ID`` can replay exactly what it missed. Delivery is
best-effort by design: a slow browser must never stall a research run.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

from .db import Store
from .models import AgentEvent


class EventBus:
    def __init__(self, store: Store, *, queue_size: int = 512):
        self.store = store
        self.queue_size = queue_size
        self._subscribers: dict[str, set[asyncio.Queue[AgentEvent]]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def publish(
        self,
        run_id: str,
        *,
        type: str,
        agent: str = "NEXUS",
        status: str = "running",
        message: str = "",
        data: dict[str, Any] | None = None,
    ) -> AgentEvent:
        event = AgentEvent(
            run_id=run_id, type=type, agent=agent, status=status,
            message=message, data=data,
        )
        event.seq = await self.store.append_event(event)

        targets = list(self._subscribers.get(run_id, ()))
        if run_id != "*":
            targets += list(self._subscribers.get("*", ()))

        for queue in targets:
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass
        return event

    async def subscribe(self, run_id: str) -> asyncio.Queue[AgentEvent]:
        queue: asyncio.Queue[AgentEvent] = asyncio.Queue(maxsize=self.queue_size)
        async with self._lock:
            self._subscribers[run_id].add(queue)
        return queue

    async def unsubscribe(self, run_id: str, queue: asyncio.Queue[AgentEvent]) -> None:
        async with self._lock:
            subscribers = self._subscribers.get(run_id)
            if not subscribers:
                return
            subscribers.discard(queue)
            if not subscribers:
                self._subscribers.pop(run_id, None)

    async def replay(self, run_id: str, after_seq: int = 0, limit: int = 500) -> list[AgentEvent]:
        return await self.store.get_events(run_id, after_seq=after_seq, limit=limit)

    def subscriber_count(self, run_id: str) -> int:
        return len(self._subscribers.get(run_id, ()))
