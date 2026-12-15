"""Intelligent Session Management: focus tracking, 30-45 min break advice, and audible break timers."""

from __future__ import annotations

import threading
import time
from typing import Callable

from desktop_agent.config import (
    DEFAULT_BREAK_DURATION_MINUTES,
    DEFAULT_BREAK_RECOMMEND_MINUTES,
    MAX_BREAK_RECOMMEND_MINUTES,
    MIN_BREAK_RECOMMEND_MINUTES,
)
from desktop_agent.events import EventBus
from desktop_agent.safety import SafetyPolicyError, format_utc, utc_now
from desktop_agent.schemas import SessionStatusResponse


def play_gentle_chime() -> None:
    """Play a gentle multi-tone audible chime on Windows without failing headless environments."""
    try:
        import winsound

        winsound.Beep(587, 180)
        winsound.Beep(784, 240)
    except Exception:
        try:
            import winsound

            winsound.MessageBeep(winsound.MB_OK)
        except Exception:
            pass


class SessionManager:
    """Tracks focus duration, break recommendations, pause/resume timers, and single audible reminders."""

    def __init__(
        self,
        event_bus: EventBus,
        *,
        clock: Callable[[], float] = time.monotonic,
        sound_player: Callable[[], None] = play_gentle_chime,
        enable_background_monitor: bool = True,
    ) -> None:
        self._event_bus = event_bus
        self._clock = clock
        self._sound_player = sound_player
        self._lock = threading.Lock()
        self._stop_monitor = threading.Event()

        self._session_id: str = "default-session"
        self._state: str = "idle"
        self._recommend_minutes: int = DEFAULT_BREAK_RECOMMEND_MINUTES
        self._break_duration_seconds: int = DEFAULT_BREAK_DURATION_MINUTES * 60

        self._accumulated_active_seconds: float = 0.0
        self._active_started_mono: float | None = None
        self._break_recommended_emitted: bool = False

        self._break_remaining_seconds: float = 0.0
        self._break_started_mono: float | None = None
        self._paused_from_state: str | None = None

        self._conversation_paused: bool = False
        self._awaiting_patient_response: bool = False
        self._audible_reminder_played: bool = False
        self._reminder_count: int = 0
        self._reminder_suppressed_no_response: bool = False

        self._monitor_thread: threading.Thread | None = None
        if enable_background_monitor:
            self._monitor_thread = threading.Thread(
                target=self._monitor_loop,
                name="aura-session-monitor",
                daemon=True,
            )
            self._monitor_thread.start()

    def shutdown(self) -> None:
        """Stop the background monitor thread cleanly."""
        self._stop_monitor.set()

    def _monitor_loop(self) -> None:
        while not self._stop_monitor.wait(timeout=0.5):
            try:
                self.tick()
            except Exception:
                pass

    def _current_active_seconds_unlocked(self, now: float) -> float:
        if self._state == "active" and self._active_started_mono is not None:
            return self._accumulated_active_seconds + max(0.0, now - self._active_started_mono)
        return self._accumulated_active_seconds

    def _current_break_remaining_unlocked(self, now: float) -> float:
        if self._state == "on_break" and self._break_started_mono is not None:
            elapsed = max(0.0, now - self._break_started_mono)
            return max(0.0, self._break_remaining_seconds - elapsed)
        return max(0.0, self._break_remaining_seconds)

    def tick(self) -> None:
        """Advance timer state, trigger break recommendation or single audible reminder."""
        now = self._clock()
        play_chime = False
        emit_break_rec = False
        emit_break_ended = False
        session_id = ""
        elapsed_min = 0.0

        with self._lock:
            session_id = self._session_id
            if self._state == "active":
                active_secs = self._current_active_seconds_unlocked(now)
                threshold_secs = self._recommend_minutes * 60
                if active_secs >= threshold_secs and not self._break_recommended_emitted:
                    self._break_recommended_emitted = True
                    emit_break_rec = True
                    elapsed_min = round(active_secs / 60.0, 1)

            elif self._state == "on_break":
                remaining = self._current_break_remaining_unlocked(now)
                if remaining <= 0.0:
                    self._break_remaining_seconds = 0.0
                    self._break_started_mono = None
                    self._state = "awaiting_patient_response"
                    self._conversation_paused = True
                    self._awaiting_patient_response = True
                    if not self._audible_reminder_played:
                        self._audible_reminder_played = True
                        self._reminder_count += 1
                        play_chime = True
                        emit_break_ended = True

            elif self._state == "awaiting_patient_response":
                if self._audible_reminder_played:
                    self._reminder_suppressed_no_response = True

        if emit_break_rec:
            msg = (
                f"You have been active for {elapsed_min} minutes. "
                "A calm 5-minute break is recommended whenever you are ready."
            )
            self._event_bus.emit(
                event_type="break_recommended",
                category="session_timer",
                message=msg,
                voice_text=msg,
                session_id=session_id,
                data={"elapsed_minutes": elapsed_min, "recommended_break_minutes": 5},
            )

        if play_chime:
            self._sound_player()

        if emit_break_ended:
            msg = (
                "Your 5-minute break has ended. Take your time — reply whenever you are ready to resume."
            )
            self._event_bus.emit(
                event_type="break_ended_audible",
                category="session_timer",
                message=msg,
                voice_text=msg,
                session_id=session_id,
                data={"audible_reminder_played": True, "awaiting_patient_response": True},
            )

    def start_session(
        self,
        *,
        session_id: str = "default-session",
        recommend_break_after_minutes: int = DEFAULT_BREAK_RECOMMEND_MINUTES,
        break_duration_minutes: int = DEFAULT_BREAK_DURATION_MINUTES,
    ) -> SessionStatusResponse:
        """Start or restart active session duration tracking."""
        clamped_rec = max(
            MIN_BREAK_RECOMMEND_MINUTES,
            min(MAX_BREAK_RECOMMEND_MINUTES, int(recommend_break_after_minutes)),
        )
        now = self._clock()
        with self._lock:
            self._session_id = session_id
            self._recommend_minutes = clamped_rec
            self._break_duration_seconds = max(60, int(break_duration_minutes) * 60)
            self._accumulated_active_seconds = 0.0
            self._active_started_mono = now
            self._break_recommended_emitted = False
            self._break_remaining_seconds = 0.0
            self._break_started_mono = None
            self._paused_from_state = None
            self._conversation_paused = False
            self._awaiting_patient_response = False
            self._audible_reminder_played = False
            self._reminder_count = 0
            self._reminder_suppressed_no_response = False
            self._state = "active"

        self._event_bus.emit(
            event_type="session_started",
            category="session_timer",
            message=f"Session started. I'll suggest a 5-minute break after {clamped_rec} minutes.",
            voice_text=f"I've started your focus session and will gently suggest a five minute break after {clamped_rec} minutes.",
            session_id=session_id,
        )
        return self.get_status()

    def control_timer(self, *, action: str, duration_seconds: int | None = None) -> SessionStatusResponse:
        """Start, pause, resume, or cancel break/session timers."""
        self.tick()
        now = self._clock()

        with self._lock:
            session_id = self._session_id
            if action == "start_break":
                if self._state == "active" and self._active_started_mono is not None:
                    self._accumulated_active_seconds += max(0.0, now - self._active_started_mono)
                    self._active_started_mono = None
                dur = float(duration_seconds or self._break_duration_seconds)
                self._break_remaining_seconds = dur
                self._break_started_mono = now
                self._state = "on_break"
                self._conversation_paused = True
                self._awaiting_patient_response = False
                self._audible_reminder_played = False
                self._reminder_suppressed_no_response = False
                evt_type = "break_started"
                msg = f"Started a {round(dur / 60, 1)}-minute break timer. Rest your eyes and breathe gently."

            elif action == "pause":
                if self._state == "on_break":
                    self._break_remaining_seconds = self._current_break_remaining_unlocked(now)
                    self._break_started_mono = None
                    self._paused_from_state = "on_break"
                    self._state = "break_paused"
                    evt_type = "break_paused"
                    msg = "Break timer paused."
                elif self._state == "active":
                    self._accumulated_active_seconds = self._current_active_seconds_unlocked(now)
                    self._active_started_mono = None
                    self._paused_from_state = "active"
                    self._state = "paused"
                    evt_type = "session_paused"
                    msg = "Focus session timer paused."
                else:
                    raise SafetyPolicyError(
                        f"Cannot pause from state '{self._state}'.",
                        code="INVALID_TIMER_TRANSITION",
                        status_code=409,
                    )

            elif action == "resume":
                if self._state == "break_paused":
                    self._break_started_mono = now
                    self._state = "on_break"
                    self._paused_from_state = None
                    evt_type = "break_resumed"
                    msg = "Break timer resumed."
                elif self._state == "paused":
                    self._active_started_mono = now
                    self._state = "active"
                    self._paused_from_state = None
                    evt_type = "session_resumed"
                    msg = "Focus session timer resumed."
                elif self._state == "awaiting_patient_response":
                    raise SafetyPolicyError(
                        "Break has ended and awaits an explicit patient response via /api/desktop/session/respond.",
                        code="AWAITING_PATIENT_RESPONSE",
                        status_code=409,
                    )
                else:
                    raise SafetyPolicyError(
                        f"Cannot resume from state '{self._state}'.",
                        code="INVALID_TIMER_TRANSITION",
                        status_code=409,
                    )

            elif action == "cancel":
                if self._state in ("on_break", "break_paused", "awaiting_patient_response"):
                    self._break_remaining_seconds = 0.0
                    self._break_started_mono = None
                    self._conversation_paused = False
                    self._awaiting_patient_response = False
                    self._audible_reminder_played = False
                    self._reminder_suppressed_no_response = False
                    self._active_started_mono = now
                    self._state = "active"
                    evt_type = "break_cancelled"
                    msg = "Break timer cancelled; focus session remains active."
                else:
                    self._accumulated_active_seconds = 0.0
                    self._active_started_mono = None
                    self._break_remaining_seconds = 0.0
                    self._break_started_mono = None
                    self._break_recommended_emitted = False
                    self._conversation_paused = False
                    self._awaiting_patient_response = False
                    self._state = "idle"
                    evt_type = "session_cancelled"
                    msg = "Session timer cancelled."
            else:
                raise SafetyPolicyError(
                    f"Unknown timer action '{action}'.",
                    code="INVALID_TIMER_ACTION",
                    status_code=400,
                )

        self._event_bus.emit(
            event_type=evt_type,
            category="session_timer",
            message=msg,
            voice_text=msg,
            session_id=session_id,
        )
        return self.get_status()

    def respond(self, *, action: str = "resume_conversation", response_text: str | None = None) -> SessionStatusResponse:
        """Resume conversation only after explicit patient response."""
        self.tick()
        if action == "start_break":
            return self.control_timer(action="start_break")

        now = self._clock()
        with self._lock:
            session_id = self._session_id
            if action == "resume_conversation":
                self._conversation_paused = False
                self._awaiting_patient_response = False
                self._audible_reminder_played = False
                self._reminder_suppressed_no_response = False
                self._break_remaining_seconds = 0.0
                self._break_started_mono = None
                self._accumulated_active_seconds = 0.0
                self._active_started_mono = now
                self._break_recommended_emitted = False
                self._state = "active"
                msg = "Welcome back. Resuming our conversation and starting a fresh focus block."
            else:
                # Acknowledge break recommendation while continuing current session.
                self._conversation_paused = False
                self._awaiting_patient_response = False
                if self._state == "idle":
                    self._active_started_mono = now
                    self._state = "active"
                msg = "Acknowledged. Continuing your session calmly."

        self._event_bus.emit(
            event_type="conversation_resumed",
            category="session_timer",
            message=msg,
            voice_text=msg,
            session_id=session_id,
            data={"response_text": response_text or ""},
        )
        return self.get_status()

    def pause_for_escalation(self, reason: str) -> bool:
        """Freeze active focus or break timers during an urgent SafeBridge escalation."""
        now = self._clock()
        paused = False
        with self._lock:
            session_id = self._session_id
            if self._state == "active" and self._active_started_mono is not None:
                self._accumulated_active_seconds += max(0.0, now - self._active_started_mono)
                self._active_started_mono = None
                self._paused_from_state = "active"
                self._state = "paused"
                paused = True
            elif self._state == "on_break" and self._break_started_mono is not None:
                self._break_remaining_seconds = self._current_break_remaining_unlocked(now)
                self._break_started_mono = None
                self._paused_from_state = "on_break"
                self._state = "break_paused"
                paused = True

        if paused:
            self._event_bus.emit(
                event_type="session_paused_for_escalation",
                category="session_timer",
                message=f"Paused active timers due to urgent support escalation: {reason}",
                voice_text="I paused your study timers so we can focus on your wellbeing first.",
                session_id=session_id,
            )
        return paused

    def get_status(self) -> SessionStatusResponse:
        """Return live session duration, timer countdown, and anti-spam reminder status."""
        self.tick()
        now = self._clock()
        with self._lock:
            active_secs = round(self._current_active_seconds_unlocked(now), 2)
            active_mins = round(active_secs / 60.0, 2)
            break_rem = round(self._current_break_remaining_unlocked(now), 2)
            break_rec = active_secs >= (self._recommend_minutes * 60)

            if self._state == "awaiting_patient_response":
                voice_prompt = (
                    "Your break has finished. Say whenever you are ready and we can continue together."
                )
                display_text = "Break finished — waiting for your response before resuming conversation."
            elif self._state == "on_break":
                voice_prompt = f"Break in progress with {int(break_rem)} seconds left."
                display_text = f"On break ({int(break_rem)}s remaining)."
            elif break_rec and self._state == "active":
                voice_prompt = (
                    f"You have been working for {int(active_mins)} minutes. "
                    "Would you like a five minute break?"
                )
                display_text = (
                    f"Focus active ({active_mins} min) — 5-minute break recommended."
                )
            elif self._state == "active":
                voice_prompt = f"Session active for {int(active_mins)} minutes."
                display_text = f"Session active ({active_mins} min)."
            elif self._state in ("paused", "break_paused"):
                voice_prompt = "Your timer is currently paused."
                display_text = f"Timer paused ({self._state})."
            else:
                voice_prompt = "No active focus timer right now."
                display_text = "Session idle."

            return SessionStatusResponse(
                session_id=self._session_id,
                state=self._state,  # type: ignore[arg-type]
                active_elapsed_seconds=active_secs,
                active_elapsed_minutes=active_mins,
                recommend_break_after_minutes=self._recommend_minutes,
                break_recommended=break_rec,
                break_duration_seconds=self._break_duration_seconds,
                break_remaining_seconds=break_rem,
                conversation_paused=self._conversation_paused,
                awaiting_patient_response=self._awaiting_patient_response,
                audible_reminder_played=self._audible_reminder_played,
                reminder_count=self._reminder_count,
                reminder_suppressed_no_response=self._reminder_suppressed_no_response,
                voice_prompt=voice_prompt,
                display_text=display_text,
                recent_events=self._event_bus.recent(limit=15, category="session_timer"),
                timestamp=format_utc(utc_now()),
            )

    def compact_summary(self) -> dict[str, object]:
        """Lightweight dict summary included in GET /api/desktop/status."""
        st = self.get_status()
        return {
            "session_id": st.session_id,
            "state": st.state,
            "active_elapsed_minutes": st.active_elapsed_minutes,
            "break_recommended": st.break_recommended,
            "break_remaining_seconds": st.break_remaining_seconds,
            "awaiting_patient_response": st.awaiting_patient_response,
            "reminder_suppressed_no_response": st.reminder_suppressed_no_response,
        }
