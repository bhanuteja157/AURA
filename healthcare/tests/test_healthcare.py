"""Comprehensive pytest suite for AURA Healthcare Backend, SafeBridge, and Clinical Handoff."""

from __future__ import annotations

import os
from pathlib import Path
import re

import pytest
from fastapi.testclient import TestClient

from healthcare.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Create an isolated SQLite DB and handoff output dir per test."""
    db_file = tmp_path / "test_aura.db"
    handoff_dir = tmp_path / "handoffs"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setattr("healthcare.main.HANDOFF_DIR", handoff_dir)
    with TestClient(app) as test_client:
        yield test_client


def test_health_matches_shared_contract(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "healthcare"
    assert data["version"] == "0.1.0"
    assert data["host"] == "127.0.0.1"
    assert data["port"] == 8003
    assert data["timestamp"].endswith("Z")


def test_cors_allows_local_frontend_only(client: TestClient) -> None:
    allowed = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = client.options(
        "/health",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in blocked.headers


def test_providers_directory_categories_and_filters(client: TestClient) -> None:
    resp = client.get("/api/providers")
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_simulated"] is True
    categories = {p["category"] for p in body["providers"]}
    assert categories == {
        "government_hospital",
        "private_hospital",
        "medical_college",
        "ngo",
    }

    budget = client.get("/api/providers", params={"max_fee": 100})
    assert budget.status_code == 200
    assert all(p["fee_inr"] <= 100 for p in budget.json()["providers"])
    assert len(budget.json()["providers"]) >= 4

    fast = client.get("/api/providers", params={"max_wait_days": 3})
    assert fast.status_code == 200
    assert all(p["next_available_days"] <= 3 for p in fast.json()["providers"])


def test_simulated_appointment_and_worsening_alternatives(client: TestClient) -> None:
    resp = client.post(
        "/api/appointments",
        json={
            "session_id": "sess_t1",
            "patient_id": "pat_01",
            "provider_id": "prov_priv_manipal",
            "consultation_mode": "in_person",
            "budget_max_inr": 250,
            "symptoms_summary": "Persistent insomnia and anxiety",
            "difficulty_trend": "stable",
        },
    )
    assert resp.status_code == 201
    appt = resp.json()
    assert appt["is_simulated"] is True
    assert appt["confirmation_code"].startswith("SIM-")
    assert appt["waiting_period_days"] == 20
    assert appt["safebridge_plan_id"].startswith("sb_")
    assert appt["escalation_required"] is False

    # Patient reports worsening difficulties -> alternative affordable care + Tele-MANAS
    patch_resp = client.patch(
        f"/api/appointments/{appt['appointment_id']}",
        json={"difficulty_trend": "worsening"},
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["escalation_required"] is True
    assert len(updated["alternative_affordable_care"]) >= 1
    assert all(
        alt["fee_inr"] <= 250 and alt["next_available_days"] <= 20
        for alt in updated["alternative_affordable_care"]
    )
    phones = {r["phone"] for r in updated["helpline_resources"]}
    assert "14416" in phones
    assert "112" in phones


def test_unknown_provider_returns_shared_error_envelope(client: TestClient) -> None:
    resp = client.post(
        "/api/appointments",
        json={
            "session_id": "sess_err",
            "provider_id": "prov_does_not_exist",
        },
    )
    assert resp.status_code == 404
    err = resp.json()
    assert err["error"]["code"] == "PROVIDER_NOT_FOUND"
    assert err["request_id"].startswith("req_")
    assert err["timestamp"].endswith("Z")


@pytest.mark.parametrize(
    ("days", "expected_cadence"),
    [
        (3, "short_bridge_rapid_stabilization"),
        (10, "medium_bridge_structured_pacing"),
        (20, "extended_bridge_resilience_checkpoints"),
    ],
)
def test_safebridge_adaptive_plans_without_patient_checkboxes(
    client: TestClient, days: int, expected_cadence: str
) -> None:
    resp = client.post(
        "/api/safebridge/plan",
        json={
            "session_id": f"sess_sb_{days}",
            "waiting_days": days,
            "difficulty_trend": "stable",
            "primary_concerns": ["sleep disruption"],
        },
    )
    assert resp.status_code == 201
    plan = resp.json()
    assert plan["waiting_days"] == days
    assert plan["cadence_label"] == expected_cadence
    assert plan["patient_facing_checkboxes"] is False
    assert plan["presentation_mode"] == "conversational_weave"
    assert len(plan["internal_ai_schedule"]) == days
    assert any(r["phone"] == "14416" for r in plan["escalation_pathways"])

    fetch = client.get(f"/api/safebridge/plan/{plan['plan_id']}")
    assert fetch.status_code == 200
    assert fetch.json()["plan_id"] == plan["plan_id"]


def test_safebridge_assess_never_uses_ai_score_alone(client: TestClient) -> None:
    # High AI risk_score alone with calm neutral text must NOT trigger emergency escalation
    ai_only = client.post(
        "/safebridge/assess",
        json={
            "session_id": "sess_assess_1",
            "text": "Had a quiet routine day reading and drinking tea.",
            "risk_score": 0.95,
            "language": "en",
        },
    )
    assert ai_only.status_code == 200
    body = ai_only.json()
    assert body["escalate"] is False
    assert body["severity"] == "moderate"
    assert "ai_score_alone_insufficient_for_critical_escalation" in body["urgency_basis"]

    # Explicit crisis cues MUST escalate even when AI risk_score is 0.0
    crisis = client.post(
        "/api/safebridge/assess",
        json={
            "session_id": "sess_assess_2",
            "text": "I feel I want to kill myself tonight.",
            "risk_score": 0.0,
            "language": "en",
        },
    )
    assert crisis.status_code == 200
    c_body = crisis.json()
    assert c_body["escalate"] is True
    assert c_body["severity"] == "critical"
    phones = {r["phone"] for r in c_body["helpline_resources"]}
    assert "14416" in phones
    assert "112" in phones


def test_daily_checkin_progress_and_escalation(client: TestClient) -> None:
    r1 = client.post(
        "/healthcare/checkin",
        json={
            "session_id": "sess_chk",
            "mood_score": 6,
            "sleep_hours": 6.5,
            "sleep_quality": 3,
            "functional_difficulty": 4,
            "difficulty_trend": "stable",
            "symptom_notes": "Mild morning fatigue",
            "language": "en",
        },
    )
    assert r1.status_code == 201
    assert r1.json()["escalation_required"] is False

    r2 = client.post(
        "/healthcare/checkin",
        json={
            "session_id": "sess_chk",
            "mood_score": 3,
            "sleep_hours": 3.5,
            "sleep_quality": 1,
            "functional_difficulty": 8,
            "difficulty_trend": "worsening",
            "symptom_notes": "Unable to focus at work, panic attack last night",
            "language": "en",
        },
    )
    assert r2.status_code == 201
    d2 = r2.json()
    assert d2["progress_tracking"]["total_checkins"] == 2
    assert d2["progress_tracking"]["average_sleep_hours"] == 5.0
    assert d2["escalation_required"] is True
    assert len(d2["alternative_affordable_care"]) >= 1

    listing = client.get("/healthcare/checkins", params={"session_id": "sess_chk"})
    assert listing.status_code == 200
    assert listing.json()["count"] == 2


def test_handoff_requires_patient_approval_and_creates_single_page_pdf(
    client: TestClient,
) -> None:
    denied = client.post(
        "/api/handoff",
        json={
            "session_id": "sess_h1",
            "patient_approved": False,
        },
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "CONSENT_REQUIRED"

    # Seed a check-in and appointment so handoff aggregates rich history
    client.post(
        "/healthcare/checkin",
        json={
            "session_id": "sess_h1",
            "mood_score": 4,
            "sleep_hours": 4.5,
            "sleep_quality": 2,
            "functional_difficulty": 7,
            "difficulty_trend": "worsening",
            "symptom_notes": "Waking at 3 AM with racing thoughts",
        },
    )
    client.post(
        "/api/appointments",
        json={
            "session_id": "sess_h1",
            "provider_id": "prov_govt_nimhans",
            "difficulty_trend": "worsening",
        },
    )

    approved = client.post(
        "/api/handoff",
        json={
            "session_id": "sess_h1",
            "patient_alias": "Aarav (Demo)",
            "patient_approved": True,
            "screening_results": {"PHQ-9": "14 (Moderate)", "GAD-7": "12 (Moderate)"},
            "notes": "Prefers afternoon telehealth follow-up.",
        },
    )
    assert approved.status_code == 201
    body = approved.json()
    assert body["patient_approved"] is True
    assert body["page_count"] == 1

    pdf_resp = client.get(body["download_url"])
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    pdf_bytes = pdf_resp.content
    assert pdf_bytes.startswith(b"%PDF-1.")
    # Verify exactly 1 PDF page object (/Type /Page, excluding /Type /Pages)
    page_markers = re.findall(rb"/Type\s*/Page(?!s)\b", pdf_bytes)
    assert len(page_markers) == 1


def test_conversational_task_states_next_activity_and_adaptation(client: TestClient) -> None:
    plan_resp = client.post(
        "/api/safebridge/plan",
        json={
            "session_id": "sess_conv",
            "waiting_days": 10,
            "difficulty_trend": "stable",
            "primary_concerns": ["evening restlessness"],
        },
    )
    assert plan_resp.status_code == 201
    plan = plan_resp.json()
    activities = plan["internal_ai_schedule"]
    assert all(a["state"] == "proposed" for a in activities)

    # Exercise all 6 conversational task states without patient-facing checkboxes
    a1, a2, a3, a4 = activities[0], activities[1], activities[2], activities[3]
    for target_state, extra in [
        ("accepted", {}),
        ("completed", {}),
    ]:
        r = client.patch(
            f"/api/safebridge/activities/{a1['activity_id']}/state",
            json={"state": target_state, **extra},
        )
        assert r.status_code == 200
        assert r.json()["patient_facing_checkboxes"] is False

    r_dec = client.patch(
        f"/api/safebridge/activities/{a2['activity_id']}/state",
        json={"state": "declined", "session_break": True},
    )
    assert r_dec.status_code == 200
    assert r_dec.json()["session_break_recorded"] is True

    r_skip = client.patch(
        f"/api/safebridge/activities/{a3['activity_id']}/state",
        json={"state": "skipped"},
    )
    assert r_skip.status_code == 200

    r_res = client.patch(
        f"/api/safebridge/activities/{a4['activity_id']}/state",
        json={"state": "rescheduled", "rescheduled_to": "22:15"},
    )
    assert r_res.status_code == 200
    assert r_res.json()["rescheduled_to"] == "22:15"

    # Next activity for AI Engine skips completed/declined/skipped & honors session break + bedtime
    nxt = client.get(
        "/api/safebridge/next",
        params={"session_id": "sess_conv", "current_day": 4, "local_time": "21:30", "is_session_resume": True},
    )
    assert nxt.status_code == 200
    ndata = nxt.json()
    assert ndata["patient_facing_checkboxes"] is False
    assert ndata["next_activity"]["activity_id"] == a4["activity_id"]
    assert ndata["reminder_time"] == "22:15"
    assert ndata["session_break_context"]["resuming_after_break"] is True

    # Adapt plan dynamically on worsening wellbeing -> reassesses affordable care
    adapt = client.post(
        f"/api/safebridge/plan/{plan['plan_id']}/adapt",
        json={
            "mood_score": 3,
            "sleep_hours": 3.5,
            "functional_difficulty": 8,
            "difficulty_trend": "worsening",
        },
    )
    assert adapt.status_code == 200
    adapted = adapt.json()
    assert adapted["preferred_pace"] == "gentle"
    assert len(adapted["affordable_care_alternatives"]) >= 1


def test_handoff_preview_edit_approve_and_verified_helplines(client: TestClient) -> None:
    res = client.get("/api/escalation/resources")
    assert res.status_code == 200
    resources = res.json()["resources"]
    assert all(r.get("verified") is True for r in resources)
    assert {r["phone"] for r in resources} == {"14416", "112"}

    client.post(
        "/healthcare/checkin",
        json={
            "session_id": "sess_prev",
            "mood_score": 5,
            "sleep_hours": 5.0,
            "sleep_quality": 2,
            "functional_difficulty": 6,
            "difficulty_trend": "stable",
            "symptom_notes": "Initial draft symptom note",
        },
    )

    prev = client.post(
        "/api/handoff/preview",
        json={"session_id": "sess_prev", "patient_alias": "Fictional Preview Patient"},
    )
    assert prev.status_code == 201
    draft = prev.json()
    assert draft["patient_approved"] is False

    # Unapproved draft cannot export PDF
    blocked = client.post(
        "/api/handoff",
        json={"session_id": "sess_prev", "draft_id": draft["draft_id"]},
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "CONSENT_REQUIRED"

    # Unauthorized session cannot edit or export another session's draft
    unauth_patch = client.patch(
        f"/api/handoff/preview/{draft['draft_id']}",
        json={"session_id": "sess_attacker", "patient_approved": True},
    )
    assert unauth_patch.status_code == 403
    assert unauth_patch.json()["error"]["code"] == "SESSION_ACCESS_DENIED"

    # Patient corrects notes and approves draft with matching session_id
    patched = client.patch(
        f"/api/handoff/preview/{draft['draft_id']}",
        json={
            "session_id": "sess_prev",
            "symptom_history": ["Corrected symptom summary by patient"],
            "notes": "Approved after correction",
            "patient_approved": True,
        },
    )
    assert patched.status_code == 200
    assert patched.json()["patient_approved"] is True

    # Unauthorized session cannot export even an approved draft
    unauth_export = client.post(
        "/api/handoff",
        json={"session_id": "sess_attacker", "draft_id": draft["draft_id"]},
    )
    assert unauth_export.status_code == 403
    assert unauth_export.json()["error"]["code"] == "SESSION_ACCESS_DENIED"

    exported = client.post(
        "/api/handoff",
        json={"session_id": "sess_prev", "draft_id": draft["draft_id"]},
    )
    assert exported.status_code == 201
    exp_body = exported.json()
    assert exp_body["page_count"] == 1
    assert exp_body["summary"]["symptom_history"] == ["Corrected symptom summary by patient"]

    # Unauthorized or missing session cannot download the clinical handoff PDF
    no_sess_pdf = client.get(f"/api/handoff/{exp_body['handoff_id']}/pdf")
    assert no_sess_pdf.status_code == 403
    assert no_sess_pdf.json()["error"]["code"] == "SESSION_ACCESS_DENIED"

    wrong_sess_pdf = client.get(
        f"/api/handoff/{exp_body['handoff_id']}/pdf",
        params={"session_id": "sess_attacker"},
    )
    assert wrong_sess_pdf.status_code == 403
    assert wrong_sess_pdf.json()["error"]["code"] == "SESSION_ACCESS_DENIED"

    # Authorized session downloads the PDF cleanly
    ok_pdf = client.get(exp_body["download_url"])
    assert ok_pdf.status_code == 200
    assert ok_pdf.headers["content-type"] == "application/pdf"


def test_ten_day_demo_simulation_completes_cleanly() -> None:
    from healthcare.demo_simulation import run_ten_day_simulation

    result = run_ten_day_simulation()
    assert result["status"] == "completed"
    assert len(result["timeline"]) == 6
    assert len(result["timeline"][3]["reassessed_options"]) >= 1
    assert result["timeline"][-1]["page_count"] == 1
