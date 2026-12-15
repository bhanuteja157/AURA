"""Thread-safe event bus for session timers, de-escalation, and task updates."""

from __future__ import annotations

import secrets
import threading
from collections import deque
from typing import Any

from desktop_agent.config import MAX_EVENT_ITEMS
from desktop_agent.safety import format_utc, utc_now
from desktop_agent.schemas import EventRecord


class EventBus:
    """In-memory event stream for Ananya's frontend and integration polling."""

    def __init__(self, maxlen: int = MAX_EVENT_ITEMS) -> None:
        self._lock = threading.Lock()
        self._events: deque[EventRecord] = deque(maxlen=maxlen)

    def emit(
        self,
        *,
        event_type: str,
        category: str,
        message: str,
        voice_text: str | None = None,
        task_id: str | None = None,
        session_id: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> EventRecord:
        """Record and return a structured timestamped event."""
        event = EventRecord(
            event_id=f"evt_{secrets.token_hex(6)}",
            event_type=event_type,
            category=category,
            message=message,
            voice_text=voice_text or message,
            task_id=task_id,
            session_id=session_id,
            data=data or {},
            timestamp=format_utc(utc_now()),
        )
        with self._lock:
            self._events.appendleft(event)
        return event

    def recent(self, limit: int = 50, category: str | None = None) -> list[EventRecord]:
        """Return most recent events, optionally filtered by category."""
        with self._lock:
            items = list(self._events)
        if category:
            items = [e for e in items if e.category == category]
        return items[: max(1, min(limit, MAX_EVENT_ITEMS))]
