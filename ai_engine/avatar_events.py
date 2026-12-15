"""Backend Avatar Event API bus for 3D Avatar animation synchronization (polling & SSE).

Canonical states:
  idle, listening, thinking, planning, awaiting_approval, executing,
  speaking, completed, failed, paused, waiting_for_user
"""

from __future__ import annotations

import asyncio
import json
import secrets
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Literal

from pydantic import BaseModel, Field

AvatarState = Literal[
    "idle",
    "listening",
    "thinking",
    "planning",
    "awaiting_approval",
    "executing",
    "speaking",
    "completed",
    "failed",
    "paused",
    "waiting_for_user",
]

CANONICAL_AVATAR_STATES: tuple[str, ...] = (
    "idle",
    "listening",
    "thinking",
    "planning",
    "awaiting_approval",
    "executing",
    "speaking",
    "completed",
    "failed",
    "paused",
    "waiting_for_user",
)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class AvatarEvent(BaseModel):
    """Structured avatar animation event emitted by AURA backend subsystems."""

    event_id: str
    session_id: str
    state: AvatarState
    status_message: str = ""
    progress_percent: int = Field(default=0, ge=0, le=100)
    task_id: str | None = None
    step_index: int | None = None
    total_steps: int | None = None
    execution_result: dict[str, Any] | None = None
    timestamp: str


class AvatarStateUpdateRequest(BaseModel):
    """Request allowing frontend/voice pipeline to publish client avatar states."""

    session_id: str = Field(default="default-session", min_length=1, max_length=128)
    state: AvatarState
    status_message: str = Field(default="", max_length=300)
    progress_percent: int = Field(default=0, ge=0, le=100)
    task_id: str | None = None


class AvatarEventBus:
    """Thread-safe event hub supporting polling and Server-Sent Events (SSE)."""

    def __init__(self, maxlen: int = 200) -> None:
        self._lock = threading.Lock()
        self._events: deque[AvatarEvent] = deque(maxlen=maxlen)
        self._latest_by_session: dict[str, AvatarEvent] = {}
        self._subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[AvatarEvent]]] = []

    def emit(
        self,
        *,
        session_id: str,
        state: AvatarState,
        status_message: str = "",
        progress_percent: int = 0,
        task_id: str | None = None,
        step_index: int | None = None,
        total_steps: int | None = None,
        execution_result: dict[str, Any] | None = None,
    ) -> AvatarEvent:
        """Emit a validated avatar event and push to SSE subscribers."""
        evt = AvatarEvent(
            event_id=f"avt_{secrets.token_hex(6)}",
            session_id=session_id,
            state=state,
            status_message=status_message,
            progress_percent=max(0, min(100, progress_percent)),
            task_id=task_id,
            step_index=step_index,
            total_steps=total_steps,
            execution_result=execution_result,
            timestamp=_utc_iso(),
        )
        with self._lock:
            self._events.appendleft(evt)
            self._latest_by_session[session_id] = evt
            subs = list(self._subscribers)

        for loop, queue in subs:
            if not loop.is_closed():
                loop.call_soon_threadsafe(queue.put_nowait, evt)
        return evt

    def get_state(self, session_id: str | None = None) -> AvatarEvent:
        """Return latest state for session_id (or global latest/default idle)."""
        with self._lock:
            if session_id and session_id in self._latest_by_session:
                return self._latest_by_session[session_id]
            if self._events:
                return self._events[0]
        return AvatarEvent(
            event_id="avt_initial",
            session_id=session_id or "default-session",
            state="idle",
            status_message="AURA ready",
            progress_percent=0,
            timestamp=_utc_iso(),
        )

    def list_events(self, *, session_id: str | None = None, limit: int = 50) -> list[AvatarEvent]:
        """Return recent avatar events (newest first), optionally scoped by session."""
        with self._lock:
            items = list(self._events)
        if session_id:
            items = [e for e in items if e.session_id == session_id]
        return items[: max(1, min(limit, 200))]

    async def stream(self, session_id: str | None = None) -> AsyncIterator[str]:
        """Yield Server-Sent Events (SSE) payloads cleanly."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[AvatarEvent] = asyncio.Queue()
        sub = (loop, queue)
        with self._lock:
            self._subscribers.append(sub)

        try:
            initial = self.get_state(session_id)
            yield f"event: avatar_state\ndata: {json.dumps(initial.model_dump())}\n\n"
            while True:
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                    if session_id and evt.session_id != session_id:
                        continue
                    yield f"event: avatar_state\ndata: {json.dumps(evt.model_dump())}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            with self._lock:
                if sub in self._subscribers:
                    self._subscribers.remove(sub)
