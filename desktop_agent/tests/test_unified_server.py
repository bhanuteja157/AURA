"""Tests for the unified root AURA FastAPI server (127.0.0.1:8000)."""

from __future__ import annotations

import shutil
import types
import uuid
from pathlib import Path
from typing import Any, Iterator

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from desktop_agent.config import DesktopAgentSettings, get_unified_host, load_unified_settings
from main import create_unified_app


@pytest.fixture
def test_root() -> Iterator[Path]:
    base = Path(__file__).resolve().parent / "_test_tmp" / uuid.uuid4().hex
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def _unified_test_settings(root: Path) -> DesktopAgentSettings:
    approved_dir = root / "approved"
    approved_dir.mkdir(parents=True, exist_ok=True)
    return DesktopAgentSettings(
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


def test_unified_loopback_security_and_graceful_unavailable_reporting(
    monkeypatch: pytest.MonkeyPatch, test_root: Path
) -> None:
    monkeypatch.setenv("AURA_HOST", "0.0.0.0")
    assert get_unified_host() == "127.0.0.1"

    unified_defaults = load_unified_settings()
    assert unified_defaults.host == "127.0.0.1"
    assert unified_defaults.port == 8000
    assert unified_defaults.unified_mode is True

    app = create_unified_app(
        settings=_unified_test_settings(test_root),
        root_dir=test_root,
        enable_session_monitor=False,
    )
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        h_body = health.json()
        assert h_body["status"] == "ok"
        assert h_body["service"] == "aura_unified"
        assert h_body["host"] == "127.0.0.1"
        assert h_body["port"] == 8000

        mods = client.get("/api/system/modules").json()
        assert mods["integration_mode"] == "unified_single_server"
        assert mods["modules"]["desktop_agent"]["available"] is True
        assert mods["modules"]["ai_engine"]["status"] == "unavailable"
        assert mods["modules"]["healthcare"]["status"] == "unavailable"
        assert mods["modules"]["frontend"]["status"] == "unavailable"

        # Relative paths confirmed in tool definitions.
        tools = client.get("/api/desktop/tools").json()
        assert tools["base_url"] == ""
        assert tools["ai_engine_url"] == "/api/ai"
        assert tools["healthcare_url"] == "/api/healthcare"

        # Landing fallback works cleanly when frontend/dist is not yet built.
        landing_html = client.get("/")
        assert landing_html.status_code == 200
        assert "AURA Unified Platform" in landing_html.text

        landing_json = client.get("/", headers={"Accept": "application/json"})
        assert landing_json.status_code == 200
        assert landing_json.json()["service"] == "aura_unified"

        # Preserved desktop endpoints work end-to-end on the unified server.
        prop = client.post(
            "/api/desktop/propose",
            json={"action_type": "create_note", "target": "Unified Note"},
        ).json()
        conf = client.post(
            "/api/desktop/confirm",
            json={"approval_token": prop["approval_token"], "approval_id": prop["approval_id"], "approved": True},
        ).json()
        assert conf["status"] == "completed"


def test_unified_mounts_teammate_routers_db_lifecycle_and_static_frontend(test_root: Path) -> None:
    # Build mock frontend/dist production bundle.
    dist_dir = test_root / "frontend" / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    (dist_dir / "index.html").write_text("<html><body><div id='root'>AURA UI</div></body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('aura');", encoding="utf-8")

    # Mock AI Engine module with APIRouter + internal desktop engine hook.
    ai_router = APIRouter()
    bound_refs: dict[str, Any] = {}

    @ai_router.get("/ping")
    def ai_ping() -> dict[str, Any]:
        return {"ok": True, "has_desktop_engine": "engine" in bound_refs}

    def bind_desktop_engine(engine: Any, task_manager: Any) -> None:
        bound_refs["engine"] = engine
        bound_refs["task_manager"] = task_manager

    mock_ai_mod = types.SimpleNamespace(
        __name__="mock_ai_engine",
        router=ai_router,
        bind_desktop_engine=bind_desktop_engine,
    )

    # Mock Healthcare module with APIRouter, DB lifecycle, and in-process activity handler.
    hc_router = APIRouter()
    lifecycle_state = {"db_initialized": False, "shutdown_called": False}
    received_activities: list[dict[str, Any]] = []

    @hc_router.get("/status")
    def hc_status() -> dict[str, bool]:
        return {"db": lifecycle_state["db_initialized"]}

    def init_db() -> None:
        lifecycle_state["db_initialized"] = True

    def check_db_health() -> dict[str, Any]:
        return {"initialized": lifecycle_state["db_initialized"]}

    def handle_desktop_activity(snapshot: dict[str, Any]) -> dict[str, Any]:
        received_activities.append(snapshot)
        return {"accepted": True}

    def shutdown() -> None:
        lifecycle_state["shutdown_called"] = True

    mock_hc_mod = types.SimpleNamespace(
        __name__="mock_healthcare",
        router=hc_router,
        init_db=init_db,
        check_db_health=check_db_health,
        handle_desktop_activity=handle_desktop_activity,
        shutdown=shutdown,
    )

    app = create_unified_app(
        settings=_unified_test_settings(test_root),
        root_dir=test_root,
        enable_session_monitor=False,
        ai_engine_module=mock_ai_mod,
        healthcare_module=mock_hc_mod,
        frontend_dist_dir=dist_dir,
    )

    with TestClient(app) as client:
        mods = client.get("/api/system/modules").json()
        assert mods["modules"]["ai_engine"]["status"] == "loaded"
        assert mods["modules"]["healthcare"]["status"] == "loaded"
        assert mods["modules"]["frontend"]["status"] == "serving_static"
        assert mods["database"]["status"] == "connected"
        assert lifecycle_state["db_initialized"] is True

        # Mounted AI Engine route sees internal desktop_engine via Python hook.
        ai_ping_res = client.get("/api/ai/ping").json()
        assert ai_ping_res == {"ok": True, "has_desktop_engine": True}

        # Mounted Healthcare route works.
        assert client.get("/api/healthcare/status").json() == {"db": True}

        # SafeBridge activity push uses internal Python handler directly.
        act = client.get("/api/desktop/safebridge/activity?push=true")
        assert act.status_code == 200
        assert len(received_activities) == 1
        assert received_activities[0]["phi_included"] is False

        # Static frontend + assets + SPA fallback work, while unknown /api/* returns 404 JSON.
        assert "AURA UI" in client.get("/").text
        assert "console.log('aura')" in client.get("/assets/app.js").text
        assert "AURA UI" in client.get("/study/calm-mode").text

        missing_api = client.get("/api/does-not-exist")
        assert missing_api.status_code == 404
        assert missing_api.json()["error"]["code"] == "HTTP_ERROR"

    assert lifecycle_state["shutdown_called"] is True
