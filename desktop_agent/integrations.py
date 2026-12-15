"""Cross-module integration helpers for AI Engine (8002), Healthcare/SafeBridge (8003), and Frontend (5173)."""

from __future__ import annotations

import secrets
import threading
from collections import deque
from typing import Any, Callable
from urllib.parse import urlparse

import httpx

from desktop_agent.config import (
    SAFEBRIDGE_HELPLINE_DOMAINS,
    SERVICE_NAME,
    SERVICE_VERSION,
    DesktopAgentSettings,
)
from desktop_agent.events import EventBus
from desktop_agent.safety import format_utc, utc_now
from desktop_agent.schemas import (
    ActionCatalogItem,
    ActionSpec,
    ActionType,
    AppointmentReminderRequest,
    AppointmentReminderResponse,
    SafeBridgeActivityResponse,
    SafeBridgeEscalationRequest,
    SafeBridgeEscalationResponse,
    SafeBridgeResolveRequest,
    SafeBridgeResolveResponse,
    ToolDefinitionItem,
    ToolsSchemaResponse,
)

# Actions permitted even while an urgent human-care escalation is active.
_ESCALATION_SAFE_ACTIONS = frozenset(
    {
        ActionType.CALM_RESTORE,
        ActionType.REVERT_NIGHT_WINDDOWN,
        ActionType.LIST_RUNNING_APPS,
        ActionType.GET_ACTIVE_WINDOW,
    }
)


def build_ai_tool_definitions(
    settings: DesktopAgentSettings,
    catalog: tuple[ActionCatalogItem, ...],
) -> ToolsSchemaResponse:
    """Return structured JSON Schema tool definitions for Manish's AI engine (port 8002)."""
    tools: list[ToolDefinitionItem] = []
    for item in catalog:
        tools.append(
            ToolDefinitionItem(
                name=f"desktop_{item.action_type.value}",
                action_type=item.action_type,
                category=item.category,
                risk_level=item.risk_level,
                requires_approval=True,
                description=item.description,
                parameters={
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": item.target_hint,
                        },
                        "params": {
                            "type": "object",
                            "description": (
                                "Optional parameters: " + ", ".join(item.optional_params)
                                if item.optional_params
                                else "Optional parameters object"
                            ),
                        },
                        "delay_seconds": {
                            "type": "number",
                            "minimum": 0,
                            "maximum": 10,
                            "description": "Optional step delay in seconds.",
                        },
                    },
                },
            )
        )

    return ToolsSchemaResponse(
        service=SERVICE_NAME,
        version=SERVICE_VERSION,
        base_url="" if settings.unified_mode else f"http://{settings.host}:{settings.port}",
        ai_engine_url=settings.ai_engine_url,
        healthcare_url=settings.healthcare_url,
        tools=tools,
    )


def _is_helpline_website(spec: ActionSpec) -> bool:
    """Return True if an open_website action targets an approved mental-health helpline."""
    if spec.action_type != ActionType.OPEN_WEBSITE or not spec.target:
        return False
    raw = spec.target.strip()
    if "://" not in raw:
        raw = f"https://{raw}"
    host = (urlparse(raw).hostname or "").lower().rstrip(".")
    return any(
        host == dom or host.endswith(f".{dom}")
        for dom in SAFEBRIDGE_HELPLINE_DOMAINS
    )


class SafeBridgeBridge:
    """PHI-free desktop bridge for Tarun's Healthcare/SafeBridge service (port 8003)."""

    def __init__(
        self,
        settings: DesktopAgentSettings,
        event_bus: EventBus,
        *,
        sound_player: Callable[[], None],
        healthcare_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._event_bus = event_bus
        self._sound_player = sound_player
        self._healthcare_transport = healthcare_transport

        self._lock = threading.Lock()
        self._healthcare_handler: Callable[[dict[str, Any]], Any] | None = None
        self._escalation_active = False
        self._escalation_severity: str | None = None
        self._escalation_reason: str | None = None
        self._escalation_helpline: str | None = None
        self._escalation_started_at: str | None = None
        self._reminders: deque[dict[str, Any]] = deque(maxlen=50)

    def is_escalation_active(self) -> tuple[bool, str | None]:
        with self._lock:
            return self._escalation_active, self._escalation_reason

    def reminders_count(self) -> int:
        with self._lock:
            return len(self._reminders)

    def allows_during_escalation(self, actions: list[ActionSpec]) -> bool:
        """Allow only support/restoration/helpline actions while urgent escalation is active."""
        with self._lock:
            active = self._escalation_active
        if not active:
            return True
        for spec in actions:
            if spec.action_type in _ESCALATION_SAFE_ACTIONS:
                continue
            if _is_helpline_website(spec):
                continue
            return False
        return True

    def record_reminder(self, request: AppointmentReminderRequest) -> AppointmentReminderResponse:
        """Surface a calm appointment reminder (PHI-free) and emit a frontend voice event."""
        reminder_id = f"rem_{secrets.token_hex(6)}"
        now_iso = format_utc(utc_now())

        provider_part = f" with {request.provider_label}" if request.provider_label else ""
        timing_part = (
            f"in {request.minutes_until} minutes ({request.appointment_time})"
            if request.minutes_until is not None
            else f"at {request.appointment_time}"
        )
        display_text = f"Appointment reminder: {request.title}{provider_part} {timing_part}."
        voice_prompt = (
            f"Gentle reminder: you have {request.title}{provider_part} coming up {timing_part}."
        )

        record = {
            "reminder_id": reminder_id,
            "session_id": request.session_id,
            "source": request.source,
            "title": request.title,
            "appointment_time": request.appointment_time,
            "minutes_until": request.minutes_until,
            "provider_label": request.provider_label,
            "created_at": now_iso,
        }
        with self._lock:
            self._reminders.appendleft(record)

        audible_played = False
        if request.audible:
            self._sound_player()
            audible_played = True

        self._event_bus.emit(
            event_type="appointment_reminder",
            category="safebridge",
            message=display_text,
            voice_text=voice_prompt,
            session_id=request.session_id,
            data={
                "reminder_id": reminder_id,
                "appointment_time": request.appointment_time,
                "minutes_until": request.minutes_until,
                "audible_played": audible_played,
            },
        )

        return AppointmentReminderResponse(
            reminder_id=reminder_id,
            title=request.title,
            appointment_time=request.appointment_time,
            minutes_until=request.minutes_until,
            provider_label=request.provider_label,
            audible_played=audible_played,
            voice_prompt=voice_prompt,
            display_text=display_text,
            timestamp=now_iso,
        )

    def mark_escalated(
        self,
        request: SafeBridgeEscalationRequest,
        *,
        interrupted_task_id: str | None,
        cancelled_pending_proposals: int,
        timers_paused: bool,
    ) -> SafeBridgeEscalationResponse:
        """Activate urgent escalation lock, emit supportive event, and return interruption confirmation."""
        now_iso = format_utc(utc_now())
        with self._lock:
            self._escalation_active = True
            self._escalation_severity = request.severity
            self._escalation_reason = request.reason
            self._escalation_helpline = request.helpline_info
            self._escalation_started_at = now_iso

        display_text = (
            f"Urgent human-care escalation active ({request.severity}): {request.reason}"
        )
        voice_prompt = (
            "I've paused your desktop tasks and timers right away so we can focus on your safety. "
            f"{request.helpline_info}"
        )

        self._event_bus.emit(
            event_type="urgent_care_escalation",
            category="safebridge",
            message=display_text,
            voice_text=voice_prompt,
            task_id=interrupted_task_id,
            session_id=request.session_id,
            data={
                "severity": request.severity,
                "interrupted_task_id": interrupted_task_id,
                "cancelled_pending_proposals": cancelled_pending_proposals,
                "timers_paused": timers_paused,
                "helpline_info": request.helpline_info,
            },
        )

        return SafeBridgeEscalationResponse(
            escalation_active=True,
            severity=request.severity,
            reason=request.reason,
            interrupted_task_id=interrupted_task_id,
            cancelled_pending_proposals=cancelled_pending_proposals,
            timers_paused=timers_paused,
            helpline_info=request.helpline_info,
            voice_prompt=voice_prompt,
            display_text=display_text,
            timestamp=now_iso,
        )

    def resolve_escalation(self, request: SafeBridgeResolveRequest) -> SafeBridgeResolveResponse:
        """Clear urgent escalation lock when SafeBridge/user confirms it is safe to resume."""
        with self._lock:
            self._escalation_active = False
            self._escalation_severity = None
            self._escalation_reason = None
            self._escalation_helpline = None
            self._escalation_started_at = None

        msg = f"Escalation cleared by {request.resolved_by}."
        voice_prompt = "Human-care escalation cleared. Desktop assistance is ready whenever you need it."
        self._event_bus.emit(
            event_type="escalation_resolved",
            category="safebridge",
            message=msg,
            voice_text=voice_prompt,
            session_id=request.session_id,
            data={"note": request.note or ""},
        )
        return SafeBridgeResolveResponse(
            escalation_active=False,
            message=msg,
            voice_prompt=voice_prompt,
            timestamp=format_utc(utc_now()),
        )

    def build_activity_snapshot(
        self,
        *,
        session_summary: dict[str, Any],
        calm_summary: dict[str, Any],
        winddown_summary: dict[str, Any],
        recent_history: list[Any],
    ) -> SafeBridgeActivityResponse:
        """Return sanitized, PHI-free activity snapshot for Tarun's healthcare backend."""
        with self._lock:
            esc_active = self._escalation_active
            esc_reason = self._escalation_reason
            reminders = list(self._reminders)[:10]

        outcomes = [
            {
                "proposal_id": h.proposal_id,
                "source": h.source,
                "status": h.status,
                "risk_level": h.risk_level.value,
                "step_count": h.step_count,
                "completed_steps": h.completed_steps,
                "updated_at": h.updated_at,
            }
            for h in recent_history[:10]
        ]

        return SafeBridgeActivityResponse(
            service=SERVICE_NAME,
            phi_included=False,
            escalation_active=esc_active,
            escalation_reason=esc_reason,
            session=session_summary,
            calm_workspace=calm_summary,
            night_winddown=winddown_summary,
            active_reminders=reminders,
            recent_task_outcomes=outcomes,
            timestamp=format_utc(utc_now()),
        )

    def set_healthcare_handler(self, handler: Callable[[dict[str, Any]], Any] | None) -> None:
        """Register an in-process Python callback for unified single-server SafeBridge calls."""
        with self._lock:
            self._healthcare_handler = handler

    def push_activity_to_healthcare(self, snapshot: SafeBridgeActivityResponse) -> dict[str, Any]:
        """Deliver PHI-free activity snapshot via internal Python call first, or HTTP fallback."""
        with self._lock:
            internal_handler = self._healthcare_handler

        if internal_handler is not None:
            try:
                result = internal_handler(snapshot.model_dump())
                return {
                    "delivered": True,
                    "mode": "internal_python",
                    "status_code": 200,
                    "result": result,
                }
            except Exception as exc:
                return {
                    "delivered": False,
                    "mode": "internal_python",
                    "status_code": 500,
                    "note": f"Internal healthcare handler error ({exc})",
                }

        base_url = self._settings.healthcare_url.strip()
        if not base_url.startswith(("http://", "https://")) and self._healthcare_transport is None:
            return {
                "delivered": False,
                "mode": "internal_unavailable",
                "status_code": None,
                "target_url": f"{base_url.rstrip('/')}/safebridge/activity",
                "note": "Healthcare module is not mounted in the unified server.",
            }

        target_url = f"{base_url.rstrip('/')}/safebridge/activity"
        try:
            client_kwargs: dict[str, Any] = {"timeout": 2.0}
            if self._healthcare_transport is not None:
                client_kwargs["transport"] = self._healthcare_transport
            with httpx.Client(**client_kwargs) as client:
                resp = client.post(target_url, json=snapshot.model_dump())
            return {
                "delivered": resp.status_code < 400,
                "mode": "http",
                "status_code": resp.status_code,
                "target_url": target_url,
            }
        except Exception as exc:
            return {
                "delivered": False,
                "mode": "http",
                "status_code": None,
                "target_url": target_url,
                "note": f"Healthcare backend unreachable ({exc})",
            }
