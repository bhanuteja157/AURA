"""FastAPI APIRouter and unified server hooks for AURA AI Engine."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import APIRouter, HTTPException

from ai_engine.agent_planner import AgenticPlanner
from ai_engine.agentic_routes import create_agentic_router
from ai_engine.avatar_events import AvatarEventBus
from ai_engine.config import (
    DEFAULT_GEMINI_MODEL,
    GEMINI_TTS_MODELS,
    SERVICE_NAME,
    SERVICE_VERSION,
    SUPPORTED_LANGUAGES,
)
from ai_engine.model_provider import ModelProviderRouter
from ai_engine.orchestrator import AURAOrchestrator
from ai_engine.schemas import (
    CloudConsentRequest,
    CloudConsentResponse,
    ReferralRequest,
    ReferralResponse,
    RespondRequest,
    RespondResponse,
    ScreeningAnswerRequest,
    ScreeningStartRequest,
    TtsRequest,
    TtsResponse,
    WaitMentoringRequest,
    WaitMentoringResponse,
)
from ai_engine.sqlite_memory import AssistantMemoryStore

orchestrator = AURAOrchestrator()
memory_store = AssistantMemoryStore()
model_router = ModelProviderRouter(gemini_client=orchestrator.gemini)
avatar_bus = AvatarEventBus()
agent_planner = AgenticPlanner(
    memory_store=memory_store,
    model_router=model_router,
    avatar_bus=avatar_bus,
)
routine_manager: Any = None

router = APIRouter(prefix="/api/ai", tags=["AI Engine & Mentoring"])
agentic_router = create_agentic_router(
    memory_store=memory_store,
    model_router=model_router,
    avatar_bus=avatar_bus,
    planner=agent_planner,
    routine_getter=lambda: routine_manager,
)


def bind_desktop_engine(engine: Any, task_manager: Any = None) -> None:
    """Called by root main.py to wire in-process Desktop Agent execution and routines."""
    global routine_manager
    orchestrator.bind_desktop(engine, task_manager)
    if routine_manager is None:
        try:
            from desktop_agent.routines import RoutineManager

            routine_manager = RoutineManager(
                memory_store,
                on_scheduled_trigger=lambda r: avatar_bus.emit(
                    session_id="scheduled",
                    state="awaiting_approval",
                    status_message=f"Scheduled routine '{r.get('name')}' ready for approval.",
                ),
            )
        except Exception:
            routine_manager = None
    agent_planner.bind_runtime(engine, routine_manager)


def shutdown() -> None:
    """Cleanly stop routine scheduler when FastAPI shuts down."""
    global routine_manager
    if routine_manager is not None:
        try:
            routine_manager.shutdown()
        finally:
            routine_manager = None


def bind_healthcare_referral(handler: Callable[[dict[str, Any]], dict[str, Any]] | None) -> None:
    """Called by root main.py when Tarun's healthcare module exposes referral/SafeBridge hooks."""
    orchestrator.bind_healthcare_referral(handler)


def bind_healthcare_bridge(bridge: dict[str, Any] | None) -> None:
    """Called by root main.py to wire hospital discovery, appointments, check-ins, and handoff PDF."""
    orchestrator.bind_healthcare_bridge(bridge)


@router.get("/health")
def ai_health() -> dict[str, Any]:
    """Report AI Engine readiness, supported languages, and Gemini/OpenAI provider configuration."""
    g_configured = bool(orchestrator.gemini.is_configured())
    o_configured = bool(orchestrator.gemini.openai.is_configured())
    return {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "model": orchestrator.gemini.last_active_model or orchestrator.gemini.model or DEFAULT_GEMINI_MODEL,
        "primary_provider": "gemini",
        "fallback_provider": "openai",
        "gemini_configured": g_configured,
        "openai_configured": o_configured,
        "openai_model": orchestrator.gemini.openai.model,
        "tts_models": list(GEMINI_TTS_MODELS),
        "fallback_mode": not (g_configured or o_configured),
        "last_provider_used": orchestrator.gemini.last_provider_used,
        "last_fallback_reason": orchestrator.gemini.last_fallback_reason,
        "last_latency_ms": orchestrator.gemini.last_latency_ms,
        "supported_languages": list(SUPPORTED_LANGUAGES.keys()),
        "desktop_bound": orchestrator.desktop_engine is not None,
        "healthcare_bound": orchestrator.healthcare_referral_handler is not None,
        "assistant_memory_ready": True,
        "avatar_events_ready": True,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


@router.get("/gemini/verify")
@router.get("/providers/verify")
def verify_gemini_connectivity() -> dict[str, Any]:
    """Verify live Gemini (primary) and OpenAI (fallback) connectivity without exposing secrets."""
    return orchestrator.gemini.verify_connectivity()


@router.post("/consent", response_model=CloudConsentResponse)
def set_cloud_consent(payload: CloudConsentRequest) -> CloudConsentResponse:
    """Explicitly grant or revoke informed consent for cloud AI transmission of sensitive context."""
    return orchestrator.set_cloud_consent(payload.session_id, payload.cloud_ai_consent)


@router.post("/tts", response_model=TtsResponse)
def synthesize_speech(payload: TtsRequest) -> TtsResponse:
    """Synthesize regional speech (en, hi, kn, te, ta) with Gemini TTS strictly after consent."""
    return orchestrator.synthesize_speech(payload)


@router.post("/respond", response_model=RespondResponse)
def ai_respond(payload: RespondRequest) -> RespondResponse:
    """Process one empathetic, multilingual, approval-gated conversation turn."""
    sid = payload.session_id or "default-session"
    avatar_bus.emit(session_id=sid, state="thinking", status_message="Understanding your message...")
    res = orchestrator.handle_turn(payload)
    if res.desktop_task and res.desktop_task.state == "proposed":
        avatar_bus.emit(
            session_id=res.session_id,
            state="awaiting_approval",
            status_message=res.desktop_task.human_summary or "Desktop permission requested.",
            task_id=res.desktop_task.task_id,
        )
    elif res.risk_level in ("urgent", "crisis"):
        avatar_bus.emit(
            session_id=res.session_id,
            state="waiting_for_user",
            status_message="Tele-MANAS 14416 / Emergency 112 support prioritized.",
        )
    else:
        avatar_bus.emit(
            session_id=res.session_id,
            state="speaking",
            status_message="AURA replied",
        )
    return res


@router.get("/session/{session_id}")
def get_ai_session(session_id: str) -> dict[str, Any]:
    """Inspect anonymous session memory, intake progress, screenings, and style."""
    snapshot = orchestrator.memory.export_snapshot(session_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail=f"Anonymous session '{session_id}' not found.")
    return snapshot


@router.post("/screening/start", response_model=RespondResponse)
def start_screening(payload: ScreeningStartRequest) -> RespondResponse:
    """Start optional PHQ-9 or GAD-7 screening (one question at a time)."""
    return orchestrator.start_screening(
        payload.session_id, payload.instrument, payload.language
    )


@router.post("/screening/answer", response_model=RespondResponse)
def answer_screening(payload: ScreeningAnswerRequest) -> RespondResponse:
    """Submit a conversational answer to the active screening item."""
    return orchestrator.answer_screening(
        payload.session_id, payload.answer, payload.language
    )


@router.post("/mentoring/waiting", response_model=WaitMentoringResponse)
def waiting_room_mentoring(payload: WaitMentoringRequest) -> WaitMentoringResponse:
    """Provide adaptive SafeBridge mentoring throughout hospital waiting periods."""
    return orchestrator.waiting_mentoring(payload)


@router.post("/referral", response_model=ReferralResponse)
def healthcare_referral(payload: ReferralRequest) -> ReferralResponse:
    """Refer consented summary to healthcare module or provide Tele-MANAS 14416 support."""
    return orchestrator.refer_to_healthcare(payload)
