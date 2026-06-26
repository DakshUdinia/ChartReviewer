from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)


class EventBus:
    def __init__(self) -> None:
        self._queues: set[asyncio.Queue] = set()
        self._listeners: list[Callable[[Any], None]] = []

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._queues.discard(q)

    def add_listener(self, cb: Callable[[Any], None]) -> None:
        self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[Any], None]) -> None:
        try:
            self._listeners.remove(cb)
        except ValueError:
            pass

    def publish(self, event: Any) -> None:
        if hasattr(event, "as_dict"):
            d = event.as_dict()
        elif isinstance(event, dict):
            d = event
        else:
            logger.warning("EventBus.publish: unknown event type %s", type(event))
            return

        for q in list(self._queues):
            try:
                q.put_nowait(d)
            except asyncio.QueueFull:
                pass

        for cb in list(self._listeners):
            try:
                cb(event)
            except Exception as exc:
                logger.warning("EventBus listener error: %s", exc)
