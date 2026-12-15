"""Automated tests for Digital De-Escalation and Conversational Task Execution."""

from __future__ import annotations

import shutil
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Iterator
from unittest.mock import patch

import pytest
from docx import Document
from fastapi.testclient import TestClient

from desktop_agent.config import DesktopAgentSettings
from desktop_agent.main import create_app


class FakeClock:
    def __init__(self, initial: float = 5000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeBrightnessBackend:
    def __init__(self, *, supported: bool = True, initial: int = 80) -> None:
        self.supported = supported
        self.level = initial
        self.history: list[int] = []

    def get_brightness(self) -> tuple[bool, int | None, str | None]:
        if not self.supported:
            return False, None, "External monitor does not support DDC/CI."
        return True, self.level, None

    def set_brightness(self, level: int) -> tuple[bool, str | None]:
        if not self.supported:
            return False, "Unsupported display."
        self.level = level
        self.history.append(level)
        return True, None


@pytest.fixture
def test_root() -> Iterator[Path]:
    base = Path(__file__).resolve().parent / "_test_tmp" / uuid.uuid4().hex
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _build_env(
    root: Path,
    *,
    brightness_supported: bool = True,
    initial_brightness: int = 80,
    local_hour: int = 22,
):
    approved_dir = root / "approved_docs"
    approved_dir.mkdir(parents=True, exist_ok=True)
    workspace_dir = root / "workspace"
    screenshots_dir = root / "screenshots"
    clock = FakeClock()
    brightness = FakeBrightnessBackend(
        supported=brightness_supported,
        initial=initial_brightness,
    )
    sound_calls: list[float] = []

    def fake_sound() -> None:
        sound_calls.append(clock.now)

    fake_now = datetime(2026, 12, 15, local_hour, 30, 0).astimezone()

    settings = DesktopAgentSettings(
        host="127.0.0.1",
        port=8001,
        allowed_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        token_ttl_seconds=120,
        approved_dirs=[approved_dir],
        workspace_dir=workspace_dir,
        screenshots_dir=screenshots_dir,
    )
    app = create_app(
        settings=settings,
        clock=clock,
        brightness_backend=brightness,
        local_now_fn=lambda: fake_now,
        sound_player=fake_sound,
        enable_session_monitor=False,
    )
    return TestClient(app), clock, brightness, sound_calls, approved_dir, workspace_dir


def test_calm_workspace_identifies_minimizes_and_restores_without_closing(test_root: Path) -> None:
    client, _, _, _, _, _ = _build_env(test_root)

    sample_windows = [
        {
            "hwnd": 1001,
            "title": "Discord - #general",
            "pid": 2001,
            "process_name": "Discord.exe",
            "is_active": False,
            "is_minimized": False,
            "bounds": {"left": 0, "top": 0, "right": 800, "bottom": 600},
        },
        {
            "hwnd": 1002,
            "title": "YouTube - Lo-fi Mix - Google Chrome",
            "pid": 2002,
            "process_name": "chrome.exe",
            "is_active": False,
            "is_minimized": False,
            "bounds": {"left": 0, "top": 0, "right": 800, "bottom": 600},
        },
        {
            "hwnd": 1003,
            "title": "AURA - Visual Studio Code",
            "pid": 2003,
            "process_name": "Code.exe",
            "is_active": True,
            "is_minimized": False,
            "bounds": {"left": 0, "top": 0, "right": 1200, "bottom": 800},
        },
    ]

    with (
        patch("desktop_agent.calm_workspace.enumerate_visible_windows", return_value=sample_windows),
        patch("desktop_agent.calm_workspace.win32gui") as mock_win32,
    ):
        mock_win32.IsWindow.return_value = True
        mock_win32.IsIconic.return_value = False

        analyze = client.get("/api/desktop/calm/analyze")
        assert analyze.status_code == 200
        a_body = analyze.json()
        assert a_body["distracting_count"] == 2
        assert a_body["unsaved_work_preserved"] is True
        titles = {w["title"] for w in a_body["distracting_windows"]}
        assert "AURA - Visual Studio Code" not in titles
        assert "Discord - #general" in titles

        # Propose + approve Calm Workspace minimize.
        prop = client.post(
            "/api/desktop/propose",
            json={"action_type": "calm_minimize", "params": {"hwnds": [1001, 1002]}},
        ).json()
        conf = client.post(
            "/api/desktop/confirm",
            json={"approval_token": prop["approval_token"], "approved": True},
        ).json()
        assert conf["status"] == "completed"
        data = conf["results"][0]["data"]
        assert data["minimized_count"] == 2
        assert data["unsaved_work_preserved"] is True

        # Restore previously minimized windows.
        prop_r = client.post(
            "/api/desktop/propose",
            json={"action_type": "calm_restore"},
        ).json()
        conf_r = client.post(
            "/api/desktop/confirm",
            json={"approval_token": prop_r["approval_token"], "approved": True},
        ).json()
        assert conf_r["status"] == "completed"
        assert conf_r["results"][0]["data"]["restored_count"] == 2


def test_cognitive_offloading_breaks_into_15_min_chunks_without_modifying_originals(test_root: Path) -> None:
    client, _, _, _, approved_dir, _ = _build_env(test_root)

    hw_txt = approved_dir / "algorithms_hw.txt"
    original_text = (
        "CS202 Homework 3\n"
        "Due Date: 2026-12-22\n"
        "- [ ] Implement merge sort and benchmark runtime across 3 input sizes\n"
        "- [ ] Write short reflection comparing divide-and-conquer space overhead\n"
        "- [x] Submit team registration form\n"
        "TODO: Prepare clean test cases and edge-case inputs for grading\n"
    )
    hw_txt.write_text(original_text, encoding="utf-8")

    docx_path = approved_dir / "ethics_brief.docx"
    doc = Document()
    doc.add_paragraph("Deadline: December 24")
    doc.add_paragraph("1. Summarize informed consent principles for mental health AI tools")
    doc.save(str(docx_path))

    txt_mtime_before = hw_txt.stat().st_mtime_ns
    docx_bytes_before = docx_path.read_bytes()

    # Unauthorized sensitive path must still be blocked.
    (approved_dir / ".env").write_text("SECRET=1", encoding="utf-8")
    blocked = client.post(
        "/api/desktop/propose",
        json={"action_type": "cognitive_offload", "target": str(approved_dir / ".env")},
    )
    assert blocked.status_code == 403

    # Propose cognitive offload for the approved assignment folder.
    prop = client.post(
        "/api/desktop/propose",
        json={
            "session_id": "sess_cog",
            "action_type": "cognitive_offload",
            "target": str(approved_dir),
            "params": {"course": "CS202"},
        },
    )
    assert prop.status_code == 200
    assert prop.json()["risk_level"] == "high"

    res = client.post(
        "/api/desktop/confirm",
        json={"approval_token": prop.json()["approval_token"], "approved": True},
    ).json()
    assert res["status"] == "completed"
    payload = res["results"][0]["data"]

    assert payload["source_files_untouched"] is True
    assert payload["activity_duration_minutes"] == 15
    assert all(act["duration_minutes"] == 15 for act in payload["activities"])
    assert any("2026-12-22" in d for d in payload["deadlines"])
    assert any("Implement merge sort" in p for p in payload["pending_work"])
    assert not any("Submit team registration form" in p for p in payload["pending_work"])

    # Verify generated artifacts exist and originals are completely untouched.
    artifacts = payload["generated_artifacts"]
    assert Path(artifacts["assignment_plan"]).exists()
    assert Path(artifacts["study_schedule"]).exists()
    assert Path(artifacts["summary_note"]).exists()
    assert hw_txt.read_text(encoding="utf-8") == original_text
    assert hw_txt.stat().st_mtime_ns == txt_mtime_before
    assert docx_path.read_bytes() == docx_bytes_before


def test_intelligent_session_break_recommendation_timers_and_single_audible_reminder(test_root: Path) -> None:
    client, clock, _, sound_calls, _, _ = _build_env(test_root)

    # Start session with 35-minute break recommendation (within 30-45 min window).
    s1 = client.post(
        "/api/desktop/session/start",
        json={"session_id": "sess_timer", "recommend_break_after_minutes": 35, "break_duration_minutes": 5},
    ).json()
    assert s1["state"] == "active"
    assert s1["break_recommended"] is False

    # Advance 36 minutes -> break recommended!
    clock.advance(36 * 60)
    s2 = client.get("/api/desktop/session").json()
    assert s2["break_recommended"] is True
    assert s2["active_elapsed_minutes"] >= 36.0

    # Start 5-minute break, pause after 60s, advance clock while paused (must stay frozen at 240s), then resume.
    b_start = client.post("/api/desktop/session/timer", json={"action": "start_break"}).json()
    assert b_start["state"] == "on_break"
    assert b_start["break_remaining_seconds"] == 300.0

    clock.advance(60)
    b_pause = client.post("/api/desktop/session/timer", json={"action": "pause"}).json()
    assert b_pause["state"] == "break_paused"
    assert b_pause["break_remaining_seconds"] == 240.0

    clock.advance(120)
    b_still_paused = client.get("/api/desktop/session").json()
    assert b_still_paused["break_remaining_seconds"] == 240.0

    b_resume = client.post("/api/desktop/session/timer", json={"action": "resume"}).json()
    assert b_resume["state"] == "on_break"

    # Advance past remaining 240s -> break ends, single audible reminder plays, conversation stays paused.
    clock.advance(245)
    b_ended = client.get("/api/desktop/session").json()
    assert b_ended["state"] == "awaiting_patient_response"
    assert b_ended["conversation_paused"] is True
    assert b_ended["awaiting_patient_response"] is True
    assert b_ended["audible_reminder_played"] is True
    assert b_ended["reminder_count"] == 1
    assert len(sound_calls) == 1

    # Poll again without responding -> NO repeated audible reminders!
    clock.advance(180)
    b_no_spam = client.get("/api/desktop/session").json()
    assert b_no_spam["state"] == "awaiting_patient_response"
    assert b_no_spam["reminder_count"] == 1
    assert b_no_spam["reminder_suppressed_no_response"] is True
    assert len(sound_calls) == 1

    # Trying to resume timer before patient explicitly responds fails cleanly.
    blocked_resume = client.post("/api/desktop/session/timer", json={"action": "resume"})
    assert blocked_resume.status_code == 409

    # Patient responds -> conversation resumes!
    resumed = client.post(
        "/api/desktop/session/respond",
        json={"action": "resume_conversation", "response_text": "I'm ready to continue"},
    ).json()
    assert resumed["state"] == "active"
    assert resumed["conversation_paused"] is False
    assert resumed["awaiting_patient_response"] is False

    # Cancel timer works cleanly.
    cancelled = client.post("/api/desktop/session/timer", json={"action": "cancel"}).json()
    assert cancelled["state"] == "idle"


def test_night_winddown_supported_and_unsupported_brightness_reversible(test_root: Path) -> None:
    # 1. Supported brightness + distracting window minimization & full revert.
    client, _, brightness, _, _, _ = _build_env(
        test_root / "supported", brightness_supported=True, initial_brightness=85, local_hour=22
    )
    sample_windows = [
        {
            "hwnd": 3001,
            "title": "Spotify",
            "pid": 4001,
            "process_name": "Spotify.exe",
            "is_active": False,
            "is_minimized": False,
            "bounds": {"left": 0, "top": 0, "right": 800, "bottom": 600},
        }
    ]
    with (
        patch("desktop_agent.calm_workspace.enumerate_visible_windows", return_value=sample_windows),
        patch("desktop_agent.calm_workspace.win32gui") as mock_win32,
    ):
        mock_win32.IsWindow.return_value = True
        mock_win32.IsIconic.return_value = False

        chk = client.get("/api/desktop/winddown/check").json()
        assert chk["is_night_time"] is True
        assert chk["brightness_supported"] is True
        assert chk["current_brightness"] == 85
        assert chk["reversible"] is True

        prop = client.post(
            "/api/desktop/propose",
            json={"action_type": "night_winddown", "params": {"target_brightness": 25}},
        ).json()
        applied = client.post(
            "/api/desktop/confirm",
            json={"approval_token": prop["approval_token"], "approved": True},
        ).json()
        assert applied["status"] == "completed"
        d = applied["results"][0]["data"]
        assert d["brightness_adjusted"] is True
        assert d["previous_brightness"] == 85
        assert d["new_brightness"] == 25
        assert d["minimized_count"] == 1
        assert brightness.level == 25

        # Revert restores original 85% brightness and Spotify window.
        prop_rev = client.post(
            "/api/desktop/propose",
            json={"action_type": "revert_night_winddown"},
        ).json()
        reverted = client.post(
            "/api/desktop/confirm",
            json={"approval_token": prop_rev["approval_token"], "approved": True},
        ).json()
        assert reverted["status"] == "completed"
        rd = reverted["results"][0]["data"]
        assert rd["brightness_restored"] is True
        assert rd["restored_brightness"] == 85
        assert rd["restored_windows_count"] == 1
        assert brightness.level == 85

    # 2. Unsupported brightness hardware still works gracefully.
    client_u, _, _, _, _, _ = _build_env(
        test_root / "unsupported", brightness_supported=False, local_hour=14
    )
    chk_u = client_u.get("/api/desktop/winddown/check").json()
    assert chk_u["is_night_time"] is False
    assert chk_u["brightness_supported"] is False

    prop_u = client_u.post(
        "/api/desktop/propose",
        json={"action_type": "night_winddown"},
    ).json()
    res_u = client_u.post(
        "/api/desktop/confirm",
        json={"approval_token": prop_u["approval_token"], "approved": True},
    ).json()
    assert res_u["status"] == "completed"
    assert res_u["results"][0]["data"]["brightness_supported"] is False
    assert res_u["results"][0]["data"]["brightness_adjusted"] is False


def test_conversational_task_mode_lifecycle_dynamic_sequencing_and_voice_responses(test_root: Path) -> None:
    client, _, _, _, _, _ = _build_env(test_root)

    # 1. Proposed -> Declined via natural utterance ("no thanks"), no checkboxes needed.
    t_decl = client.post(
        "/api/desktop/tasks/propose",
        json={"source": "ai_engine", "action_type": "create_note", "target": "Declined Note"},
    ).json()
    assert t_decl["state"] == "proposed"
    assert t_decl["voice_prompt"]

    decl_res = client.post(
        f"/api/desktop/tasks/{t_decl['task_id']}/respond",
        json={"utterance": "no thanks, maybe later"},
    ).json()
    assert decl_res["state"] == "declined"
    assert decl_res["results"] == []

    # 2. Proposed -> Approved -> Running -> Paused mid-sequence -> Dynamically Append -> Approve -> Completed!
    t_flow = client.post(
        "/api/desktop/tasks/propose",
        json={
            "session_id": "sess_conv",
            "source": "ai_engine",
            "goal": "Organize study notes",
            "actions": [
                {"action_type": "create_note", "target": "Part 1", "params": {"content": "Step one"}},
                {"action_type": "create_note", "target": "Part 2", "params": {"content": "Step two"}, "delay_seconds": 2.0},
            ],
        },
    ).json()
    tid = t_flow["task_id"]
    assert t_flow["state"] == "proposed"

    holder: dict[str, object] = {}

    def _approve_and_run() -> None:
        r = client.post(
            f"/api/desktop/tasks/{tid}/respond",
            json={"utterance": "yes, please go ahead"},
        )
        holder["resp"] = r.json()

    worker = threading.Thread(target=_approve_and_run)
    worker.start()
    time.sleep(0.25)

    # Pause mid-flight while waiting before Step 2.
    pause_ack = client.post(
        f"/api/desktop/tasks/{tid}/respond",
        json={"utterance": "hold on, pause for a moment"},
    ).json()
    assert pause_ack["task_id"] == tid

    worker.join(timeout=5.0)
    assert not worker.is_alive()
    paused_state = holder["resp"]
    assert paused_state["state"] == "paused"  # type: ignore[index]
    assert paused_state["progress"]["completed_steps"] == 1  # type: ignore[index]

    # Dynamically append a third step while paused -> requires fresh explicit approval!
    appended = client.post(
        f"/api/desktop/tasks/{tid}/append",
        json={
            "actions": [
                {"action_type": "create_study_schedule", "target": "Evening Review", "params": {"subjects": ["Math"]}},
            ]
        },
    ).json()
    assert appended["state"] == "proposed"
    assert appended["requires_approval"] is True
    assert appended["progress"]["total_steps"] == 3

    # Attempting to resume without approving the newly appended step must be rejected (403).
    unapproved_resume = client.post(
        f"/api/desktop/tasks/{tid}/respond",
        json={"decision": "resume"},
    )
    assert unapproved_resume.status_code == 409 or unapproved_resume.status_code == 403

    # Approve via natural conversational phrase -> completes remaining step 2 & appended step 3!
    # Remove artificial 2s delay by noting step 2 already paused cleanly; let it complete now.
    completed = client.post(
        f"/api/desktop/tasks/{tid}/respond",
        json={"utterance": "okay sounds good, do it"},
    ).json()
    assert completed["state"] == "completed"
    assert completed["progress"]["completed_steps"] == 3
    assert completed["progress"]["percent"] == 100
    assert len(completed["results"]) == 3

    # 3. Proposed -> Cancelled via natural utterance ("cancel").
    t_can = client.post(
        "/api/desktop/tasks/propose",
        json={"action_type": "list_running_apps"},
    ).json()
    can_res = client.post(
        f"/api/desktop/tasks/{t_can['task_id']}/respond",
        json={"utterance": "cancel"},
    ).json()
    assert can_res["state"] == "cancelled"

    # Verify tasks listing and frontend events stream.
    tasks_list = client.get("/api/desktop/tasks").json()
    assert tasks_list["count"] >= 3
    events = client.get("/api/desktop/events").json()
    event_types = {e["event_type"] for e in events["events"]}
    assert {"task_proposed", "task_declined", "task_paused", "task_steps_appended", "task_completed", "task_cancelled"}.issubset(event_types)
