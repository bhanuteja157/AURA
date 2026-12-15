"""FastAPI router exposing AURA 2.0 Agentic Planning, Avatar Events (SSE + polling),
Agent Activity Controls, Configurable Routines, Model Status, and SQLite Memory APIs.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ai_engine.agent_planner import AgentDecisionRequest, AgentPlanRequest, AgenticPlanner
from ai_engine.avatar_events import AvatarEventBus, AvatarStateUpdateRequest
from ai_engine.model_provider import ModelProviderRouter
from ai_engine.sqlite_memory import AssistantMemoryStore


class MemoryUpdateRequest(BaseModel):
    profile_id: str = Field(default="default", min_length=1, max_length=64)
    preferred_language: str | None = Field(default=None, max_length=16)
    frequently_used_apps: list[str] | None = None
    study_subjects: list[str] | None = None
    preferences: dict[str, Any] | None = None


class RoutineCreateRequest(BaseModel):
    routine_id: str | None = Field(default=None, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=400)
    steps: list[dict[str, Any]] = Field(min_length=1)
    schedule_cron: str | None = Field(default=None, max_length=64)


class RoutineRunRequest(BaseModel):
    session_id: str = Field(default="default-session", min_length=1, max_length=128)


def create_agentic_router(
    *,
    memory_store: AssistantMemoryStore,
    model_router: ModelProviderRouter,
    avatar_bus: AvatarEventBus,
    planner: AgenticPlanner,
    routine_getter: Any,
) -> APIRouter:
    router = APIRouter()

    # --- Model Provider Diagnostics ---
    @router.get("/api/ai/models", tags=["AI Models & Config"])
    def get_model_status() -> dict[str, Any]:
        """Inspect Gemini / Ollama / fallback availability without exposing secrets."""
        return model_router.status()

    # --- Avatar Event API (Phase 11) ---
    @router.get("/api/avatar/state", tags=["Avatar Event API"])
    def get_avatar_state(session_id: str | None = Query(default=None)) -> dict[str, Any]:
        """Return latest canonical avatar state and progress for frontend 3D animation."""
        return avatar_bus.get_state(session_id).model_dump()

    @router.post("/api/avatar/state", tags=["Avatar Event API"])
    def publish_avatar_state(payload: AvatarStateUpdateRequest) -> dict[str, Any]:
        """Publish an avatar state transition (e.g. listening, speaking, idle)."""
        return avatar_bus.emit(
            session_id=payload.session_id,
            state=payload.state,
            status_message=payload.status_message,
            progress_percent=payload.progress_percent,
            task_id=payload.task_id,
        ).model_dump()

    @router.get("/api/avatar/events", tags=["Avatar Event API"])
    def list_avatar_events(
        session_id: str | None = Query(default=None),
        limit: int = Query(default=30, ge=1, le=200),
    ) -> dict[str, Any]:
        """Poll recent avatar state transitions with timestamps and execution outcomes."""
        evts = [e.model_dump() for e in avatar_bus.list_events(session_id=session_id, limit=limit)]
        return {"count": len(evts), "events": evts}

    @router.get("/api/avatar/events/stream", tags=["Avatar Event API"])
    async def stream_avatar_events(session_id: str | None = Query(default=None)) -> StreamingResponse:
        """Server-Sent Events (SSE) stream for live 3D avatar synchronization."""
        return StreamingResponse(
            avatar_bus.stream(session_id=session_id),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # --- Live Agent Activity & Controlled Execution API (Phase 2 & Phase 12) ---
    @router.get("/api/agent/activity", tags=["Agent Activity & Planning"])
    def get_agent_activity(session_id: str | None = Query(default=None)) -> dict[str, Any]:
        """Return user-facing current goal, plan steps, pending approvals, progress, and results."""
        return planner.get_activity(session_id)

    @router.post("/api/agent/plan", tags=["Agent Activity & Planning"])
    def create_agent_plan(payload: AgentPlanRequest) -> dict[str, Any]:
        """Understand natural command, plan steps, and issue approval-gated proposal."""
        return planner.understand_and_plan(payload).model_dump()

    @router.post("/api/agent/approve", tags=["Agent Activity & Planning"])
    def approve_agent_plan(payload: AgentDecisionRequest) -> dict[str, Any]:
        """Approve pending plan with single-use token, execute steps, and verify results."""
        try:
            return planner.approve_and_execute(payload).model_dump()
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/agent/reject", tags=["Agent Activity & Planning"])
    def reject_agent_plan(payload: AgentDecisionRequest) -> dict[str, Any]:
        """Reject a proposed agent plan without executing any steps."""
        try:
            return planner.reject_plan(payload).model_dump()
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/agent/pause", tags=["Agent Activity & Planning"])
    def pause_agent_plan(payload: AgentDecisionRequest) -> dict[str, Any]:
        """Pause an active agent plan cleanly."""
        try:
            return planner.pause_plan(payload).model_dump()
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/agent/resume", tags=["Agent Activity & Planning"])
    def resume_agent_plan(payload: AgentDecisionRequest) -> dict[str, Any]:
        """Resume and execute a paused agent plan."""
        try:
            return planner.resume_plan(payload).model_dump()
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/agent/cancel", tags=["Agent Activity & Planning"])
    def cancel_agent_plan(payload: AgentDecisionRequest) -> dict[str, Any]:
        """Cancel a proposed or paused agent plan."""
        try:
            return planner.cancel_plan(payload).model_dump()
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/agent/stop", tags=["Agent Activity & Planning"])
    def emergency_stop_agent(session_id: str | None = Query(default=None)) -> dict[str, Any]:
        """Emergency stop across both agent plans and active desktop automation."""
        return planner.emergency_stop_all(session_id=session_id)

    # --- Optional SQLite Assistant Memory API (Phase 9) ---
    @router.get("/api/memory", tags=["Assistant Memory (SQLite)"])
    def read_assistant_memory(profile_id: str = Query(default="default")) -> dict[str, Any]:
        """Read non-sensitive assistant preferences, subjects, and task history."""
        return memory_store.get_memory(profile_id)

    @router.put("/api/memory", tags=["Assistant Memory (SQLite)"])
    def update_assistant_memory(payload: MemoryUpdateRequest) -> dict[str, Any]:
        """Update user-approved assistant preferences (blocks secrets and clinical records)."""
        try:
            return memory_store.update_memory(
                profile_id=payload.profile_id,
                preferred_language=payload.preferred_language,
                frequently_used_apps=payload.frequently_used_apps,
                study_subjects=payload.study_subjects,
                preferences=payload.preferences,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.delete("/api/memory/{key}", tags=["Assistant Memory (SQLite)"])
    def delete_assistant_memory_key(key: str, profile_id: str = Query(default="default")) -> dict[str, Any]:
        """Delete one stored assistant preference key."""
        return memory_store.delete_preference_key(key, profile_id=profile_id)

    @router.post("/api/memory/clear", tags=["Assistant Memory (SQLite)"])
    def clear_assistant_memory(profile_id: str = Query(default="default")) -> dict[str, Any]:
        """Wipe assistant SQLite preference and task-history records (separate from healthcare DB)."""
        return memory_store.clear_memory(profile_id=profile_id)

    # --- Personal Automation Routines API (Phase 7) ---
    @router.get("/api/routines", tags=["Automation Routines"])
    def list_routines() -> dict[str, Any]:
        """List built-in preset routines and user-saved custom routines."""
        rm = routine_getter()
        if rm is None:
            return {"presets": [], "custom_routines": memory_store.list_routines(), "scheduler_running": False}
        return rm.list_routines()

    @router.post("/api/routines", tags=["Automation Routines"])
    def save_custom_routine(payload: RoutineCreateRequest) -> dict[str, Any]:
        """Create or update a configurable custom automation routine."""
        rm = routine_getter()
        if rm is not None:
            return rm.create_or_update_custom(
                routine_id=payload.routine_id,
                name=payload.name,
                description=payload.description,
                steps=payload.steps,
                schedule_cron=payload.schedule_cron,
            )
        return memory_store.save_routine(
            routine_id=payload.routine_id,
            name=payload.name,
            description=payload.description,
            steps=payload.steps,
            schedule_cron=payload.schedule_cron,
        )

    @router.post("/api/routines/{routine_id}/run", tags=["Automation Routines"])
    def run_routine(routine_id: str, payload: RoutineRunRequest) -> dict[str, Any]:
        """Convert a routine into an explicit approval-gated agent plan."""
        rm = routine_getter()
        if rm is None:
            raise HTTPException(status_code=503, detail="Routine manager unavailable.")
        routine = rm.get_routine(routine_id)
        briefing = rm.build_routine_briefing(routine)
        plan = planner.understand_and_plan(
            AgentPlanRequest(
                session_id=payload.session_id,
                command=f"Run routine {routine.get('preset_type') or routine.get('name')}",
            )
        )
        return {"routine_briefing": briefing, "agent_plan": plan.model_dump()}

    @router.post("/api/routines/{routine_id}/pause", tags=["Automation Routines"])
    def pause_routine(routine_id: str) -> dict[str, Any]:
        rm = routine_getter()
        if rm is None:
            raise HTTPException(status_code=503, detail="Routine manager unavailable.")
        return rm.pause_routine(routine_id)

    @router.post("/api/routines/{routine_id}/resume", tags=["Automation Routines"])
    def resume_routine(routine_id: str) -> dict[str, Any]:
        rm = routine_getter()
        if rm is None:
            raise HTTPException(status_code=503, detail="Routine manager unavailable.")
        return rm.resume_routine(routine_id)

    @router.delete("/api/routines/{routine_id}", tags=["Automation Routines"])
    def delete_routine(routine_id: str) -> dict[str, Any]:
        rm = routine_getter()
        if rm is None:
            raise HTTPException(status_code=503, detail="Routine manager unavailable.")
        return rm.cancel_or_delete(routine_id)

    return router
