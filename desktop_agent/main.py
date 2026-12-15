"""AURA Desktop Agent FastAPI application.

Provides local-only desktop automation, digital de-escalation, session timers,
and conversational task APIs bound to 127.0.0.1:8001 with local frontend CORS.
"""

from __future__ import annotations

import secrets
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from desktop_agent.config import (
    DEFAULT_NIGHT_END_HOUR,
    DEFAULT_NIGHT_START_HOUR,
    SERVICE_NAME,
    SERVICE_VERSION,
    DesktopAgentSettings,
    get_allowed_origins,
    get_host,
    get_port,
    load_settings,
)
from desktop_agent.executor import DesktopAutomationEngine
from desktop_agent.night_winddown import BrightnessBackend
from desktop_agent.safety import SafetyPolicyError, format_utc, utc_now
from desktop_agent.schemas import (
    ActionsCatalogResponse,
    AppointmentReminderRequest,
    AppointmentReminderResponse,
    CalmAnalyzeResponse,
    ConfirmRequest,
    ConfirmResponse,
    DesktopStatusResponse,
    EventsFeedResponse,
    HealthResponse,
    ProposeRequest,
    ProposeResponse,
    SafeBridgeActivityResponse,
    SafeBridgeEscalationRequest,
    SafeBridgeEscalationResponse,
    SafeBridgeResolveRequest,
    SafeBridgeResolveResponse,
    SessionRespondRequest,
    SessionStartRequest,
    SessionStatusResponse,
    SessionTimerRequest,
    StopResponse,
    TaskAppendRequest,
    TaskDetailResponse,
    TaskListResponse,
    TaskProposeRequest,
    TaskRespondRequest,
    ToolsSchemaResponse,
    WindDownCheckResponse,
)
from desktop_agent.session_manager import play_gentle_chime
from desktop_agent.task_mode import ConversationalTaskManager

HOST = get_host()
PORT = get_port()
ALLOWED_ORIGINS = get_allowed_origins()


def _error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    """Build standard error envelope matching contracts/api-contract.md."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
            },
            "request_id": f"req_{secrets.token_hex(6)}",
            "timestamp": format_utc(utc_now()),
        },
    )


def create_app(
    settings: DesktopAgentSettings | None = None,
    *,
    clock: Callable[[], float] = time.monotonic,
    brightness_backend: BrightnessBackend | None = None,
    local_now_fn: Callable[[], Any] | None = None,
    sound_player: Callable[[], None] = play_gentle_chime,
    enable_session_monitor: bool = True,
    healthcare_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    """Create and configure the Desktop Agent FastAPI application."""
    runtime_settings = settings or load_settings()
    engine = DesktopAutomationEngine(
        runtime_settings,
        clock=clock,
        brightness_backend=brightness_backend,
        local_now_fn=local_now_fn,
        sound_player=sound_player,
        enable_session_monitor=enable_session_monitor,
        healthcare_transport=healthcare_transport,
    )
    task_manager = ConversationalTaskManager(engine)
    engine.task_manager = task_manager

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.shutdown()

    application = FastAPI(
        title="AURA Desktop Agent",
        description=(
            "Local Windows desktop automation, digital de-escalation, session timer, "
            "and conversational task service for AURA. Sensitive actions require explicit "
            "single-use 120-second user approval."
        ),
        version=SERVICE_VERSION,
        lifespan=lifespan,
    )
    application.state.engine = engine
    application.state.task_manager = task_manager
    application.state.settings = runtime_settings

    application.add_middleware(
        CORSMiddleware,
        allow_origins=runtime_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @application.exception_handler(SafetyPolicyError)
    async def safety_error_handler(_request: Request, exc: SafetyPolicyError) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Request payload validation failed.",
            details={"errors": exc.errors()},
        )

    @application.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            code="HTTP_ERROR",
            message=str(exc.detail),
        )

    # ------------------------------------------------------------------
    # Preserved Core Desktop Endpoints
    # ------------------------------------------------------------------

    @application.get("/health", response_model=HealthResponse, tags=["Health"])
    def health() -> HealthResponse:
        """Return service health status and binding metadata."""
        return HealthResponse(
            status="ok",
            service=SERVICE_NAME,
            version=SERVICE_VERSION,
            host=runtime_settings.host,
            port=runtime_settings.port,
            timestamp=format_utc(utc_now()),
        )

    @application.get(
        "/api/desktop/actions",
        response_model=ActionsCatalogResponse,
        tags=["Desktop Automation"],
    )
    def list_desktop_actions() -> ActionsCatalogResponse:
        """Return supported desktop actions, approved apps, websites, and folder policies."""
        return engine.get_actions_catalog()

    @application.post(
        "/api/desktop/propose",
        response_model=ProposeResponse,
        tags=["Desktop Automation"],
    )
    def propose_desktop_actions(payload: ProposeRequest) -> ProposeResponse:
        """Validate action(s), enforce safety rules, and issue a single-use 120s approval token."""
        return engine.propose(payload)

    @application.post(
        "/api/desktop/confirm",
        response_model=ConfirmResponse,
        tags=["Desktop Automation"],
    )
    def confirm_desktop_actions(payload: ConfirmRequest) -> ConfirmResponse:
        """Consume a single-use approval token and either deny or execute sequential actions."""
        return engine.confirm(payload)

    @application.get(
        "/api/desktop/status",
        response_model=DesktopStatusResponse,
        tags=["Desktop Automation"],
    )
    def get_desktop_status() -> DesktopStatusResponse:
        """Return active task status, foreground window info, telemetry, session, and history."""
        return engine.status()

    @application.post(
        "/api/desktop/stop",
        response_model=StopResponse,
        tags=["Desktop Automation"],
    )
    def stop_desktop_automation() -> StopResponse:
        """Immediately cancel active sequential automation and invalidate pending proposals."""
        return engine.stop()

    # ------------------------------------------------------------------
    # Calm Workspace Mode & Night Wind-Down (Additive)
    # ------------------------------------------------------------------

    @application.get(
        "/api/desktop/calm/analyze",
        response_model=CalmAnalyzeResponse,
        tags=["Calm Workspace & Wind-Down"],
    )
    def analyze_calm_workspace(
        keep_apps: list[str] | None = Query(default=None),
        distracting_keywords: list[str] | None = Query(default=None),
    ) -> CalmAnalyzeResponse:
        """Identify distracting windows non-destructively and suggest minimizing with consent."""
        return engine.calm_workspace.analyze_distractions(
            keep_apps=keep_apps,
            extra_keywords=distracting_keywords,
        )

    @application.get(
        "/api/desktop/winddown/check",
        response_model=WindDownCheckResponse,
        tags=["Calm Workspace & Wind-Down"],
    )
    def check_night_winddown(
        night_start_hour: int = Query(default=DEFAULT_NIGHT_START_HOUR, ge=0, le=23),
        night_end_hour: int = Query(default=DEFAULT_NIGHT_END_HOUR, ge=0, le=23),
    ) -> WindDownCheckResponse:
        """Detect local time, bedtime advice, display brightness support, and distractions."""
        return engine.night_winddown.check_winddown(
            night_start_hour=night_start_hour,
            night_end_hour=night_end_hour,
        )

    # ------------------------------------------------------------------
    # Intelligent Session Management & Break Timers (Additive)
    # ------------------------------------------------------------------

    @application.get(
        "/api/desktop/session",
        response_model=SessionStatusResponse,
        tags=["Session & Break Timers"],
    )
    def get_session_status() -> SessionStatusResponse:
        """Return active focus duration, 30-45 min break advice, and break timer state."""
        return engine.session_manager.get_status()

    @application.post(
        "/api/desktop/session/start",
        response_model=SessionStatusResponse,
        tags=["Session & Break Timers"],
    )
    def start_session(payload: SessionStartRequest) -> SessionStatusResponse:
        """Start or reset focus session tracking with 30-45 minute break threshold."""
        return engine.session_manager.start_session(
            session_id=payload.session_id,
            recommend_break_after_minutes=payload.recommend_break_after_minutes,
            break_duration_minutes=payload.break_duration_minutes,
        )

    @application.post(
        "/api/desktop/session/timer",
        response_model=SessionStatusResponse,
        tags=["Session & Break Timers"],
    )
    def control_session_timer(payload: SessionTimerRequest) -> SessionStatusResponse:
        """Start, pause, resume, or cancel break and focus timers."""
        return engine.session_manager.control_timer(
            action=payload.action,
            duration_seconds=payload.duration_seconds,
        )

    @application.post(
        "/api/desktop/session/respond",
        response_model=SessionStatusResponse,
        tags=["Session & Break Timers"],
    )
    def respond_to_session(payload: SessionRespondRequest) -> SessionStatusResponse:
        """Resume conversation only after patient explicitly responds following a break."""
        return engine.session_manager.respond(
            action=payload.action,
            response_text=payload.response_text,
        )

    # ------------------------------------------------------------------
    # Conversational Task Mode & Event Stream (Additive)
    # ------------------------------------------------------------------

    @application.post(
        "/api/desktop/tasks/propose",
        response_model=TaskDetailResponse,
        tags=["Conversational Task Mode"],
    )
    def propose_conversational_task(payload: TaskProposeRequest) -> TaskDetailResponse:
        """Create a conversational task in 'proposed' state requiring explicit approval."""
        return task_manager.propose_task(payload)

    @application.get(
        "/api/desktop/tasks",
        response_model=TaskListResponse,
        tags=["Conversational Task Mode"],
    )
    def list_conversational_tasks(
        limit: int = Query(default=25, ge=1, le=100),
    ) -> TaskListResponse:
        """List conversational tasks and their current lifecycle states."""
        return task_manager.list_tasks(limit=limit)

    @application.get(
        "/api/desktop/tasks/{task_id}",
        response_model=TaskDetailResponse,
        tags=["Conversational Task Mode"],
    )
    def get_conversational_task(task_id: str) -> TaskDetailResponse:
        """Return detailed progress, voice prompt, and state for a conversational task."""
        return task_manager.get_task(task_id)

    @application.post(
        "/api/desktop/tasks/{task_id}/respond",
        response_model=TaskDetailResponse,
        tags=["Conversational Task Mode"],
    )
    def respond_to_conversational_task(
        task_id: str,
        payload: TaskRespondRequest,
    ) -> TaskDetailResponse:
        """Respond using natural voice/text utterance or explicit decision (no checkboxes needed)."""
        return task_manager.respond_to_task(task_id, payload)

    @application.post(
        "/api/desktop/tasks/{task_id}/append",
        response_model=TaskDetailResponse,
        tags=["Conversational Task Mode"],
    )
    def append_conversational_task_steps(
        task_id: str,
        payload: TaskAppendRequest,
    ) -> TaskDetailResponse:
        """Dynamically append validated steps to a task (requires fresh explicit approval)."""
        return task_manager.append_steps(task_id, payload)

    @application.get(
        "/api/desktop/events",
        response_model=EventsFeedResponse,
        tags=["Frontend Event Stream"],
    )
    def get_desktop_events(
        limit: int = Query(default=50, ge=1, le=200),
        category: str | None = Query(default=None),
    ) -> EventsFeedResponse:
        """Return chronological timer, de-escalation, and task lifecycle events for frontend polling."""
        events = engine.event_bus.recent(limit=limit, category=category)
        return EventsFeedResponse(
            count=len(events),
            events=events,
            timestamp=format_utc(utc_now()),
        )

    # ------------------------------------------------------------------
    # AI Engine Tool Schemas & SafeBridge Integration (Additive)
    # ------------------------------------------------------------------

    @application.get(
        "/api/desktop/tools",
        response_model=ToolsSchemaResponse,
        tags=["Cross-Module Integration"],
    )
    def get_ai_tool_definitions() -> ToolsSchemaResponse:
        """Return structured JSON Schema tool definitions for Manish's AI engine (port 8002)."""
        return engine.get_ai_tools_schema()

    @application.get(
        "/api/desktop/safebridge/activity",
        response_model=SafeBridgeActivityResponse,
        tags=["SafeBridge & Healthcare Integration"],
    )
    def get_safebridge_activity(
        push: bool = Query(default=False, description="Optionally push activity snapshot to port 8003."),
    ) -> SafeBridgeActivityResponse:
        """Return PHI-free desktop activity & wellness snapshot for Tarun's healthcare backend (port 8003)."""
        snapshot = engine.get_safebridge_activity()
        if push:
            engine.safebridge.push_activity_to_healthcare(snapshot)
        return snapshot

    @application.post(
        "/api/desktop/safebridge/reminder",
        response_model=AppointmentReminderResponse,
        tags=["SafeBridge & Healthcare Integration"],
    )
    def post_appointment_reminder(payload: AppointmentReminderRequest) -> AppointmentReminderResponse:
        """Surface a PHI-free healthcare appointment reminder and emit frontend voice event."""
        return engine.safebridge.record_reminder(payload)

    @application.post(
        "/api/desktop/safebridge/escalate",
        response_model=SafeBridgeEscalationResponse,
        tags=["SafeBridge & Healthcare Integration"],
    )
    def trigger_safebridge_escalation(payload: SafeBridgeEscalationRequest) -> SafeBridgeEscalationResponse:
        """Urgent human-care escalation: interrupt nonessential desktop tasks and pause timers."""
        return engine.trigger_urgent_escalation(payload)

    @application.post(
        "/api/desktop/safebridge/resolve",
        response_model=SafeBridgeResolveResponse,
        tags=["SafeBridge & Healthcare Integration"],
    )
    def resolve_safebridge_escalation(payload: SafeBridgeResolveRequest) -> SafeBridgeResolveResponse:
        """Clear urgent human-care escalation lock once safe to resume desktop tasks."""
        return engine.safebridge.resolve_escalation(payload)

    return application


app = create_app()


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)
