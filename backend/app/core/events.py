"""In-process async event bus for Server-Sent Events (SSE) live updates."""

import asyncio
from datetime import datetime, timezone
import json
from typing import Any


class EventBus:
    """Publish organization-scoped real-time events to subscribed SSE clients."""

    def __init__(self) -> None:
        self._subscribers: set[tuple[str | None, asyncio.Queue[str]]] = set()

    def subscribe(self, org_id: str | None = None) -> asyncio.Queue[str]:
        """Register a subscriber queue for an organization (or all if None)."""
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=100)
        self._subscribers.add((org_id, queue))
        return queue

    def unsubscribe(self, org_id: str | None, queue: asyncio.Queue[str]) -> None:
        """Remove a subscriber queue."""
        self._subscribers.discard((org_id, queue))

    def publish(self, event_type: str, payload: dict[str, Any], org_id: str | None = None) -> None:
        """Broadcast an event non-blockingly to matching active SSE queues."""
        envelope = json.dumps(
            {
                "type": event_type,
                "org_id": org_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": payload,
            }
        )
        for sub_org, queue in list(self._subscribers):
            if sub_org is not None and org_id is not None and sub_org != org_id:
                continue
            try:
                queue.put_nowait(envelope)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                    queue.put_nowait(envelope)
                except asyncio.QueueEmpty:
                    pass


event_bus = EventBus()
