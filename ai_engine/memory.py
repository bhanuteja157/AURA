"""Anonymous in-memory session store without mandatory login."""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from ai_engine.schemas import DiscStyle, LanguageCode, ScreeningProgress


@dataclass
class AnonymousSession:
    """Ephemeral session memory keyed by anonymous session_id."""

    session_id: str
    language: LanguageCode = "en"
    disc_style: DiscStyle = "S"
    preferred_verbosity: Literal["concise", "balanced", "detailed"] = "concise"
    bace_barriers: list[str] = field(default_factory=list)
    emotional_concerns: list[str] = field(default_factory=list)
    practical_stressors: list[str] = field(default_factory=list)
    style_feedback_notes: list[str] = field(default_factory=list)
    intake_answers: dict[str, str] = field(default_factory=dict)
    intake_step_index: int = 0
    asked_followups: list[str] = field(default_factory=list)
    recommended_activities: list[str] = field(default_factory=list)
    active_topic: str | None = None
    last_user_intent: str | None = None
    clarification_pending: dict[str, Any] | None = None
    cloud_ai_consent: bool = False
    cloud_consent_recorded_at: str | None = None
    screening: ScreeningProgress | None = None
    previous_interaction_id: str | None = None
    messages: list[dict[str, str]] = field(default_factory=list)
    pending_desktop_task_id: str | None = None
    pending_approval_token: str | None = None
    pending_handoff_draft_id: str | None = None
    latest_safebridge_activity_id: str | None = None
    waiting_room_stage_index: int = 0
    active_page: str = "talk"
    discovered_provider_ids: list[str] = field(default_factory=list)
    last_provider_filters: dict[str, Any] = field(default_factory=dict)
    pending_confirmation: dict[str, Any] | None = None
    selected_provider_id: str | None = None
    active_appointment_id: str | None = None
    turn_count: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


class AnonymousSessionMemory:
    """Thread-safe anonymous session store supporting multi-turn continuity."""

    def __init__(self, max_turns_stored: int = 20) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, AnonymousSession] = {}
        self._max_turns = max_turns_stored

    def get_or_create(self, session_id: str | None = None) -> AnonymousSession:
        """Return existing session or create a fresh anonymous session."""
        sid = (session_id or "").strip() or f"anon_{secrets.token_hex(6)}"
        with self._lock:
            sess = self._sessions.get(sid)
            if sess is None:
                sess = AnonymousSession(session_id=sid)
                self._sessions[sid] = sess
            return sess

    def get(self, session_id: str) -> AnonymousSession | None:
        with self._lock:
            return self._sessions.get(session_id)

    def append_turn(
        self,
        session_id: str,
        *,
        user_text: str,
        reply_text: str,
        interaction_id: str | None = None,
    ) -> None:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                return
            sess.turn_count += 1
            sess.updated_at = now_iso
            if interaction_id:
                sess.previous_interaction_id = interaction_id
            sess.messages.append({"role": "user", "text": user_text[:500]})
            sess.messages.append({"role": "assistant", "text": reply_text[:800]})
            if len(sess.messages) > self._max_turns * 2:
                sess.messages = sess.messages[-self._max_turns * 2 :]

    def export_snapshot(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            sess = self._sessions.get(session_id)
            if sess is None:
                return None
            return {
                "session_id": sess.session_id,
                "anonymous_mode": True,
                "language": sess.language,
                "disc_style": sess.disc_style,
                "preferred_verbosity": sess.preferred_verbosity,
                "bace_barriers": list(sess.bace_barriers),
                "emotional_concerns": list(sess.emotional_concerns),
                "practical_stressors": list(sess.practical_stressors),
                "recommended_activities": list(sess.recommended_activities),
                "active_topic": sess.active_topic,
                "cloud_ai_consent": sess.cloud_ai_consent,
                "cloud_consent_recorded_at": sess.cloud_consent_recorded_at,
                "intake_answers": dict(sess.intake_answers),
                "intake_step_index": sess.intake_step_index,
                "screening": sess.screening.model_dump() if sess.screening else None,
                "pending_desktop_task_id": sess.pending_desktop_task_id,
                "waiting_room_stage_index": sess.waiting_room_stage_index,
                "turn_count": sess.turn_count,
                "messages": list(sess.messages),
                "created_at": sess.created_at,
                "updated_at": sess.updated_at,
            }
