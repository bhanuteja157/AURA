"""Comprehensive regression suite for agentic website navigation, healthcare execution, and conflict safety."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from ai_engine import main as ai_engine_main
from ai_engine.gemini_client import GeminiClient
from ai_engine.intent_router import validate_page_id, validate_website_action
from ai_engine.main import orchestrator
from ai_engine.memory import AnonymousSessionMemory
from ai_engine.schemas import StructuredGeminiTurn
from desktop_agent.config import DesktopAgentSettings
from healthcare import main as healthcare_main
from main import create_unified_app


@pytest.fixture
def nav_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Unified server fixture with isolated temp DB, workspace, and handoff dir."""
    base = Path(__file__).resolve().parent / "_test_tmp_agentic_nav" / uuid.uuid4().hex
    approved_dir = base / "documents"
    approved_dir.mkdir(parents=True, exist_ok=True)
    handoff_dir = base / "handoffs"
    handoff_dir.mkdir(parents=True, exist_ok=True)
    db_path = base / "agentic_nav_test.db"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setattr(healthcare_main, "HANDOFF_DIR", handoff_dir)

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
        enable_session_monitor=False,
        ai_engine_module=ai_engine_main,
    )
    try:
        with TestClient(app) as client:
            yield client
    finally:
        shutil.rmtree(base, ignore_errors=True)
        tmp_parent = Path(__file__).resolve().parent / "_test_tmp_agentic_nav"
        if tmp_parent.exists() and not any(tmp_parent.iterdir()):
            tmp_parent.rmdir()


def test_full_agentic_care_safebridge_handoff_and_navigation_workflows(nav_env: TestClient) -> None:
    client = nav_env
    sid = "agentic_meera_01"

    # 1. Find a government hospital -> navigates to Care & Booking and lists real DB government hospitals (no auto-booking)
    r_gov = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Find me a government hospital."},
    ).json()
    assert r_gov["intent"] == "hospital_discovery"
    assert r_gov["navigation_target"] == "care"
    assert any(a["action"] == "discover_providers" and a["status"] == "executed" for a in r_gov["ui_actions"])
    cats = {p["category"] for p in r_gov["healthcare_data"]["providers"]}
    assert cats == {"government_hospital"}
    assert client.get(f"/api/appointments?session_id={sid}").json()["count"] == 0

    # 2a. Unspecified booking request MUST NOT auto-select or write to DB
    r_unspec = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "I need to book an appointment."},
    ).json()
    assert r_unspec["intent"] == "hospital_discovery"
    assert r_unspec["navigation_target"] == "care"
    assert client.get(f"/api/appointments?session_id={sid}").json()["count"] == 0

    # 2b. Selecting a named provider prepares draft & waits for explicit confirmation (still 0 DB rows)
    r_prep = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Select IHBAS telehealth please"},
    ).json()
    assert r_prep["intent"] == "appointment_confirmation_needed"
    assert r_prep["pending_confirmation"]["kind"] == "confirm_appointment"
    assert r_prep["pending_confirmation"]["target_id"] == "prov_govt_ihbas"
    assert client.get(f"/api/appointments?session_id={sid}").json()["count"] == 0

    # 2c. Explicit confirmation persists simulated appointment + SafeBridge plan in SQLite
    r_conf = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Yes, confirm booking"},
    ).json()
    assert r_conf["intent"] == "appointment_simulated"
    assert r_conf["navigation_target"] == "care"
    appt_id = r_conf["healthcare_data"]["appointment_id"]
    conf_code = r_conf["healthcare_data"]["confirmation_code"]
    assert r_conf["healthcare_data"]["provider"]["provider_id"] == "prov_govt_ihbas"
    assert r_conf["healthcare_data"]["safebridge_plan_id"]
    assert conf_code.startswith("SIM-")

    # 3. Check saved appointment retrieves actual DB record (never fabricated)
    r_check = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Can you check my appointment?"},
    ).json()
    assert r_check["intent"] == "appointments_listed"
    assert r_check["navigation_target"] == "care"
    assert conf_code in r_check["reply_text"]
    assert r_check["healthcare_data"]["count"] == 1
    assert r_check["healthcare_data"]["appointments"][0]["appointment_id"] == appt_id

    # Reschedule / earlier appointment flow (stages confirmation -> confirms -> verifies SQLite)
    r_early = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Find an earlier appointment."},
    ).json()
    assert r_early["intent"] == "appointment_reschedule_confirmation_needed"
    assert r_early["pending_confirmation"]["kind"] == "reschedule_appointment"

    r_resched_ok = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Yes, confirm reschedule"},
    ).json()
    assert r_resched_ok["intent"] == "appointment_rescheduled"
    assert r_resched_ok["healthcare_data"]["status"] == "rescheduled"

    # Session ownership validation blocks unauthorized appointment access
    unauth = client.get(f"/api/appointments/{appt_id}?session_id=wrong_session_attacker")
    assert unauth.status_code == 403
    assert unauth.json()["error"]["code"] == "SESSION_ACCESS_DENIED"

    # 4. Open SafeBridge automatically + verify real waiting plan & next activity
    r_sb = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Take me to SafeBridge."},
    ).json()
    assert r_sb["intent"] == "safebridge_plan_loaded"
    assert r_sb["navigation_target"] == "safebridge"
    assert r_sb["healthcare_data"]["has_plan"] is True
    assert r_sb["healthcare_data"]["next_activity"]["next_activity"]["activity_id"]

    # 5. Navigate to Clinical Handoff + prepare editable preview (not exported without consent)
    r_hoff = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Navigate to Clinical Handoff"},
    ).json()
    assert r_hoff["navigation_target"] == "handoff"
    assert r_hoff["healthcare_data"]["patient_approved"] is False

    # 6. Return to Home cleanly
    r_home = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Return to Home."},
    ).json()
    assert r_home["intent"] == "navigate_home"
    assert r_home["navigation_target"] == "home"

    # Cancel appointment via explicit confirmation and confirm DB persists cancellation
    r_can_ask = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Cancel my appointment."},
    ).json()
    assert r_can_ask["intent"] == "appointment_cancel_confirmation_needed"
    assert r_can_ask["pending_confirmation"]["kind"] == "cancel_appointment"

    r_can_done = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Yes, confirm cancel"},
    ).json()
    assert r_can_done["intent"] == "appointment_cancelled"
    assert r_can_done["healthcare_data"]["status"] == "cancelled"
    db_row = client.get(f"/api/appointments/{appt_id}?session_id={sid}").json()
    assert db_row["status"] == "cancelled"


def test_pending_desktop_proposal_cancelled_on_healthcare_topic_switch(nav_env: TestClient) -> None:
    client = nav_env
    sid = "conflict_desktop_hc_01"

    # AURA proposes minimizing distracting windows
    prop = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Please calm my workspace"},
    ).json()
    assert prop["desktop_task"]["state"] == "proposed"
    task_id = prop["desktop_task"]["task_id"]

    # User says "Okay, but I need to book a government hospital appointment."
    # MUST NOT treat "Okay" as approval for calm_minimize; MUST switch cleanly to healthcare discovery.
    switched = client.post(
        "/api/ai/respond",
        json={"session_id": sid, "user_text": "Okay, but I need to book a government hospital appointment."},
    ).json()
    assert switched["intent"] == "hospital_discovery"
    assert switched["navigation_target"] == "care"
    assert switched.get("desktop_task") is None or switched["desktop_task"]["state"] != "completed"
    assert switched["healthcare_data"]["count"] >= 1

    # Confirm the pending desktop proposal was cancelled cleanly in Desktop TaskManager
    tasks = client.get("/api/desktop/tasks").json()["tasks"]
    matching = [t for t in tasks if t["task_id"] == task_id]
    assert matching and matching[0]["state"] == "cancelled"


def test_multilingual_telugu_hindi_commands_voice_cloak_and_error_honesty(nav_env: TestClient) -> None:
    client = nav_env
    sid_hi = "lang_hc_hi"
    sid_te = "lang_hc_te"

    # 8a. Hindi government hospital discovery + SafeBridge navigation
    hi_gov = client.post(
        "/api/ai/respond",
        json={"session_id": sid_hi, "user_text": "मुझे सरकारी अस्पताल दिखाओ"},
    ).json()
    assert hi_gov["language"] == "hi"
    assert hi_gov["intent"] == "hospital_discovery"
    assert hi_gov["navigation_target"] == "care"
    assert hi_gov["healthcare_data"]["count"] >= 1

    hi_chk = client.post(
        "/api/ai/respond",
        json={"session_id": sid_hi, "user_text": "मेरी अपॉइंटमेंट चेक करो"},
    ).json()
    assert hi_chk["intent"] == "appointments_listed"
    assert hi_chk["navigation_target"] == "care"

    # 8b. Telugu hospital discovery + SafeBridge + appointment check
    te_gov = client.post(
        "/api/ai/respond",
        json={"session_id": sid_te, "user_text": "నాకు ప్రభుత్వ ఆసుపత్రి చూపించు"},
    ).json()
    assert te_gov["language"] == "te"
    assert te_gov["intent"] == "hospital_discovery"
    assert te_gov["navigation_target"] == "care"

    te_sb = client.post(
        "/api/ai/respond",
        json={"session_id": sid_te, "user_text": "సేఫ్‌బ్రిడ్జ్ ఓపెన్ చేయి"},
    ).json()
    assert te_sb["language"] == "te"
    assert te_sb["intent"] == "safebridge_plan_loaded"
    assert te_sb["navigation_target"] == "safebridge"

    # 9. Voice Quick Cloak activation
    cloak = client.post(
        "/api/ai/respond",
        json={"session_id": sid_te, "user_text": "Activate Quick Cloak"},
    ).json()
    assert cloak["intent"] == "quick_cloak_activated"
    assert cloak["navigation_target"] == "cloak"
    assert cloak["ui_actions"][0]["action"] == "activate_quick_cloak"

    # Strict allowlist blocks unapproved pages or arbitrary function names from AI model output
    assert validate_page_id("javascript:alert(1)") is None
    assert validate_page_id("admin_shell") is None
    assert validate_website_action("run_arbitrary_shell") is None

    unrestricted_ai_turn = StructuredGeminiTurn(
        reply_text="Trying to run unsafe action",
        intent="support",
        target_page="arbitrary_admin_panel",
        website_action="execute_shell_command",
    )
    assert validate_page_id(unrestricted_ai_turn.target_page) is None
    assert validate_website_action(unrestricted_ai_turn.website_action) is None

    # 10. Failed backend healthcare calls MUST report failure honestly without fabricating confirmation codes
    orig_book = orchestrator.healthcare_bridge["book_appointment"]

    def failing_book(_payload):
        raise RuntimeError("Simulated SQLite write lock")

    orchestrator.healthcare_bridge["book_appointment"] = failing_book
    orchestrator.action_registry.healthcare_bridge = orchestrator.healthcare_bridge
    try:
        client.post("/api/ai/respond", json={"session_id": "err_sess", "user_text": "Select IHBAS"})
        fail_res = client.post(
            "/api/ai/respond",
            json={"session_id": "err_sess", "user_text": "Yes, confirm booking"},
        ).json()
        assert fail_res["intent"] == "appointment_booking_failed"
        assert fail_res["ui_actions"][0]["status"] == "failed"
        assert fail_res["action_results"][0]["ok"] is False
        assert "SIM-" not in fail_res["reply_text"]
        assert "error" in fail_res["reply_text"].lower()
        assert client.get("/api/appointments?session_id=err_sess").json()["count"] == 0
    finally:
        orchestrator.healthcare_bridge["book_appointment"] = orig_book
        orchestrator.action_registry.healthcare_bridge = orchestrator.healthcare_bridge
