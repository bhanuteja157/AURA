"""Mocked cross-module integration tests across AI Engine (8002), Healthcare (8003), and Frontend (5173)."""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from desktop_agent.config import DesktopAgentSettings, get_allowed_origins, get_host
from desktop_agent.main import create_app


@pytest.fixture
def test_root() -> Iterator[Path]:
    base = Path(__file__).resolve().parent / "_test_tmp" / uuid.uuid4().hex
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _build_integration_client(
    root: Path,
    *,
    captured_healthcare_posts: list[dict[str, object]] | None = None,
    healthcare_online: bool = True,
) -> tuple[TestClient, list[int]]:
    approved_dir = root / "approved"
    approved_dir.mkdir(parents=True, exist_ok=True)
    workspace_dir = root / "workspace"
    screenshots_dir = root / "screenshots"
    chimes: list[int] = []

    def _mock_healthcare_handler(request: httpx.Request) -> httpx.Response:
        if not healthcare_online:
            raise httpx.ConnectError("Mocked Healthcare 8003 offline", request=request)
        if captured_healthcare_posts is not None and request.content:
            captured_healthcare_posts.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"received": True, "service": "mocked_healthcare_8003"})

    settings = DesktopAgentSettings(
        host="127.0.0.1",
        port=8001,
        allowed_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        token_ttl_seconds=120,
        approved_dirs=[approved_dir],
        workspace_dir=workspace_dir,
        screenshots_dir=screenshots_dir,
        ai_engine_url="http://127.0.0.1:8002",
        healthcare_url="http://127.0.0.1:8003",
    )
    app = create_app(
        settings=settings,
        sound_player=lambda: chimes.append(1),
        enable_session_monitor=False,
        healthcare_transport=httpx.MockTransport(_mock_healthcare_handler),
    )
    return TestClient(app), chimes


def test_localhost_binding_and_cors_security(monkeypatch: pytest.MonkeyPatch, test_root: Path) -> None:
    monkeypatch.setenv("DESKTOP_AGENT_HOST", "0.0.0.0")
    assert get_host() == "127.0.0.1"

    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "*, http://localhost:5173")
    origins = get_allowed_origins()
    assert "*" not in origins
    assert origins == ["http://localhost:5173"]

    client, _ = _build_integration_client(test_root)
    ok_resp = client.get("/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert ok_resp.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

    blocked_resp = client.get("/health", headers={"Origin": "https://malicious.example.com"})
    assert "access-control-allow-origin" not in blocked_resp.headers


def test_ai_engine_tools_approval_id_compatibility_and_duplicate_prevention(test_root: Path) -> None:
    client, _ = _build_integration_client(test_root)

    # 1. Mocked AI engine (8002) discovers tool schemas.
    tools_resp = client.get("/api/desktop/tools")
    assert tools_resp.status_code == 200
    tools_body = tools_resp.json()
    assert tools_body["ai_engine_url"] == "http://127.0.0.1:8002"
    assert tools_body["healthcare_url"] == "http://127.0.0.1:8003"
    assert len(tools_body["tools"]) == 18

    # 2. Propose with idempotency_key -> returns matching approval_id & proposal_id plus approval_token.
    p1 = client.post(
        "/api/desktop/propose",
        json={
            "session_id": "ai_sess_1",
            "source": "ai_engine",
            "idempotency_key": "ai-tool-call-001",
            "action_type": "create_note",
            "target": "AI Integration Note",
            "params": {"content": "Verified idempotency"},
        },
    ).json()
    assert p1["approval_id"] == p1["proposal_id"]
    assert p1["approval_token"].startswith("aura_tok_")

    # Retrying propose while pending returns the identical proposal/token instead of creating a duplicate.
    p1_retry = client.post(
        "/api/desktop/propose",
        json={
            "session_id": "ai_sess_1",
            "source": "ai_engine",
            "idempotency_key": "ai-tool-call-001",
            "action_type": "create_note",
            "target": "AI Integration Note",
            "params": {"content": "Verified idempotency"},
        },
    ).json()
    assert p1_retry["approval_id"] == p1["approval_id"]
    assert p1_retry["approval_token"] == p1["approval_token"]

    # 3. Confirm without approval_token (passing approval_id only) must fail cleanly.
    missing_tok = client.post(
        "/api/desktop/confirm",
        json={"approval_id": p1["approval_id"], "approved": True},
    )
    assert missing_tok.status_code == 400
    assert missing_tok.json()["error"]["code"] == "MISSING_APPROVAL_TOKEN"

    # Mismatched approval_id fails cleanly.
    mismatch = client.post(
        "/api/desktop/confirm",
        json={
            "approval_token": p1["approval_token"],
            "approval_id": "prop_wrong_id",
            "approved": True,
        },
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["error"]["code"] == "PROPOSAL_MISMATCH"

    # 4. Concurrent confirm race -> exactly ONE succeeds, duplicate is blocked with 409!
    def _confirm_once() -> tuple[int, dict[str, object]]:
        r = client.post(
            "/api/desktop/confirm",
            json={
                "approval_token": p1["approval_token"],
                "approval_id": p1["approval_id"],
                "approved": True,
            },
        )
        return r.status_code, r.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_confirm_once)
        f2 = pool.submit(_confirm_once)
        outcomes = [f1.result(), f2.result()]

    statuses = sorted(code for code, _ in outcomes)
    assert statuses == [200, 409]

    # Retrying the same idempotency_key after execution must also be blocked!
    dup_after = client.post(
        "/api/desktop/propose",
        json={
            "session_id": "ai_sess_1",
            "source": "ai_engine",
            "idempotency_key": "ai-tool-call-001",
            "action_type": "create_note",
            "target": "AI Integration Note",
        },
    )
    assert dup_after.status_code == 409
    assert dup_after.json()["error"]["code"] == "DUPLICATE_EXECUTION_PREVENTED"


def test_safebridge_activity_push_appointment_reminder_and_offline_fallback(test_root: Path) -> None:
    posted_payloads: list[dict[str, object]] = []
    client, chimes = _build_integration_client(
        test_root / "online",
        captured_healthcare_posts=posted_payloads,
        healthcare_online=True,
    )

    # Surface PHI-free appointment reminder from mocked Healthcare backend (8003).
    rem = client.post(
        "/api/desktop/safebridge/reminder",
        json={
            "session_id": "hc_sess_1",
            "source": "healthcare",
            "title": "Counseling Check-In",
            "appointment_time": "4:00 PM",
            "minutes_until": 15,
            "provider_label": "Dr. Rao",
            "audible": True,
        },
    )
    assert rem.status_code == 200
    rem_body = rem.json()
    assert rem_body["audible_played"] is True
    assert "Dr. Rao" in rem_body["voice_prompt"]
    assert len(chimes) == 1

    # Query & push activity snapshot to mocked Healthcare 8003.
    act = client.get("/api/desktop/safebridge/activity?push=true")
    assert act.status_code == 200
    act_body = act.json()
    assert act_body["phi_included"] is False
    assert len(act_body["active_reminders"]) == 1
    assert len(posted_payloads) == 1
    assert posted_payloads[0]["phi_included"] is False

    # Verify graceful resilience when Healthcare 8003 is offline.
    client_offline, _ = _build_integration_client(
        test_root / "offline",
        healthcare_online=False,
    )
    act_off = client_offline.get("/api/desktop/safebridge/activity?push=true")
    assert act_off.status_code == 200


def test_urgent_human_care_escalation_interrupts_active_tasks_and_timers(test_root: Path) -> None:
    client, _ = _build_integration_client(test_root)

    # Start active focus session timer (as if student is studying).
    sess = client.post(
        "/api/desktop/session/start",
        json={"session_id": "esc_sess", "recommend_break_after_minutes": 35},
    ).json()
    assert sess["state"] == "active"

    # Start a pending conversational proposal AND a running multi-step nonessential task.
    pending_prop = client.post(
        "/api/desktop/propose",
        json={"session_id": "esc_sess", "action_type": "create_note", "target": "Later Note"},
    ).json()
    assert pending_prop["approval_id"]

    running_task = client.post(
        "/api/desktop/tasks/propose",
        json={
            "session_id": "esc_sess",
            "source": "ai_engine",
            "actions": [
                {"action_type": "create_note", "target": "Study Note 1"},
                {"action_type": "create_note", "target": "Study Note 2", "delay_seconds": 3.0},
            ],
        },
    ).json()
    tid = running_task["task_id"]

    result_box: dict[str, object] = {}

    def _run_task() -> None:
        r = client.post(
            f"/api/desktop/tasks/{tid}/respond",
            json={"utterance": "yes, go ahead", "approval_id": running_task["approval_id"]},
        )
        result_box["task_resp"] = r.json()

    worker = threading.Thread(target=_run_task)
    worker.start()
    time.sleep(0.25)

    # Trigger urgent SafeBridge human-care escalation mid-flight!
    esc = client.post(
        "/api/desktop/safebridge/escalate",
        json={
            "session_id": "esc_sess",
            "source": "safebridge",
            "severity": "crisis",
            "reason": "Immediate support requested by SafeBridge",
            "pause_timers": True,
        },
    )
    assert esc.status_code == 200
    esc_body = esc.json()
    assert esc_body["escalation_active"] is True
    assert esc_body["interrupted_task_id"] == tid
    assert esc_body["timers_paused"] is True
    assert esc_body["cancelled_pending_proposals"] >= 1

    worker.join(timeout=5.0)
    assert not worker.is_alive()
    assert result_box["task_resp"]["state"] == "cancelled"  # type: ignore[index]

    # Focus session timer must now be paused.
    assert client.get("/api/desktop/session").json()["state"] == "paused"

    # Nonessential study/app tasks are blocked while escalation is active.
    blocked_study = client.post(
        "/api/desktop/propose",
        json={"session_id": "esc_sess", "action_type": "open_app", "target": "calculator"},
    )
    assert blocked_study.status_code == 409
    assert blocked_study.json()["error"]["code"] == "ESCALATION_ACTIVE"

    # Approved mental-health helpline links remain allowed (still requiring explicit consent!).
    helpline_prop = client.post(
        "/api/desktop/propose",
        json={"session_id": "esc_sess", "action_type": "open_website", "target": "https://988lifeline.org"},
    )
    assert helpline_prop.status_code == 200

    # Resolve escalation -> nonessential proposals become available again.
    resolved = client.post(
        "/api/desktop/safebridge/resolve",
        json={"session_id": "esc_sess", "resolved_by": "safebridge", "note": "User stabilized"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["escalation_active"] is False

    resumed_prop = client.post(
        "/api/desktop/propose",
        json={"session_id": "esc_sess", "action_type": "open_app", "target": "calculator"},
    )
    assert resumed_prop.status_code == 200
