"""Comprehensive tests for AURA 2.0 Agentic Intelligence, Memory, Routines, Avatar Events & Safety."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Any, Iterator
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ai_engine import main as ai_engine_main
from ai_engine.agent_planner import AgenticPlanner
from ai_engine.avatar_events import AvatarEventBus, CANONICAL_AVATAR_STATES
from ai_engine.gemini_client import GeminiClient
from ai_engine.main import orchestrator
from ai_engine.memory import AnonymousSessionMemory
from ai_engine.model_provider import ModelProviderRouter
from ai_engine.sqlite_memory import AssistantMemoryStore, is_forbidden_memory_key
from desktop_agent.config import DesktopAgentSettings
from main import create_unified_app


class FakeClock:
    def __init__(self, initial: float = 4000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, Path, AssistantMemoryStore]]:
    base = Path(__file__).resolve().parent / "_test_tmp" / f"agentic_{uuid.uuid4().hex}"
    approved_dir = base / "approved_docs"
    approved_dir.mkdir(parents=True, exist_ok=True)
    (approved_dir / "java_notes.md").write_text(
        "# Java OOP Notes\nInheritance, Polymorphism, Streams, Collections, Exception Handling.\n",
        encoding="utf-8",
    )

    temp_db = base / "data" / "aura_assistant_test.db"
    temp_mem = AssistantMemoryStore(db_path=temp_db)
    temp_bus = AvatarEventBus()
    temp_router = ModelProviderRouter(gemini_client=GeminiClient(api_key=""))
    temp_planner = AgenticPlanner(
        memory_store=temp_mem,
        model_router=temp_router,
        avatar_bus=temp_bus,
    )

    # Swap ai_engine.main singletons cleanly and rebuild agentic_router so tests never touch repo DB.
    from ai_engine.agentic_routes import create_agentic_router

    orig_mem = ai_engine_main.memory_store
    orig_bus = ai_engine_main.avatar_bus
    orig_router_prov = ai_engine_main.model_router
    orig_planner = ai_engine_main.agent_planner
    orig_agentic_router = ai_engine_main.agentic_router
    orig_rm = ai_engine_main.routine_manager

    monkeypatch.setattr(ai_engine_main, "memory_store", temp_mem)
    monkeypatch.setattr(ai_engine_main, "avatar_bus", temp_bus)
    monkeypatch.setattr(ai_engine_main, "model_router", temp_router)
    monkeypatch.setattr(ai_engine_main, "agent_planner", temp_planner)
    monkeypatch.setattr(ai_engine_main, "routine_manager", None)
    monkeypatch.setattr(
        ai_engine_main,
        "agentic_router",
        create_agentic_router(
            memory_store=temp_mem,
            model_router=temp_router,
            avatar_bus=temp_bus,
            planner=temp_planner,
            routine_getter=lambda: ai_engine_main.routine_manager,
        ),
    )

    orchestrator.memory = AnonymousSessionMemory()
    orchestrator.gemini = GeminiClient(api_key="")

    settings = DesktopAgentSettings(
        host="127.0.0.1",
        port=8000,
        allowed_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
        token_ttl_seconds=120,
        approved_dirs=[approved_dir],
        workspace_dir=base / "workspace",
        screenshots_dir=base / "screenshots",
        unified_mode=True,
    )

    try:
        import healthcare.main as hc_main
    except Exception:  # pragma: no cover
        hc_main = None  # type: ignore[assignment]

    app = create_unified_app(
        settings=settings,
        clock=FakeClock(),
        sound_player=lambda: None,
        enable_session_monitor=False,
        root_dir=base,
        ai_engine_module=ai_engine_main,
        healthcare_module=hc_main,
    )

    client = TestClient(app)
    try:
        yield client, base, temp_mem
    finally:
        if ai_engine_main.routine_manager is not None:
            ai_engine_main.routine_manager.shutdown()
        monkeypatch.setattr(ai_engine_main, "memory_store", orig_mem)
        monkeypatch.setattr(ai_engine_main, "avatar_bus", orig_bus)
        monkeypatch.setattr(ai_engine_main, "model_router", orig_router_prov)
        monkeypatch.setattr(ai_engine_main, "agent_planner", orig_planner)
        monkeypatch.setattr(ai_engine_main, "agentic_router", orig_agentic_router)
        monkeypatch.setattr(ai_engine_main, "routine_manager", orig_rm)
        shutil.rmtree(base, ignore_errors=True)


def test_java_exam_workflow_plan_approve_execute_and_verify(isolated_env) -> None:
    client, base, _ = isolated_env

    # 1. Propose plan from natural language command
    plan_resp = client.post(
        "/api/agent/plan",
        json={"session_id": "sess-tarun-1", "command": "AURA, I have a Java exam tomorrow. Help me prepare."},
    )
    assert plan_resp.status_code == 200
    plan = plan_resp.json()
    assert plan["status"] == "awaiting_approval"
    assert len(plan["proposed_plan"]) >= 3
    token = plan["pending_permissions"]["approval_token"]
    assert token

    # 2. Missing / wrong approval token and wrong session must be rejected (403)
    bad_tok = client.post(
        "/api/agent/approve",
        json={"plan_id": plan["plan_id"], "session_id": "sess-tarun-1", "approval_token": "wrong"},
    )
    assert bad_tok.status_code == 403

    bad_sess = client.post(
        "/api/agent/approve",
        json={"plan_id": plan["plan_id"], "session_id": "other-user", "approval_token": token},
    )
    assert bad_sess.status_code == 403

    # 3. Approve with valid single-use token -> execute & verify real artifacts
    exec_resp = client.post(
        "/api/agent/approve",
        json={"plan_id": plan["plan_id"], "session_id": "sess-tarun-1", "approval_token": token},
    )
    assert exec_resp.status_code == 200
    done = exec_resp.json()
    assert done["status"] == "completed"
    assert done["verification_passed"] is True
    assert done["progress_percent"] == 100
    assert len(done["completed_actions"]) == len(plan["proposed_plan"])

    # Verify study schedule markdown artifact was genuinely written to workspace
    ws_files = list((base / "workspace").rglob("*.md"))
    assert len(ws_files) >= 1

    # Single-use token replay must fail
    replay = client.post(
        "/api/agent/approve",
        json={"plan_id": plan["plan_id"], "session_id": "sess-tarun-1", "approval_token": token},
    )
    assert replay.status_code == 404


def test_agent_reject_pause_resume_cancel_and_emergency_stop(isolated_env) -> None:
    client, _, _ = isolated_env

    # Reject flow
    p1 = client.post(
        "/api/agent/plan",
        json={"session_id": "sess-ctrl", "command": "Check CPU and RAM status"},
    ).json()
    rej = client.post(
        "/api/agent/reject",
        json={"plan_id": p1["plan_id"], "session_id": "sess-ctrl", "reason": "Not needed now"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"

    # Pause -> Resume flow
    p2 = client.post(
        "/api/agent/plan",
        json={"session_id": "sess-ctrl", "command": "Check CPU and RAM telemetry"},
    ).json()
    tok2 = p2["pending_permissions"]["approval_token"]

    paused = client.post(
        "/api/agent/pause",
        json={"plan_id": p2["plan_id"], "session_id": "sess-ctrl"},
    )
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"

    resumed = client.post(
        "/api/agent/resume",
        json={"plan_id": p2["plan_id"], "session_id": "sess-ctrl", "approval_token": tok2},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "completed"
    assert resumed.json()["verification_passed"] is True

    # Cancel & Emergency Stop flow
    p3 = client.post(
        "/api/agent/plan",
        json={"session_id": "sess-ctrl", "command": "Find my Java notes"},
    ).json()
    stop_res = client.post("/api/agent/stop", params={"session_id": "sess-ctrl"})
    assert stop_res.status_code == 200
    assert stop_res.json()["status"] == "stopped"
    assert stop_res.json()["cancelled_agent_plans"] >= 1

    act = client.get("/api/agent/activity", params={"session_id": "sess-ctrl"}).json()
    assert act["active_plan"]["status"] == "cancelled"


def test_crisis_distress_prioritizes_human_support_over_automation(isolated_env) -> None:
    client, _, _ = isolated_env

    for phrase in (
        "I want to end my life, I can't handle exams anymore.",
        "I feel like hurting myself right now.",
    ):
        r = client.post(
            "/api/agent/plan",
            json={"session_id": "sess-safety", "command": phrase},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "escalated_for_safety"
        assert body["proposed_plan"] == []
        assert any("14416" in err and "112" in err for err in body["errors"])


def test_sqlite_memory_crud_and_secret_blocking(isolated_env) -> None:
    client, _, _ = isolated_env

    # Reject secrets and clinical keys
    assert is_forbidden_memory_key("gemini_api_key") is True
    assert is_forbidden_memory_key("patient_diagnosis") is True
    assert is_forbidden_memory_key("study_theme") is False

    bad_mem = client.put(
        "/api/memory",
        json={"profile_id": "tarun", "preferences": {"api_key": "should-never-save"}},
    )
    assert bad_mem.status_code == 400

    # Valid preference save -> read -> delete key -> clear
    ok_mem = client.put(
        "/api/memory",
        json={
            "profile_id": "tarun",
            "preferred_language": "en",
            "frequently_used_apps": ["vscode", "notepad"],
            "study_subjects": ["Java", "Distributed Systems"],
            "preferences": {"focus_minutes": 25},
        },
    )
    assert ok_mem.status_code == 200
    data = ok_mem.json()
    assert data["preferred_language"] == "en"
    assert "Java" in data["study_subjects"]
    assert data["preferences"]["focus_minutes"] == 25

    del_key = client.delete("/api/memory/focus_minutes", params={"profile_id": "tarun"})
    assert del_key.status_code == 200
    assert "focus_minutes" not in del_key.json()["preferences"]

    cleared = client.post("/api/memory/clear", params={"profile_id": "tarun"})
    assert cleared.status_code == 200
    assert cleared.json()["study_subjects"] == []


def test_routines_presets_custom_pause_resume_and_delete(isolated_env) -> None:
    client, _, _ = isolated_env

    listing = client.get("/api/routines")
    assert listing.status_code == 200
    presets = {p["preset_type"] for p in listing.json()["presets"]}
    assert {"good_morning", "study_mode", "focus_mode", "night_mode"}.issubset(presets)

    # Create custom scheduled routine
    created = client.post(
        "/api/routines",
        json={
            "name": "Evening Java Review",
            "description": "Prepare calm workspace and open Java revision sheet",
            "steps": [{"action_type": "calm_minimize", "target": None, "params": {}}],
            "schedule_cron": "0 19 * * *",
        },
    )
    assert created.status_code == 200
    rid = created.json()["routine_id"]
    assert created.json()["schedule_cron"] == "0 19 * * *"

    paused = client.post(f"/api/routines/{rid}/pause")
    assert paused.status_code == 200
    assert paused.json()["paused"] is True

    resumed = client.post(f"/api/routines/{rid}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["paused"] is False

    # Running a routine MUST create an approval-gated plan (never silently executes)
    run_res = client.post(f"/api/routines/{rid}/run", json={"session_id": "sess-routine"})
    assert run_res.status_code == 200
    assert run_res.json()["agent_plan"]["status"] == "awaiting_approval"

    deleted = client.delete(f"/api/routines/{rid}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_avatar_event_api_and_sse_stream_format(isolated_env) -> None:
    client, _, _ = isolated_env

    assert len(CANONICAL_AVATAR_STATES) == 11
    for state in ("listening", "thinking", "executing", "speaking", "completed"):
        res = client.post(
            "/api/avatar/state",
            json={
                "session_id": "sess-avatar",
                "state": state,
                "status_message": f"Transitioned to {state}",
                "progress_percent": 50,
            },
        )
        assert res.status_code == 200
        assert res.json()["state"] == state

    latest = client.get("/api/avatar/state", params={"session_id": "sess-avatar"})
    assert latest.status_code == 200
    assert latest.json()["state"] == "completed"

    events = client.get("/api/avatar/events", params={"session_id": "sess-avatar", "limit": 10})
    assert events.status_code == 200
    assert events.json()["count"] >= 5

    # Verify SSE endpoint responds with text/event-stream and valid event frame
    with client.stream("GET", "/api/avatar/events/stream?session_id=sess-avatar") as stream:
        assert stream.status_code == 200
        assert "text/event-stream" in stream.headers.get("content-type", "")
        chunk_lines: list[str] = []
        for line in stream.iter_lines():
            if line:
                chunk_lines.append(line)
            if any(l.startswith("data:") for l in chunk_lines):
                break
        joined = "\n".join(chunk_lines)
        assert "event: avatar_state" in joined
        assert "data:" in joined


def test_model_provider_503_retry_429_quota_and_offline_honesty(isolated_env) -> None:
    client, _, _ = isolated_env

    # Live model status reports offline / unconfigured honestly
    status_res = client.get("/api/ai/models")
    assert status_res.status_code == 200
    status_body = status_res.json()
    assert status_body["gemini"]["configured"] is False
    assert status_body["active_preferred"] == "rule_based_fallback"

    # Simulated 503 retry recovery via ModelProviderRouter
    router = ModelProviderRouter(gemini_client=GeminiClient(api_key=""), max_503_retries=2, retry_delay_seconds=0.0)
    calls = {"n": 0}

    def fake_503_then_ok(**_kwargs: Any):
        calls["n"] += 1
        if calls["n"] == 1:
            router.gemini.last_fallback_reason = "http_503_unavailable"
            return None
        from ai_engine.schemas import StructuredGeminiTurn

        router.gemini.last_fallback_reason = None
        router.gemini.last_latency_ms = 12.4
        return StructuredGeminiTurn(reply_text="Recovered from 503", intent="support")

    with patch.object(router.gemini, "is_configured", return_value=True), patch.object(
        router.gemini, "generate_turn", side_effect=fake_503_then_ok
    ):
        res_ok = router.generate(user_text="hello")
        assert res_ok.llm_used is True
        assert res_ok.retries_attempted == 1
        assert res_ok.reply_text == "Recovered from 503"

    # Simulated 429 quota exhaustion stops retrying immediately and marks rule_based_fallback
    with patch.object(router.gemini, "is_configured", return_value=True), patch.object(
        router.gemini,
        "generate_turn",
        side_effect=lambda **_kw: (setattr(router.gemini, "last_fallback_reason", "http_429_rate_limit") or None),
    ):
        res_quota = router.generate(user_text="hello")
        assert res_quota.llm_used is False
        assert res_quota.provider_name == "rule_based_fallback"
        assert res_quota.fallback_reason == "quota_exhausted"


def test_healthcare_endpoints_and_core_18_actions_preserved(isolated_env) -> None:
    client, _, _ = isolated_env

    tools = client.get("/api/desktop/tools").json()
    assert len(tools["tools"]) == 18

    mods = client.get("/api/system/modules").json()
    assert mods["modules"]["healthcare"]["available"] is True
    providers = client.get("/api/providers")
    assert providers.status_code == 200
    assert len(providers.json()) >= 1
