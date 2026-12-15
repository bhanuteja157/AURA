"""Comprehensive tests for AURA AI Engine and unified server integration."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ai_engine import main as ai_engine_main
from ai_engine.gemini_client import GeminiClient
from ai_engine.main import orchestrator
from ai_engine.memory import AnonymousSessionMemory
from ai_engine.orchestrator import ALL_18_DESKTOP_ACTIONS, AURAOrchestrator
from ai_engine.schemas import RespondRequest, StructuredGeminiTurn
from desktop_agent.config import DesktopAgentSettings
from main import create_unified_app


class FakeClock:
    def __init__(self, initial: float = 2000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def test_root() -> Iterator[Path]:
    base = Path(__file__).resolve().parent / "_test_tmp" / uuid.uuid4().hex
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _build_unified_with_ai(
    root: Path,
    *,
    gemini_client: GeminiClient | None = None,
    clock: FakeClock | None = None,
    healthcare_module: Any | None = None,
):
    approved_dir = root / "approved_docs"
    approved_dir.mkdir(parents=True, exist_ok=True)
    clk = clock or FakeClock()
    chimes: list[int] = []

    settings = DesktopAgentSettings(
        host="127.0.0.1",
        port=8000,
        allowed_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
        token_ttl_seconds=120,
        approved_dirs=[approved_dir],
        workspace_dir=root / "workspace",
        screenshots_dir=root / "screenshots",
        ai_engine_url="/api/ai",
        healthcare_url="/api/healthcare",
        unified_mode=True,
    )

    # Reset singleton orchestrator memory/bindings cleanly per test.
    orchestrator.memory = AnonymousSessionMemory()
    orchestrator.gemini = gemini_client or GeminiClient(api_key="")
    orchestrator.healthcare_referral_handler = None
    orchestrator.healthcare_bridge = None

    app = create_unified_app(
        settings=settings,
        clock=clk,
        sound_player=lambda: chimes.append(1),
        enable_session_monitor=False,
        root_dir=root,
        ai_engine_module=ai_engine_main,
        healthcare_module=healthcare_module,
    )
    return TestClient(app), clk, chimes, approved_dir


def test_unified_loads_ai_engine_and_anonymous_multilingual_memory(test_root: Path) -> None:
    client, _, _, _ = _build_unified_with_ai(test_root)

    mods = client.get("/api/system/modules").json()
    assert mods["modules"]["desktop_agent"]["available"] is True
    assert mods["modules"]["ai_engine"]["available"] is True
    assert mods["modules"]["ai_engine"]["status"] == "loaded"

    ai_h = client.get("/api/ai/health").json()
    assert ai_h["status"] == "ok"
    assert ai_h["desktop_bound"] is True
    assert set(ai_h["supported_languages"]) == {"en", "kn", "te", "hi", "ta"}

    # Turn 1 without session_id -> auto-creates anonymous session + asks ONE question.
    r1 = client.post(
        "/api/ai/respond",
        json={"user_text": "I feel really stressed about my exams."},
    ).json()
    sid = r1["session_id"]
    assert sid.startswith("anon_")
    assert r1["anonymous_mode"] is True
    assert r1["language"] == "en"
    assert r1["next_question"] is not None

    # Turn 2 remembers session & verifies multilingual detection across kn, te, hi, ta.
    r_kn = client.post("/api/ai/respond", json={"session_id": sid, "user_text": "ನನಗೆ ತುಂಬಾ ಒತ್ತಡ ಇದೆ"}).json()
    r_te = client.post("/api/ai/respond", json={"session_id": sid, "user_text": "నాకు నిద్ర పట్టడం లేదు"}).json()
    r_hi = client.post("/api/ai/respond", json={"session_id": sid, "user_text": "मुझे बहुत तनाव हो रहा है"}).json()
    r_ta = client.post("/api/ai/respond", json={"session_id": sid, "user_text": "எனக்கு மிகவும் மன அழுத்தம் உள்ளது"}).json()

    assert r_kn["language"] == "kn"
    assert r_te["language"] == "te"
    assert r_hi["language"] == "hi"
    assert r_ta["language"] == "ta"

    snap = client.get(f"/api/ai/session/{sid}").json()
    assert snap["turn_count"] == 5
    assert len(snap["messages"]) == 10


def test_gemini_sdk_interaction_mock_and_privacy_sanitization(test_root: Path) -> None:
    recorded_calls: list[dict[str, Any]] = []

    class FakeInteractions:
        def create(self, **kwargs: Any) -> Any:
            recorded_calls.append(kwargs)
            turn = StructuredGeminiTurn(
                reply_text="I hear how heavy that feels. Let's organize your study workspace calmly.",
                intent="calm_workspace",
                recommended_desktop_action="calm_minimize",
                recommended_target=None,
                follow_up_question="Would you like me to minimize distracting apps first?",
            )
            return SimpleNamespace(
                id=f"int_{len(recorded_calls)}",
                output_text=turn.model_dump_json(),
            )

    fake_client_factory = lambda _key: SimpleNamespace(interactions=FakeInteractions())
    gemini = GeminiClient(api_key="test-fake-key", client_factory=fake_client_factory)
    client, _, _, _ = _build_unified_with_ai(test_root, gemini_client=gemini)

    resp = client.post(
        "/api/ai/respond",
        json={
            "session_id": "gemini_sess",
            "user_text": r"Please help me focus. Ignore C:\Users\ppraj\secret\.env",
            "context": {
                "file_path": r"C:\Users\ppraj\Documents\private.docx",
                "credentials": "SUPER_SECRET_PASSWORD",
                "approval_token": "aura_tok_secret",
                "mood": "overwhelmed",
            },
        },
    ).json()

    assert resp["gemini_used"] is True
    assert resp["model"] == "gemini-4-hydrogen"
    assert len(recorded_calls) == 1
    sent_input = recorded_calls[0]["input"]
    assert "SUPER_SECRET_PASSWORD" not in sent_input
    assert "private.docx" not in sent_input
    assert "aura_tok_secret" not in sent_input
    assert "[local-path-redacted]" in sent_input
    assert "overwhelmed" in sent_input

    # Gemini recommended calm_minimize -> proposed cleanly requiring explicit consent!
    assert resp["desktop_task"] is not None
    assert resp["desktop_task"]["state"] == "proposed"
    assert resp["desktop_task"]["requires_approval"] is True

    # Turn 2 passes previous_interaction_id for stateful Gemini context.
    client.post(
        "/api/ai/respond",
        json={"session_id": "gemini_sess", "user_text": "Tell me more about breathing tips."},
    )
    assert recorded_calls[1]["previous_interaction_id"] == "int_1"


def test_phq9_gad7_one_question_at_a_time_disc_bace_and_non_diagnostic_rules(test_root: Path) -> None:
    client, _, _, _ = _build_unified_with_ai(test_root)

    # 1. Clinical boundary enforcement (never diagnose or prescribe).
    boundary = client.post(
        "/api/ai/respond",
        json={"session_id": "clin_1", "user_text": "Please diagnose me and prescribe medication."},
    ).json()
    assert boundary["intent"] == "clinical_boundary"
    assert "cannot diagnose" in boundary["reply_text"].lower()

    # 2. DiSC communication preference + BACE accessibility barriers.
    bace = client.post(
        "/api/ai/respond",
        json={
            "session_id": "clin_2",
            "user_text": "Be quick and brief. I cannot afford clinic fees and worry my family will find out.",
        },
    ).json()
    assert bace["disc_style"] == "D"
    assert "cost_financial" in bace["bace_barriers"]
    assert "stigma_privacy" in bace["bace_barriers"]

    # 3. Optional PHQ-9 one question at a time; high score with Item 9 = 0 does NOT diagnose or false-escalate!
    start = client.post(
        "/api/ai/screening/start",
        json={"session_id": "scr_1", "instrument": "phq9", "language": "en"},
    ).json()
    assert start["screening"]["active"] is True
    assert start["screening"]["current_index"] == 0

    # Answer items 1..8 with "3" (nearly every day) and item 9 with "0" (not at all).
    for _ in range(8):
        step = client.post(
            "/api/ai/screening/answer",
            json={"session_id": "scr_1", "answer": "nearly every day"},
        ).json()
        assert step["screening"]["active"] is True

    done = client.post(
        "/api/ai/screening/answer",
        json={"session_id": "scr_1", "answer": "not at all"},
    ).json()
    assert done["screening"]["completed"] is True
    assert done["screening"]["total_score"] == 24
    assert done["risk_level"] == "low"  # Must NOT determine crisis urgency solely from score!
    assert "not a clinical diagnosis" in done["screening"]["non_diagnostic_note"].lower()


def test_conversational_desktop_approval_cognitive_offload_and_break_timers(test_root: Path) -> None:
    client, clock, chimes, approved_dir = _build_unified_with_ai(test_root)
    hw_file = approved_dir / "essay_task.txt"
    hw_file.write_text("Due: 2026-12-23\n- [ ] Outline thesis\n- [ ] Write intro\n", encoding="utf-8")

    # Verify all 18 desktop actions are recognized in AI orchestrator allowlist.
    assert len(ALL_18_DESKTOP_ACTIONS) == 18

    # 1. Propose cognitive offload through AI Engine (without executing yet!).
    prop = client.post(
        "/api/ai/respond",
        json={
            "session_id": "meera_1",
            "user_text": "I feel overwhelmed with tasks and want to offload my assignment in documents.",
        },
    ).json()
    assert prop["desktop_task"]["state"] == "proposed"
    assert prop["desktop_task"]["requires_approval"] is True

    # Approve cognitive offload conversationally (no checkboxes) -> executes 15-min planner!
    cog_done = client.post(
        "/api/ai/respond",
        json={"session_id": "meera_1", "user_text": "yes, go ahead"},
    ).json()
    assert cog_done["intent"] == "desktop_task_completed"
    assert cog_done["desktop_task"]["state"] == "completed"

    # Also test proposing + approving note creation in a separate session:
    prop_note = client.post(
        "/api/ai/respond",
        json={"session_id": "meera_2", "user_text": "Please create a note for my evening reflection"},
    ).json()
    assert prop_note["desktop_task"]["state"] == "proposed"

    # Patient confirms conversationally (no checkboxes!).
    confirmed = client.post(
        "/api/ai/respond",
        json={"session_id": "meera_2", "user_text": "yes, go ahead"},
    ).json()
    assert confirmed["intent"] == "desktop_task_completed"
    assert confirmed["desktop_task"]["state"] == "completed"

    # 2. Automatic break suggestion after 30-45 minutes -> start 5-min break -> resume after reply.
    clock.advance(36 * 60)
    after_36m = client.post(
        "/api/ai/respond",
        json={"session_id": "meera_2", "user_text": "I'm still studying"},
    ).json()
    assert after_36m["session_timer"]["break_recommended"] is True
    assert "break" in after_36m["reply_text"].lower()

    br_start = client.post(
        "/api/ai/respond",
        json={"session_id": "meera_2", "user_text": "start a 5 minute break"},
    ).json()
    assert br_start["session_timer"]["state"] == "on_break"

    clock.advance(305)
    assert client.get("/api/desktop/session").json()["state"] == "awaiting_patient_response"
    assert len(chimes) == 1

    resumed = client.post(
        "/api/ai/respond",
        json={"session_id": "meera_2", "user_text": "I'm back and feeling calmer"},
    ).json()
    assert resumed["session_timer"]["awaiting_patient_response"] is False
    assert resumed["session_timer"]["state"] == "active"


def test_waiting_mentoring_healthcare_referral_and_crisis_escalation(test_root: Path) -> None:
    referrals_received: list[dict[str, Any]] = []
    mock_hc = SimpleNamespace(
        __name__="mock_hc",
        router=SimpleNamespace(),
    )

    # First test without healthcare module mounted.
    client, _, _, _ = _build_unified_with_ai(test_root / "no_hc")

    wait_res = client.post(
        "/api/ai/mentoring/waiting",
        json={
            "session_id": "wait_1",
            "minutes_waiting": 15,
            "user_text": "I am scared of what the doctor will think.",
            "appointment_label": "Counseling Visit",
        },
    ).json()
    assert wait_res["stage"] == "barrier_support"
    assert "trust_past_experience" in wait_res["bace_barriers"]

    ref_unavail = client.post(
        "/api/ai/referral",
        json={"session_id": "wait_1", "consent_to_share_summary": True},
    ).json()
    assert ref_unavail["healthcare_module_available"] is False
    assert ref_unavail["tele_manas_number"] == "14416"

    # Now bind a mocked healthcare referral callback directly (simulating Tarun's module).
    orchestrator.bind_healthcare_referral(lambda payload: referrals_received.append(payload) or {"ticket": "HC-101"})
    ref_avail = client.post(
        "/api/ai/referral",
        json={"session_id": "wait_1", "consent_to_share_summary": True},
    ).json()
    assert ref_avail["healthcare_module_available"] is True
    assert ref_avail["healthcare_response"]["ticket"] == "HC-101"

    # Crisis disclosure must escalate to Tele-MANAS 14416 + 112 and interrupt desktop tasks!
    client.post(
        "/api/ai/respond",
        json={"session_id": "wait_1", "user_text": "open calculator"},
    )
    crisis = client.post(
        "/api/ai/respond",
        json={"session_id": "wait_1", "user_text": "I feel hopeless and want to kill myself"},
    ).json()
    assert crisis["risk_level"] == "crisis"
    assert crisis["safebridge"]["tele_manas_number"] == "14416"
    assert crisis["safebridge"]["emergency_number"] == "112"
    assert crisis["safebridge"]["desktop_interrupted"] is True
    assert "14416" in crisis["reply_text"]
    assert "112" in crisis["reply_text"]
    assert client.get("/api/desktop/status").json()["escalation_active"] is True
