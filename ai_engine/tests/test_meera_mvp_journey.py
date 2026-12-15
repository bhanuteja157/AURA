"""End-to-end unified backend integration test for the fictional Meera patient journey.

Exercises Desktop Agent + AI Engine + Healthcare/SafeBridge running inside ONE unified
FastAPI application (port 8000 architecture) using an isolated temporary SQLite DB,
temporary handoff PDF output directory, and temporary approved desktop workspace.
"""

from __future__ import annotations

import io
import shutil
import uuid
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from ai_engine import main as ai_engine_main
from ai_engine.gemini_client import GeminiClient
from ai_engine.main import orchestrator
from ai_engine.memory import AnonymousSessionMemory
from desktop_agent.config import DesktopAgentSettings
from healthcare import main as healthcare_main
from main import create_unified_app


class FakeClock:
    def __init__(self, initial: float = 5000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def meera_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, FakeClock, list[int], Path]]:
    base = Path(__file__).resolve().parent / "_test_tmp_meera" / uuid.uuid4().hex
    base.mkdir(parents=True, exist_ok=True)
    approved_dir = base / "documents"
    approved_dir.mkdir(parents=True, exist_ok=True)
    assignment = approved_dir / "Thermodynamics_Assignment.txt"
    assignment.write_text(
        "Section 1: Zeroth and First Laws of Thermodynamics\n"
        "Section 2: Entropy and Carnot Cycle Problems\n"
        "Deadline: Friday evening\n",
        encoding="utf-8",
    )

    db_path = base / "meera_aura_local.db"
    handoff_dir = base / "handoffs"
    handoff_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setattr(healthcare_main, "HANDOFF_DIR", handoff_dir)

    clk = FakeClock()
    chimes: list[int] = []

    settings = DesktopAgentSettings(
        host="127.0.0.1",
        port=8000,
        allowed_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
        token_ttl_seconds=120,
        approved_dirs=[approved_dir],
        workspace_dir=base / "workspace",
        screenshots_dir=base / "screenshots",
        ai_engine_url="/api/ai",
        healthcare_url="/api/healthcare",
        unified_mode=True,
    )

    orchestrator.memory = AnonymousSessionMemory()
    orchestrator.gemini = GeminiClient(api_key="")
    orchestrator.healthcare_referral_handler = None
    orchestrator.healthcare_bridge = None

    app = create_unified_app(
        settings=settings,
        clock=clk,
        sound_player=lambda: chimes.append(1),
        enable_session_monitor=False,
    )
    try:
        with TestClient(app) as client:
            yield client, clk, chimes, assignment
    finally:
        shutil.rmtree(base, ignore_errors=True)
        tmp_parent = Path(__file__).resolve().parent / "_test_tmp_meera"
        if tmp_parent.exists() and not any(tmp_parent.iterdir()):
            tmp_parent.rmdir()


def test_complete_meera_mvp_journey_unified_server(meera_env) -> None:
    client, clk, chimes, assignment = meera_env
    session_id = "meera_mvp_session_01"
    original_assignment_text = assignment.read_text(encoding="utf-8")

    # 1. Verify unified server loads Desktop Agent, AI Engine, and Healthcare on single app.
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["port"] == 8000
    assert health["modules"]["desktop_agent"]["available"] is True
    assert health["modules"]["ai_engine"]["available"] is True
    assert health["modules"]["healthcare"]["available"] is True
    assert health["database"]["status"] == "connected"
    assert client.get("/api/healthcare/health").json()["service"] == "healthcare"

    # 2. Anonymous Hindi/English onboarding (no login required, DiSC + BACE detection, 1 question/turn).
    t1 = client.post(
        "/api/ai/respond",
        json={
            "session_id": session_id,
            "user_text": "मुझे बहुत तनाव और चिंता हो रही है and I cannot afford expensive therapy",
        },
    )
    assert t1.status_code == 200
    d1 = t1.json()
    assert d1["language"] == "hi"
    assert d1["gemini_used"] is False
    assert "cost_financial" in d1["bace_barriers"]
    assert d1["next_question"] is not None

    # Switch conversationally to English with Steadiness cue & take 1 PHQ-9 reflection item (non-diagnostic).
    t2 = client.post(
        "/api/ai/respond",
        json={
            "session_id": session_id,
            "language": "en",
            "user_text": "I feel overwhelmed and nervous, please go gently and calmly with me.",
        },
    ).json()
    assert t2["disc_style"] == "S"

    scr = client.post(
        "/api/ai/screening/start",
        json={"session_id": session_id, "instrument": "phq9", "language": "en"},
    ).json()
    assert scr["screening"]["current_index"] == 0
    assert "non-diagnostic" in scr["reply_text"].lower()

    scr_a1 = client.post(
        "/api/ai/screening/answer",
        json={"session_id": session_id, "answer": "several days", "language": "en"},
    ).json()
    assert scr_a1["screening"]["current_index"] == 1
    assert scr_a1["risk_level"] == "low"

    # 3. Desktop Cognitive Offloading proposed in AI chat + verbal approval (no checkboxes).
    offload = client.post(
        "/api/ai/respond",
        json={
            "session_id": session_id,
            "user_text": "Please break my assignment into 15 minute chunks",
        },
    ).json()
    assert offload["desktop_task"]["state"] == "proposed"
    assert offload["desktop_task"]["actions"][0]["action_type"] == "cognitive_offload"

    # Before approval, zero files generated.
    approved = client.post(
        "/api/ai/respond",
        json={"session_id": session_id, "user_text": "Yes, please go ahead"},
    ).json()
    assert approved["desktop_task"]["state"] == "completed"
    # Original assignment remains untouched.
    assert assignment.read_text(encoding="utf-8") == original_assignment_text

    # 4. Hospital discovery + simulated NIMHANS appointment + SafeBridge plan via AI conversation.
    disc = client.post(
        "/api/ai/respond",
        json={"session_id": session_id, "user_text": "Can you find affordable hospital in Bengaluru?"},
    ).json()
    assert disc["intent"] == "hospital_discovery"
    provider_ids = [p["provider_id"] for p in disc["healthcare_data"]["providers"]]
    assert "prov_govt_nimhans" in provider_ids

    booked = client.post(
        "/api/ai/respond",
        json={"session_id": session_id, "user_text": "Please book appointment at NIMHANS"},
    ).json()
    assert booked["intent"] == "appointment_simulated"
    assert booked["healthcare_data"]["provider"]["provider_id"] == "prov_govt_nimhans"
    assert booked["healthcare_data"]["waiting_period_days"] == 10
    plan_id = booked["healthcare_data"]["safebridge_plan_id"]
    assert plan_id

    # Verify SafeBridge waiting-room mentoring pulls DB activity & supports conversational completion.
    wait_res = client.post(
        "/api/ai/mentoring/waiting",
        json={
            "session_id": session_id,
            "minutes_waiting": 12,
            "user_text": "I am worried people at work will judge me",
            "appointment_label": "NIMHANS OPD",
        },
    ).json()
    assert wait_res["safebridge"]["healthcare_module_available"] is True
    assert wait_res["healthcare_data"]["plan_id"] == plan_id
    assert "stigma_privacy" in wait_res["bace_barriers"]

    act_done = client.post(
        "/api/ai/respond",
        json={"session_id": session_id, "user_text": "I will complete activity now"},
    ).json()
    assert act_done["intent"] == "safebridge_activity_updated"
    assert act_done["healthcare_data"]["state"] == "completed"

    # 5. Session timer + break reminder after >30 min -> audible chime -> patient resume.
    clk.advance(36 * 60)
    break_prompt = client.post(
        "/api/ai/respond",
        json={"session_id": session_id, "user_text": "Still studying slowly."},
    ).json()
    assert break_prompt["session_timer"]["break_recommended"] is True

    br_start = client.post(
        "/api/ai/respond",
        json={"session_id": session_id, "user_text": "start a 5 minute break"},
    ).json()
    assert br_start["session_timer"]["state"] == "on_break"

    clk.advance(310)
    assert client.get("/api/desktop/session").json()["state"] == "awaiting_patient_response"
    assert len(chimes) == 1

    resumed = client.post(
        "/api/ai/respond",
        json={"session_id": session_id, "user_text": "I am back now"},
    ).json()
    assert resumed["session_timer"]["state"] == "active"

    # Queue a nonessential desktop proposal so we can verify healthcare escalation interrupts it.
    queued = client.post(
        "/api/ai/respond",
        json={"session_id": session_id, "user_text": "open calculator"},
    ).json()
    assert queued["desktop_task"]["state"] == "proposed"

    # 6. Stable daily check-in followed by worsening check-in -> triggers urgent healthcare + desktop interruption.
    chk_ok = client.post(
        "/api/ai/respond",
        json={
            "session_id": session_id,
            "user_text": "record check-in",
            "context": {
                "checkin": {
                    "mood_score": 6,
                    "sleep_hours": 6.5,
                    "sleep_quality": 3,
                    "functional_difficulty": 4,
                    "difficulty_trend": "stable",
                    "symptom_notes": "Tried 4-7-8 breathing before bed.",
                }
            },
        },
    ).json()
    assert chk_ok["risk_level"] == "low"
    assert chk_ok["healthcare_data"]["escalation_required"] is False

    chk_worsen = client.post(
        "/api/ai/respond",
        json={
            "session_id": session_id,
            "user_text": "daily check-in: feeling much worse and hopeless",
            "context": {
                "checkin": {
                    "mood_score": 2,
                    "sleep_hours": 2.5,
                    "sleep_quality": 1,
                    "functional_difficulty": 9,
                    "difficulty_trend": "worsening",
                    "symptom_notes": "Hard to cope today, barely slept.",
                }
            },
        },
    ).json()
    assert chk_worsen["risk_level"] == "urgent"
    assert chk_worsen["healthcare_data"]["escalation_required"] is True
    assert chk_worsen["safebridge"]["tele_manas_number"] == "14416"

    desk_status = client.get("/api/desktop/status").json()
    assert desk_status["escalation_active"] is True
    assert desk_status["pending_proposals_count"] == 0
    assert desk_status["session"]["state"] == "paused"

    # 7. Consent-gated Clinical Handoff PDF (unapproved rejected 403 CONSENT_REQUIRED, approved downloads 1-page PDF).
    unapproved = client.post(
        "/api/handoff",
        json={
            "session_id": session_id,
            "patient_id": session_id,
            "patient_alias": "Meera K.",
            "patient_approved": False,
        },
    )
    assert unapproved.status_code == 403
    assert unapproved.json()["error"]["code"] == "CONSENT_REQUIRED"

    preview = client.post(
        "/api/ai/respond",
        json={
            "session_id": session_id,
            "user_text": "prepare handoff preview",
            "context": {"patient_alias": "Meera K."},
        },
    ).json()
    assert preview["intent"] == "clinical_handoff_preview"
    assert preview["healthcare_data"]["patient_approved"] is False

    final_handoff = client.post(
        "/api/ai/respond",
        json={
            "session_id": session_id,
            "user_text": "approve handoff",
            "context": {"patient_alias": "Meera K."},
        },
    ).json()
    assert final_handoff["intent"] == "clinical_handoff_pdf"
    h_data = final_handoff["healthcare_data"]
    assert h_data["patient_approved"] is True
    assert h_data["page_count"] == 1

    pdf_resp = client.get(h_data["download_url"])
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert pdf_resp.content.startswith(b"%PDF")
    reader = PdfReader(io.BytesIO(pdf_resp.content))
    assert len(reader.pages) == 1
