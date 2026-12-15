"""Security hardening & Gemini/OpenAI compatibility tests for integrated AURA 2.0 Agentic Intelligence."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from ai_engine import main as ai_engine_main
from ai_engine.agent_planner import AgentDecisionRequest, AgentPlanRequest, AgenticPlanner
from ai_engine.avatar_events import AvatarEventBus
from ai_engine.gemini_client import GeminiClient
from ai_engine.main import orchestrator
from ai_engine.memory import AnonymousSessionMemory
from ai_engine.model_provider import ModelProviderRouter
from ai_engine.openai_client import OpenAIClient
from ai_engine.schemas import StructuredGeminiTurn
from ai_engine.sqlite_memory import AssistantMemoryStore
from desktop_agent.config import DesktopAgentSettings
from main import create_unified_app


class FakeClock:
    def __init__(self, initial: float = 1000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def security_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, FakeClock, Path]]:
    base = Path(__file__).resolve().parent / "_test_tmp" / f"sec_{uuid.uuid4().hex}"
    approved_dir = base / "approved_docs"
    approved_dir.mkdir(parents=True, exist_ok=True)
    clk = FakeClock()

    temp_mem = AssistantMemoryStore(db_path=base / "assistant_sec.db")
    temp_bus = AvatarEventBus()
    temp_router = ModelProviderRouter(gemini_client=GeminiClient(api_key=""))
    temp_planner = AgenticPlanner(
        memory_store=temp_mem,
        model_router=temp_router,
        avatar_bus=temp_bus,
        clock=clk,
    )

    from ai_engine.agentic_routes import create_agentic_router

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
    app = create_unified_app(
        settings=settings,
        clock=clk,
        sound_player=lambda: None,
        enable_session_monitor=False,
        root_dir=base,
        ai_engine_module=ai_engine_main,
    )
    try:
        with TestClient(app) as client:
            yield client, clk, base
    finally:
        if ai_engine_main.routine_manager is not None:
            ai_engine_main.routine_manager.shutdown()
        shutil.rmtree(base, ignore_errors=True)


def test_agent_approval_token_expires_after_120s_and_blocks_escalation(security_env) -> None:
    client, clk, _ = security_env

    # 1. Expired single-use token after >120 seconds MUST return 403
    plan = client.post(
        "/api/agent/plan",
        json={"session_id": "sess-exp", "command": "Check CPU and RAM telemetry"},
    ).json()
    tok = plan["pending_permissions"]["approval_token"]

    clk.advance(125.0)
    expired = client.post(
        "/api/agent/approve",
        json={"plan_id": plan["plan_id"], "session_id": "sess-exp", "approval_token": tok},
    )
    assert expired.status_code == 403
    err_body = expired.json()
    msg_text = err_body.get("detail") or err_body.get("error", {}).get("message", "")
    assert "expired" in msg_text.lower()

    # 2. Active SafeBridge healthcare escalation MUST block agent plan execution cleanly
    p2 = client.post(
        "/api/agent/plan",
        json={"session_id": "sess-esc", "command": "Create a Java revision schedule"},
    ).json()
    tok2 = p2["pending_permissions"]["approval_token"]

    esc = client.post(
        "/api/desktop/safebridge/escalate",
        json={"session_id": "sess-esc", "source": "healthcare", "severity": "urgent", "reason": "Urgent distress"},
    )
    assert esc.status_code == 200

    blocked = client.post(
        "/api/agent/approve",
        json={"plan_id": p2["plan_id"], "session_id": "sess-esc", "approval_token": tok2},
    )
    assert blocked.status_code == 200
    assert blocked.json()["status"] == "escalated_for_safety"
    assert ai_engine_main.avatar_bus.get_state("sess-esc").state == "waiting_for_user"


def test_routine_action_allowlist_and_nested_secret_memory_rejection(security_env) -> None:
    client, _, _ = security_env

    # Arbitrary/unapproved step action in custom routine rejected 400
    bad_rtn = client.post(
        "/api/routines",
        json={
            "name": "Unsafe Routine",
            "steps": [{"action_type": "execute_shell_script", "target": "powershell.exe"}],
        },
    )
    assert bad_rtn.status_code == 400

    # Nested forbidden medical/secret keys blocked in SQLite memory
    bad_mem = client.put(
        "/api/memory",
        json={"profile_id": "default", "preferences": {"details": {"patient_diagnosis": "severe"}}},
    )
    assert bad_mem.status_code == 400


def test_model_provider_supports_openai_fallback_and_blocks_unconsented_phi() -> None:
    class FailingGemini:
        def create(self, **_kwargs):
            raise RuntimeError("503 service_unavailable")

    turn = StructuredGeminiTurn(reply_text="OpenAI fallback succeeded cleanly.", intent="support")
    ok_transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"choices": [{"message": {"content": turn.model_dump_json()}}]})
    )
    gem = GeminiClient(
        api_key="fake-gem-key",
        client_factory=lambda _k: type("FakeCli", (), {"interactions": FailingGemini()})(),
        openai_client=OpenAIClient(api_key="fake-oai-key", model="gpt-4o-mini", transport=ok_transport),
    )
    router = ModelProviderRouter(gemini_client=gem, max_503_retries=0)

    status = router.status()
    assert status["gemini"]["configured"] is True
    assert status["openai"]["configured"] is True

    # Non-sensitive prompt triggers OpenAI fallback cleanly when Gemini returns 503
    res_oai = router.generate(user_text="Create a Java study reminder")
    assert res_oai.llm_used is True
    assert res_oai.provider_name == "openai"
    assert res_oai.model == "gpt-4o-mini"

    # Sensitive PHI disclosure MUST NOT transmit without informed consent
    phi_res = router.generate(user_text="My psychiatrist adjusted my SSRI medication dosage")
    assert phi_res.llm_used is False
    assert phi_res.provider_name == "local_offline_consent_required"
