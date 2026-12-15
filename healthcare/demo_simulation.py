"""Fast 10-day SafeBridge waiting-period demo simulation using fictional patient data.

Run standalone (isolated temp DB, finishes in ~1-2 seconds):
    .\\healthcare\\.venv\\Scripts\\python.exe -m healthcare.demo_simulation

Run against a live server on http://127.0.0.1:8003:
    .\\healthcare\\.venv\\Scripts\\python.exe -m healthcare.demo_simulation --live
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
from typing import Any

import httpx
from fastapi.testclient import TestClient

from healthcare.main import app


def run_ten_day_simulation(base_url: str | None = None) -> dict[str, Any]:
    """Simulate a complete 10-day SafeBridge waiting period with fictional patient data."""
    if base_url:
        client: Any = httpx.Client(base_url=base_url, timeout=10.0)
        return _execute_flow(client)

    with tempfile.TemporaryDirectory(prefix="aura_sim_") as tmp:
        import os
        import healthcare.main as main_mod

        tmp_path = Path(tmp)
        old_db = os.environ.get("DATABASE_URL")
        old_handoff_dir = main_mod.HANDOFF_DIR
        os.environ["DATABASE_URL"] = f"sqlite:///{(tmp_path / 'sim.db').as_posix()}"
        main_mod.HANDOFF_DIR = tmp_path / "handoffs"
        try:
            with TestClient(app) as tc:
                return _execute_flow(tc)
        finally:
            main_mod.HANDOFF_DIR = old_handoff_dir
            if old_db is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = old_db


def _execute_flow(client: Any) -> dict[str, Any]:
    session_id = "sess_demo_10day"
    patient_id = "fictional_rohan_01"
    patient_alias = "Rohan Verma (Fictional Demo)"
    timeline: list[dict[str, Any]] = []

    # 1. Discover affordable care & book a simulated 10-day appointment
    prov_resp = client.get("/api/providers", params={"max_fee": 100})
    assert prov_resp.status_code == 200
    appt_resp = client.post(
        "/api/appointments",
        json={
            "session_id": session_id,
            "patient_id": patient_id,
            "provider_id": "prov_govt_nimhans",
            "consultation_mode": "telehealth",
            "budget_max_inr": 100,
            "symptoms_summary": "Waking at 3 AM, rising overwhelm before exams",
            "difficulty_trend": "stable",
        },
    )
    assert appt_resp.status_code == 201
    appt = appt_resp.json()
    plan_id = appt["safebridge_plan_id"]
    timeline.append(
        {
            "day": 1,
            "event": "Simulated appointment booked + 10-day SafeBridge plan created",
            "confirmation_code": appt["confirmation_code"],
            "waiting_days": appt["waiting_period_days"],
            "plan_id": plan_id,
        }
    )

    plan_resp = client.get(f"/api/safebridge/plan/{plan_id}")
    assert plan_resp.status_code == 200
    activities = {a["day_index"]: a for a in plan_resp.json()["internal_ai_schedule"]}

    # Day 1: Daily check-in + accept & complete Day 1 activity
    c1 = client.post(
        "/healthcare/checkin",
        json={
            "session_id": session_id,
            "patient_id": patient_id,
            "mood_score": 6,
            "sleep_hours": 6.5,
            "sleep_quality": 3,
            "functional_difficulty": 5,
            "difficulty_trend": "stable",
            "symptom_notes": "Mild morning tension, manageable",
        },
    ).json()
    next1 = client.get(
        "/api/safebridge/next", params={"session_id": session_id, "current_day": 1}
    ).json()
    act1 = next1["next_activity"]["activity_id"]
    client.patch(f"/api/safebridge/activities/{act1}/state", json={"state": "accepted"})
    client.patch(f"/api/safebridge/activities/{act1}/state", json={"state": "completed"})
    timeline.append({"day": 1, "event": "Check-in + activity completed", "avg_sleep": c1["progress_tracking"]["average_sleep_hours"]})

    # Day 3: Session break + patient declines Day 3 grounding and reschedules Day 2 bedtime
    act2 = activities[2]["activity_id"]
    act3 = activities[3]["activity_id"]
    client.patch(
        f"/api/safebridge/activities/{act2}/state",
        json={"state": "rescheduled", "rescheduled_to": "22:00"},
    )
    client.patch(
        f"/api/safebridge/activities/{act3}/state",
        json={"state": "declined", "patient_feedback": "Too tired today", "session_break": True},
    )
    next3_resume = client.get(
        "/api/safebridge/next",
        params={"session_id": session_id, "current_day": 3, "local_time": "21:30", "is_session_resume": True},
    ).json()
    timeline.append(
        {
            "day": 3,
            "event": "Session break handled + declined/rescheduled without checkboxes",
            "resuming": next3_resume["session_break_context"]["resuming_after_break"],
            "next_type": next3_resume["next_activity"]["activity_type"],
            "reminder_time": next3_resume["reminder_time"],
        }
    )

    # Day 5: Patient skips Day 5, then reports WORSENING difficulties -> plan adapts + care reassessed
    act5 = activities[5]["activity_id"]
    client.patch(f"/api/safebridge/activities/{act5}/state", json={"state": "skipped"})
    c5 = client.post(
        "/healthcare/checkin",
        json={
            "session_id": session_id,
            "patient_id": patient_id,
            "mood_score": 3,
            "sleep_hours": 3.5,
            "sleep_quality": 1,
            "functional_difficulty": 8,
            "difficulty_trend": "worsening",
            "symptom_notes": "Panic spikes at night, struggling with daily classes",
        },
    ).json()
    next5 = client.get(
        "/api/safebridge/next", params={"session_id": session_id, "current_day": 5}
    ).json()
    timeline.append(
        {
            "day": 5,
            "event": "Worsening difficulties -> plan adapted to gentle + affordable care reassessed",
            "plan_adapted": c5["plan_adapted"],
            "escalation_required": c5["escalation_required"],
            "reassessed_options": [p["name"] for p in next5["reassessed_care_options"]],
            "helpline": next5["helpline_resources"][0]["phone"],
        }
    )

    # Day 8: Patient stabilizes after Tele-MANAS / lighter routine
    c8 = client.post(
        "/healthcare/checkin",
        json={
            "session_id": session_id,
            "patient_id": patient_id,
            "mood_score": 6,
            "sleep_hours": 6.0,
            "sleep_quality": 3,
            "functional_difficulty": 5,
            "difficulty_trend": "improving",
            "symptom_notes": "Called Tele-MANAS, feeling steadier and sleeping longer",
        },
    ).json()
    timeline.append({"day": 8, "event": "Wellbeing stabilized", "avg_mood": c8["progress_tracking"]["average_mood_score"]})

    # Day 10: Appointment reminder + patient previews, edits, approves, and exports 1-page PDF
    next10 = client.get(
        "/api/safebridge/next", params={"session_id": session_id, "current_day": 10}
    ).json()
    preview = client.post(
        "/api/handoff/preview",
        json={"session_id": session_id, "patient_id": patient_id, "patient_alias": patient_alias},
    ).json()
    edited = client.patch(
        f"/api/handoff/preview/{preview['draft_id']}",
        json={
            "session_id": session_id,
            "notes": "Patient corrected note: prefers evening telehealth slots after 5 PM.",
            "screening_results": {"PHQ-9_baseline": "13 (Moderate, advisory)", "SafeBridge": "Reassessed Day 5"},
            "patient_approved": True,
        },
    ).json()
    handoff = client.post(
        "/api/handoff",
        json={"session_id": session_id, "patient_id": patient_id, "draft_id": edited["draft_id"]},
    ).json()
    pdf_resp = client.get(handoff["download_url"])
    assert pdf_resp.status_code == 200
    timeline.append(
        {
            "day": 10,
            "event": "Appointment reminder + preview/correct/approve + 1-page PDF generated",
            "next_type": next10["next_activity"]["activity_type"],
            "handoff_id": handoff["handoff_id"],
            "page_count": handoff["page_count"],
            "pdf_bytes": len(pdf_resp.content),
        }
    )

    return {"status": "completed", "session_id": session_id, "timeline": timeline}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run AURA 10-day SafeBridge demo simulation")
    parser.add_argument("--live", action="store_true", help="Run against http://127.0.0.1:8003")
    args = parser.parse_args()
    summary = run_ten_day_simulation("http://127.0.0.1:8003" if args.live else None)
    print(json.dumps(summary, indent=2))
