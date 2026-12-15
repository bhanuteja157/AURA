"""Comprehensive tests for the AURA Desktop Automation Engine."""

from __future__ import annotations

import shutil
import threading
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image

from desktop_agent.config import DesktopAgentSettings
from desktop_agent.main import create_app


@pytest.fixture
def test_root() -> Path:
    """Create a clean temporary directory outside AppData so strict AppData safety blocks stay active."""
    base = Path(__file__).resolve().parent / "_test_tmp" / uuid.uuid4().hex
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


class FakeClock:
    """Deterministic monotonic clock for testing 120s approval token expiration."""

    def __init__(self, initial: float = 1000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _build_test_client(tmp_path: Path) -> tuple[TestClient, FakeClock, Path, Path, Path]:
    approved_dir = tmp_path / "approved_docs"
    approved_dir.mkdir()
    workspace_dir = tmp_path / "workspace"
    screenshots_dir = tmp_path / "screenshots"
    clock = FakeClock()

    settings = DesktopAgentSettings(
        host="127.0.0.1",
        port=8001,
        allowed_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        token_ttl_seconds=120,
        approved_dirs=[approved_dir],
        workspace_dir=workspace_dir,
        screenshots_dir=screenshots_dir,
    )
    app = create_app(settings=settings, clock=clock)
    return TestClient(app), clock, approved_dir, workspace_dir, screenshots_dir


def test_health_actions_status_and_swagger_available(test_root: Path) -> None:
    client, _, _, _, _ = _build_test_client(test_root)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    actions = client.get("/api/desktop/actions")
    assert actions.status_code == 200
    body = actions.json()
    assert body["token_ttl_seconds"] == 120
    assert set(body["approved_apps"].keys()) == {
        "calculator",
        "notepad",
        "explorer",
        "chrome",
        "vscode",
    }
    action_names = {item["action_type"] for item in body["actions"]}
    assert {
        "open_app",
        "open_website",
        "list_running_apps",
        "switch_window",
        "minimize_window",
        "restore_window",
        "capture_screenshot",
        "get_active_window",
        "inspect_folder",
        "read_document",
        "create_note",
        "create_study_schedule",
        "create_assignment_plan",
        "calm_minimize",
        "calm_restore",
        "cognitive_offload",
        "night_winddown",
        "revert_night_winddown",
    }.issubset(action_names)
    assert len(body["actions"]) == 18

    status = client.get("/api/desktop/status")
    assert status.status_code == 200
    assert status.json()["status"] == "idle"

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    for endpoint in (
        "/health",
        "/api/desktop/actions",
        "/api/desktop/propose",
        "/api/desktop/confirm",
        "/api/desktop/status",
        "/api/desktop/stop",
    ):
        assert endpoint in paths

    docs = client.get("/docs")
    assert docs.status_code == 200


def test_denied_and_single_use_permissions(test_root: Path) -> None:
    client, _, approved_dir, _, _ = _build_test_client(test_root)
    (approved_dir / "notes.txt").write_text("hello", encoding="utf-8")

    propose = client.post(
        "/api/desktop/propose",
        json={
            "session_id": "sess_deny",
            "action": {
                "action_type": "read_document",
                "target": str(approved_dir / "notes.txt"),
            },
        },
    )
    assert propose.status_code == 200
    prop = propose.json()
    assert prop["risk_level"] == "high"
    assert prop["expires_in_seconds"] == 120

    # Deny the action explicitly.
    denied = client.post(
        "/api/desktop/confirm",
        json={
            "approval_token": prop["approval_token"],
            "approved": False,
            "reason": "Not right now",
        },
    )
    assert denied.status_code == 200
    denied_body = denied.json()
    assert denied_body["status"] == "denied"
    assert denied_body["executed"] is False
    assert denied_body["results"] == []

    # Reusing the same token to approve afterward must fail (single-use).
    replay = client.post(
        "/api/desktop/confirm",
        json={
            "approval_token": prop["approval_token"],
            "approved": True,
        },
    )
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "TOKEN_ALREADY_USED"

    status = client.get("/api/desktop/status").json()
    assert status["recent_history"][0]["status"] == "denied"


def test_expired_approval_token_rejected_after_120_seconds(test_root: Path) -> None:
    client, clock, _, _, _ = _build_test_client(test_root)

    propose = client.post(
        "/api/desktop/propose",
        json={
            "session_id": "sess_expire",
            "action_type": "list_running_apps",
        },
    )
    assert propose.status_code == 200
    token = propose.json()["approval_token"]

    clock.advance(121.0)

    confirm = client.post(
        "/api/desktop/confirm",
        json={"approval_token": token, "approved": True},
    )
    assert confirm.status_code == 403
    assert confirm.json()["error"]["code"] == "APPROVAL_TOKEN_EXPIRED"


def test_security_blocks_unauthorized_apps_urls_paths_and_shell(test_root: Path) -> None:
    client, _, approved_dir, _, _ = _build_test_client(test_root)

    # Disallowed app
    r1 = client.post(
        "/api/desktop/propose",
        json={"action_type": "open_app", "target": "powershell"},
    )
    assert r1.status_code == 403
    assert r1.json()["error"]["code"] == "UNAPPROVED_APPLICATION"

    # Unapproved website
    r2 = client.post(
        "/api/desktop/propose",
        json={"action_type": "open_website", "target": "https://untrusted-site.example.org"},
    )
    assert r2.status_code == 403
    assert r2.json()["error"]["code"] == "UNAPPROVED_WEBSITE"

    # Unsafe URL scheme
    r3 = client.post(
        "/api/desktop/propose",
        json={"action_type": "open_website", "target": "file:///C:/Windows/win.ini"},
    )
    assert r3.status_code == 403
    assert r3.json()["error"]["code"] == "UNAPPROVED_URL_SCHEME"

    # Outside approved folders
    r4 = client.post(
        "/api/desktop/propose",
        json={"action_type": "inspect_folder", "target": r"C:\Windows"},
    )
    assert r4.status_code == 403

    # Traversal attempt
    r5 = client.post(
        "/api/desktop/propose",
        json={"action_type": "read_document", "target": str(approved_dir / ".." / "secret.txt")},
    )
    assert r5.status_code == 403
    assert r5.json()["error"]["code"] == "PATH_TRAVERSAL_BLOCKED"

    # Credential / sensitive file inside approved folder
    (approved_dir / ".env").write_text("API_KEY=secret", encoding="utf-8")
    r6 = client.post(
        "/api/desktop/propose",
        json={"action_type": "read_document", "target": str(approved_dir / ".env")},
    )
    assert r6.status_code == 403
    assert r6.json()["error"]["code"] == "SENSITIVE_PATH_BLOCKED"

    # Arbitrary shell command action type rejected by schema validation
    r7 = client.post(
        "/api/desktop/propose",
        json={"action_type": "run_shell", "target": "whoami"},
    )
    assert r7.status_code == 422
    assert r7.json()["error"]["code"] == "VALIDATION_ERROR"


def test_folder_inspection_documents_notes_schedules_plans_and_screenshot(test_root: Path) -> None:
    client, _, approved_dir, workspace_dir, screenshots_dir = _build_test_client(test_root)

    # Create sample assignment docs and a sensitive file that must be skipped.
    (approved_dir / ".env").write_text("SECRET=1", encoding="utf-8")
    (approved_dir / "essay_prompt.txt").write_text("Write an essay on AI ethics.", encoding="utf-8")

    docx_path = approved_dir / "assignment.docx"
    doc = Document()
    doc.add_paragraph("CS101 Lab Assignment")
    doc.add_paragraph("Implement binary search and analyze complexity.")
    doc.save(str(docx_path))

    # Sequential task combining inspection, reading, artifact creation, and screenshot.
    with patch("desktop_agent.intelligence.pyautogui.screenshot") as mock_shot:
        mock_shot.return_value = Image.new("RGB", (64, 48), color="blue")

        propose = client.post(
            "/api/desktop/propose",
            json={
                "session_id": "sess_seq",
                "source": "ai_engine",
                "goal": "Review assignment and prepare study plan",
                "actions": [
                    {"action_type": "inspect_folder", "target": str(approved_dir)},
                    {"action_type": "read_document", "target": str(docx_path)},
                    {
                        "action_type": "create_note",
                        "target": "Ethics Notes",
                        "params": {"content": "Focus on transparency and consent.", "tags": ["cs101"]},
                    },
                    {
                        "action_type": "create_study_schedule",
                        "target": "Midterm Prep",
                        "params": {"subjects": ["Algorithms", "Ethics"], "focus_minutes": 40, "break_minutes": 10},
                    },
                    {
                        "action_type": "create_assignment_plan",
                        "target": "Lab 2 Plan",
                        "params": {"course": "CS101", "due_date": "2026-12-20"},
                    },
                    {"action_type": "capture_screenshot", "params": {"label": "study_check"}},
                ],
            },
        )
        assert propose.status_code == 200
        token = propose.json()["approval_token"]
        assert len(propose.json()["steps"]) == 6

        confirm = client.post(
            "/api/desktop/confirm",
            json={"approval_token": token, "approved": True},
        )
        assert confirm.status_code == 200
        res = confirm.json()
        assert res["status"] == "completed"
        assert res["executed"] is True
        assert len(res["results"]) == 6

        # Folder inspection must hide .env and include assignment.docx.
        folder_entries = res["results"][0]["data"]["entries"]
        names = {e["name"] for e in folder_entries}
        assert ".env" not in names
        assert "assignment.docx" in names
        assert "essay_prompt.txt" in names

        # DOCX content extracted.
        assert "Implement binary search" in res["results"][1]["data"]["content"]

        # Workspace artifacts created on disk.
        assert Path(res["results"][2]["data"]["file_path"]).exists()
        assert Path(res["results"][3]["data"]["file_path"]).exists()
        assert Path(res["results"][4]["data"]["file_path"]).exists()
        assert workspace_dir.exists()

        # Screenshot saved inside screenshots_dir.
        shot_path = Path(res["results"][5]["data"]["file_path"])
        assert shot_path.exists()
        assert shot_path.parent == screenshots_dir


def test_stop_cancels_pending_and_active_sequential_tasks(test_root: Path) -> None:
    client, _, _, _, _ = _build_test_client(test_root)

    # 1. Stop cancels pending proposals.
    p_idle = client.post(
        "/api/desktop/propose",
        json={"action_type": "list_running_apps"},
    ).json()
    stop_idle = client.post("/api/desktop/stop")
    assert stop_idle.status_code == 200
    assert stop_idle.json()["cancelled_pending_proposals"] == 1

    cancelled_confirm = client.post(
        "/api/desktop/confirm",
        json={"approval_token": p_idle["approval_token"], "approved": True},
    )
    assert cancelled_confirm.status_code == 409

    # 2. Stop interrupts an active multi-step task during delay_seconds.
    p_seq = client.post(
        "/api/desktop/propose",
        json={
            "session_id": "sess_stop",
            "actions": [
                {"action_type": "get_active_window"},
                {"action_type": "list_running_apps", "delay_seconds": 3.0},
            ],
        },
    ).json()

    confirm_holder: dict[str, object] = {}

    def _run_confirm() -> None:
        resp = client.post(
            "/api/desktop/confirm",
            json={"approval_token": p_seq["approval_token"], "approved": True},
        )
        confirm_holder["response"] = resp.json()

    thread = threading.Thread(target=_run_confirm)
    thread.start()
    time.sleep(0.25)

    stop_active = client.post("/api/desktop/stop")
    assert stop_active.status_code == 200
    assert stop_active.json()["cancelled_active_task"] is True

    thread.join(timeout=5.0)
    assert not thread.is_alive()
    payload = confirm_holder["response"]
    assert payload["status"] == "cancelled"  # type: ignore[index]
    assert len(payload["results"]) == 2  # type: ignore[index]
    assert payload["results"][0]["status"] == "completed"  # type: ignore[index]
    assert payload["results"][1]["status"] == "cancelled"  # type: ignore[index]


def test_application_and_window_control_actions(test_root: Path) -> None:
    client, _, _, _, _ = _build_test_client(test_root)

    with (
        patch("desktop_agent.app_control.subprocess.Popen") as mock_popen,
        patch(
            "desktop_agent.app_control.enumerate_visible_windows",
            return_value=[
                {
                    "hwnd": 101,
                    "title": "Untitled - Notepad",
                    "pid": 4321,
                    "process_name": "notepad.exe",
                    "is_active": False,
                    "is_minimized": False,
                    "bounds": {"left": 0, "top": 0, "right": 800, "bottom": 600},
                }
            ],
        ),
        patch("desktop_agent.app_control.win32gui") as mock_win32,
    ):
        mock_popen.return_value.pid = 4321
        mock_win32.IsIconic.return_value = False

        prop = client.post(
            "/api/desktop/propose",
            json={
                "session_id": "sess_apps",
                "actions": [
                    {"action_type": "open_app", "target": "notepad"},
                    {"action_type": "open_website", "target": "https://docs.python.org"},
                    {"action_type": "switch_window", "target": "notepad"},
                    {"action_type": "minimize_window", "target": "notepad"},
                    {"action_type": "restore_window", "target": "notepad"},
                ],
            },
        )
        assert prop.status_code == 200
        res = client.post(
            "/api/desktop/confirm",
            json={"approval_token": prop.json()["approval_token"], "approved": True},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "completed"
        assert [r["status"] for r in body["results"]] == ["completed"] * 5
        mock_win32.SetForegroundWindow.assert_called()
        mock_win32.ShowWindow.assert_called()


def _build_minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length " + str(len(stream)).encode("ascii") + b" >> stream\n" + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(buf)


def test_pdf_document_reading(test_root: Path) -> None:
    client, _, approved_dir, _, _ = _build_test_client(test_root)
    pdf_path = approved_dir / "syllabus.pdf"
    pdf_path.write_bytes(_build_minimal_pdf("AURA PDF Syllabus Test"))

    prop = client.post(
        "/api/desktop/propose",
        json={"action_type": "read_document", "target": str(pdf_path)},
    )
    assert prop.status_code == 200
    res = client.post(
        "/api/desktop/confirm",
        json={"approval_token": prop.json()["approval_token"], "approved": True},
    )
    assert res.status_code == 200
    data = res.json()["results"][0]["data"]
    assert data["page_count"] == 1
    assert "AURA PDF Syllabus Test" in data["content"]

