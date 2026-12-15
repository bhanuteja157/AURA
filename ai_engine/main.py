"""FastAPI APIRouter and unified server hooks for AURA AI Engine."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import APIRouter, HTTPException

from ai_engine.config import (
    DEFAULT_GEMINI_MODEL,
    SERVICE_NAME,
    SERVICE_VERSION,
    SUPPORTED_LANGUAGES,
    get_gemini_api_key,
)
from ai_engine.orchestrator import AURAOrchestrator
from ai_engine.schemas import (
    ReferralRequest,
    ReferralResponse,
    RespondRequest,
    RespondResponse,
    ScreeningAnswerRequest,
    ScreeningStartRequest,
    WaitMentoringRequest,
    WaitMentoringResponse,
)

orchestrator = AURAOrchestrator()
router = APIRouter(prefix="/api/ai", tags=["AI Engine & Mentoring"])


def bind_desktop_engine(engine: Any, task_manager: Any = None) -> None:
    """Called by root main.py to wire in-process Desktop Agent execution."""
    orchestrator.bind_desktop(engine, task_manager)


def bind_healthcare_referral(handler: Callable[[dict[str, Any]], dict[str, Any]] | None) -> None:
    """Called by root main.py when Tarun's healthcare module exposes referral/SafeBridge hooks."""
    orchestrator.bind_healthcare_referral(handler)


def bind_healthcare_bridge(bridge: dict[str, Any] | None) -> None:
    """Called by root main.py to wire hospital discovery, appointments, check-ins, and handoff PDF."""
    orchestrator.bind_healthcare_bridge(bridge)


@router.get("/health")
def ai_health() -> dict[str, Any]:
    """Report AI Engine readiness, supported languages, and Gemini configuration."""
    configured = bool(orchestrator.gemini.is_configured())
    return {
        "status": "ok",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "model": orchestrator.gemini.model or DEFAULT_GEMINI_MODEL,
        "gemini_configured": configured,
        "fallback_mode": not configured,
        "last_fallback_reason": orchestrator.gemini.last_fallback_reason,
        "last_latency_ms": orchestrator.gemini.last_latency_ms,
        "supported_languages": list(SUPPORTED_LANGUAGES.keys()),
        "desktop_bound": orchestrator.desktop_engine is not None,
        "healthcare_bound": orchestrator.healthcare_referral_handler is not None,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


@router.get("/gemini/verify")
def verify_gemini_connectivity() -> dict[str, Any]:
    """Verify live Gemini SDK connectivity if GEMINI_API_KEY is configured."""
    return orchestrator.gemini.verify_connectivity()


@router.post("/respond", response_model=RespondResponse)
def ai_respond(payload: RespondRequest) -> RespondResponse:
    """Process one empathetic, multilingual, approval-gated conversation turn."""
    return orchestrator.handle_turn(payload)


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
