"""Unified AURA FastAPI server running on http://127.0.0.1:8000.

Integrates Desktop Agent, optional AI Engine and Healthcare/SafeBridge modules,
database lifecycle checks, and static React frontend production serving through
a single Uvicorn process.
"""

from __future__ import annotations

import importlib
import inspect
import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Callable

import httpx
import uvicorn
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from desktop_agent.config import (
    PROJECT_ROOT,
    SERVICE_VERSION,
    DesktopAgentSettings,
    get_unified_host,
    get_unified_port,
    load_unified_settings,
)
from desktop_agent.executor import DesktopAutomationEngine
from desktop_agent.night_winddown import BrightnessBackend
from desktop_agent.router import create_desktop_router, register_desktop_exception_handlers
from desktop_agent.safety import format_utc, utc_now
from desktop_agent.session_manager import play_gentle_chime
from desktop_agent.task_mode import ConversationalTaskManager

logger = logging.getLogger("aura.unified")

HOST = get_unified_host()
PORT = get_unified_port()


def _has_python_sources(module_dir: Path) -> bool:
    """Return True if a teammate module directory contains actual Python source files."""
    if not module_dir.exists() or not module_dir.is_dir():
        return False
    return any(
        p.suffix == ".py" and p.name != "__init__.py"
        for p in module_dir.rglob("*.py")
    )


def _integrate_optional_module(
    *,
    package_name: str,
    default_prefix: str,
    application: FastAPI,
    engine: DesktopAutomationEngine,
    task_manager: ConversationalTaskManager,
    root_dir: Path,
    override_module: Any | None = None,
) -> tuple[dict[str, Any], list[Callable[[], Any]], list[Callable[[], Any]], Any | None]:
    """Discover and mount an optional teammate module without creating duplicate stubs."""
    startup_hooks: list[Callable[[], Any]] = []
    shutdown_hooks: list[Callable[[], Any]] = []
    pkg_dir = root_dir / package_name

    if override_module is None and not _has_python_sources(pkg_dir):
        return (
            {
                "available": False,
                "status": "unavailable",
                "mounted_prefix": None,
                "integration_mode": None,
                "reason": f"No Python module files found in {package_name}/ (awaiting teammate implementation).",
            },
            startup_hooks,
            shutdown_hooks,
            None,
        )

    candidates = (
        [override_module]
        if override_module is not None
        else [f"{package_name}.main", f"{package_name}.router", f"{package_name}.routes", f"{package_name}.api", f"{package_name}.app"]
    )

    last_error: str | None = None
    for candidate in candidates:
        try:
            mod = candidate if override_module is not None else importlib.import_module(str(candidate))
        except ModuleNotFoundError as exc:
            # Missing sub-candidate (e.g. routes.py doesn't exist) vs missing dependency.
            if exc.name == candidate or exc.name == package_name:
                continue
            last_error = f"Missing dependency in {candidate}: {exc}"
            break
        except Exception as exc:
            last_error = f"Failed to import {candidate}: {exc}"
            break

        # Wire in-process Python integration hooks if provided by teammate module.
        for hook_name in ("bind_desktop_engine", "configure_desktop_integration"):
            hook = getattr(mod, hook_name, None)
            if callable(hook):
                try:
                    sig = inspect.signature(hook)
                    if len(sig.parameters) >= 2:
                        hook(engine, task_manager)
                    else:
                        hook(engine)
                except Exception as exc:
                    logger.warning("Integration hook %s failed for %s: %s", hook_name, package_name, exc)

        if package_name == "healthcare":
            for handler_name in ("handle_desktop_activity", "record_desktop_activity"):
                handler = getattr(mod, handler_name, None)
                if callable(handler):
                    engine.safebridge.set_healthcare_handler(handler)
                    break

        for s_hook in ("init_db", "startup", "on_startup"):
            fn = getattr(mod, s_hook, None)
            if callable(fn):
                startup_hooks.append(fn)
        for sd_hook in ("shutdown", "on_shutdown"):
            fn = getattr(mod, sd_hook, None)
            if callable(fn):
                shutdown_hooks.append(fn)

        for reg_name in (f"register_{package_name}_exception_handlers", "register_exception_handlers"):
            reg_fn = getattr(mod, reg_name, None)
            if callable(reg_fn):
                try:
                    reg_fn(application)
                except Exception as exc:
                    logger.warning("Exception handler registration failed for %s: %s", package_name, exc)

        router = getattr(mod, "router", None)
        if isinstance(router, APIRouter):
            route_paths = [getattr(r, "path", "") for r in router.routes]
            already_prefixed = any(
                p.startswith(("/api/", "/ai/", "/healthcare/", "/safebridge/"))
                for p in route_paths
            )
            mount_prefix = "" if already_prefixed else default_prefix
            application.include_router(router, prefix=mount_prefix)
            routes_count = len(router.routes)
            extra_router = getattr(mod, "agentic_router", None)
            if isinstance(extra_router, APIRouter):
                application.include_router(extra_router)
                routes_count += len(extra_router.routes)
            return (
                {
                    "available": True,
                    "status": "loaded",
                    "mounted_prefix": mount_prefix or "/",
                    "integration_mode": "APIRouter",
                    "routes_count": routes_count,
                },
                startup_hooks,
                shutdown_hooks,
                mod,
            )

        sub_app = getattr(mod, "app", None)
        if isinstance(sub_app, FastAPI):
            application.mount(default_prefix, sub_app)
            return (
                {
                    "available": True,
                    "status": "loaded",
                    "mounted_prefix": default_prefix,
                    "integration_mode": "mounted_asgi_app",
                    "routes_count": len(sub_app.routes),
                },
                startup_hooks,
                shutdown_hooks,
                mod,
            )

        last_error = f"Module {getattr(mod, '__name__', package_name)} has no 'router' (APIRouter) or 'app' (FastAPI)."

    return (
        {
            "available": False,
            "status": "error" if last_error else "unavailable",
            "mounted_prefix": None,
            "integration_mode": None,
            "reason": last_error or f"No FastAPI router/app found in {package_name}/.",
        },
        startup_hooks,
        shutdown_hooks,
        None,
    )


def _check_database_connectivity(
    *,
    root_dir: Path,
    healthcare_status: dict[str, Any],
    healthcare_override: Any | None = None,
) -> dict[str, Any]:
    """Check SQLite/database readiness without creating unsolicited teammate DB files."""
    if healthcare_override is not None:
        fn = getattr(healthcare_override, "check_db_health", None)
        if callable(fn):
            try:
                return {"status": "connected", "source": "healthcare", "detail": fn()}
            except Exception as exc:
                return {"status": "error", "source": "healthcare", "reason": str(exc)}

    db_url = os.getenv("DATABASE_URL", "sqlite:///./healthcare/data/aura_local.db").strip()
    if db_url.startswith("sqlite:///"):
        raw_rel = db_url[len("sqlite:///") :]
        db_path = Path(raw_rel)
        if not db_path.is_absolute():
            db_path = (root_dir / db_path).resolve()

        if db_path.exists():
            try:
                conn = sqlite3.connect(str(db_path))
                try:
                    conn.execute("SELECT 1").fetchone()
                finally:
                    conn.close()
                return {
                    "status": "connected",
                    "driver": "sqlite3",
                    "sqlite_version": sqlite3.sqlite_version,
                    "path": str(db_path),
                }
            except Exception as exc:
                return {
                    "status": "error",
                    "driver": "sqlite3",
                    "path": str(db_path),
                    "reason": str(exc),
                }

        return {
            "status": "standby",
            "driver": "sqlite3",
            "sqlite_version": sqlite3.sqlite_version,
            "configured_url": db_url,
            "healthcare_loaded": bool(healthcare_status.get("available")),
            "note": "SQLite driver ready; database file will be initialized by healthcare module when available.",
        }

    return {
        "status": "configured",
        "configured_url": db_url.split("@")[-1] if "@" in db_url else db_url,
        "healthcare_loaded": bool(healthcare_status.get("available")),
    }


def _detect_frontend_dist(root_dir: Path, override_dist: Path | None = None) -> tuple[Path | None, dict[str, Any]]:
    """Detect built React production files in frontend/dist or frontend/build."""
    if override_dist is not None:
        index_file = override_dist / "index.html"
        if index_file.exists():
            return override_dist, {
                "available": True,
                "status": "serving_static",
                "dist_dir": str(override_dist),
            }
        return None, {
            "available": False,
            "status": "unavailable",
            "reason": f"index.html not found in {override_dist}",
        }

    frontend_dir = root_dir / "frontend"
    for candidate_name in ("dist", "build"):
        candidate = frontend_dir / candidate_name
        if (candidate / "index.html").exists():
            return candidate, {
                "available": True,
                "status": "serving_static",
                "dist_dir": str(candidate),
            }

    if (frontend_dir / "package.json").exists():
        return None, {
            "available": False,
            "status": "not_built",
            "reason": "frontend/package.json exists, but production build (frontend/dist/index.html) has not been generated.",
        }

    return None, {
        "available": False,
        "status": "unavailable",
        "reason": "No frontend/package.json or static build found in frontend/ (awaiting teammate implementation).",
    }


def create_unified_app(
    settings: DesktopAgentSettings | None = None,
    *,
    root_dir: Path = PROJECT_ROOT,
    clock: Callable[[], float] = time.monotonic,
    brightness_backend: BrightnessBackend | None = None,
    local_now_fn: Callable[[], Any] | None = None,
    sound_player: Callable[[], None] = play_gentle_chime,
    enable_session_monitor: bool = True,
    healthcare_transport: httpx.BaseTransport | None = None,
    ai_engine_module: Any | None = None,
    healthcare_module: Any | None = None,
    frontend_dist_dir: Path | None = None,
) -> FastAPI:
    """Create the unified single-server AURA FastAPI application on 127.0.0.1:8000."""
    runtime_settings = settings or load_unified_settings()
    engine = DesktopAutomationEngine(
        runtime_settings,
        clock=clock,
        brightness_backend=brightness_backend,
        local_now_fn=local_now_fn,
        sound_player=sound_player,
        enable_session_monitor=enable_session_monitor,
        healthcare_transport=healthcare_transport,
    )
    task_manager = ConversationalTaskManager(engine)
    engine.task_manager = task_manager

    startup_hooks: list[Callable[[], Any]] = []
    shutdown_hooks: list[Callable[[], Any]] = []

    loaded_hc_mod: Any | None = None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        for hook in startup_hooks:
            res = hook()
            if inspect.isawaitable(res):
                await res
        app.state.database_status = _check_database_connectivity(
            root_dir=root_dir,
            healthcare_status=app.state.modules_status["healthcare"],
            healthcare_override=loaded_hc_mod or healthcare_module,
        )
        logger.info("AURA unified modules: %s", app.state.modules_status)
        try:
            yield
        finally:
            engine.shutdown()
            for hook in shutdown_hooks:
                try:
                    res = hook()
                    if inspect.isawaitable(res):
                        await res
                except Exception as exc:
                    logger.warning("Shutdown hook error: %s", exc)

    application = FastAPI(
        title="AURA Unified Platform",
        description=(
            "Single-server FastAPI runtime for AURA (Adaptive Understanding and Responsive Assistant) "
            "combining Desktop Automation, AI Engine, Healthcare/SafeBridge, and static Frontend serving."
        ),
        version=SERVICE_VERSION,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=runtime_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    register_desktop_exception_handlers(application)

    # Mount Desktop Automation & Digital De-Escalation router at root (/api/desktop/*).
    application.include_router(create_desktop_router(engine, task_manager))

    # Discover and integrate optional teammate modules without duplicating implementations.
    ai_status, ai_start, ai_stop, loaded_ai_mod = _integrate_optional_module(
        package_name="ai_engine",
        default_prefix="/api/ai",
        application=application,
        engine=engine,
        task_manager=task_manager,
        root_dir=root_dir,
        override_module=ai_engine_module,
    )
    hc_status, hc_start, hc_stop, loaded_hc_mod = _integrate_optional_module(
        package_name="healthcare",
        default_prefix="/api/healthcare",
        application=application,
        engine=engine,
        task_manager=task_manager,
        root_dir=root_dir,
        override_module=healthcare_module,
    )
    if loaded_ai_mod is not None and loaded_hc_mod is not None:
        ai_hc_binder = getattr(loaded_ai_mod, "bind_healthcare_referral", None)
        hc_ref_fn = getattr(loaded_hc_mod, "handle_referral", None) or getattr(loaded_hc_mod, "safebridge_assess", None)
        if callable(ai_hc_binder) and callable(hc_ref_fn):
            ai_hc_binder(hc_ref_fn)
        ai_bridge_binder = getattr(loaded_ai_mod, "bind_healthcare_bridge", None)
        hc_bridge_getter = getattr(loaded_hc_mod, "get_ai_healthcare_bridge", None)
        if callable(ai_bridge_binder) and callable(hc_bridge_getter):
            ai_bridge_binder(hc_bridge_getter())
    startup_hooks.extend(ai_start)
    startup_hooks.extend(hc_start)
    shutdown_hooks.extend(ai_stop)
    shutdown_hooks.extend(hc_stop)

    dist_path, frontend_status = _detect_frontend_dist(root_dir, override_dist=frontend_dist_dir)

    modules_status: dict[str, Any] = {
        "desktop_agent": {
            "available": True,
            "status": "loaded",
            "mounted_prefix": "/api/desktop",
            "actions_count": len(engine.get_actions_catalog().actions),
        },
        "ai_engine": ai_status,
        "healthcare": hc_status,
        "frontend": frontend_status,
    }
    db_status = _check_database_connectivity(
        root_dir=root_dir,
        healthcare_status=hc_status,
        healthcare_override=loaded_hc_mod or healthcare_module,
    )

    application.state.engine = engine
    application.state.task_manager = task_manager
    application.state.settings = runtime_settings
    application.state.modules_status = modules_status
    application.state.database_status = db_status

    @application.get("/health", tags=["Health"])
    def health() -> dict[str, Any]:
        """Return unified platform health status preserving standard contract fields."""
        return {
            "status": "ok",
            "service": "aura_unified",
            "version": SERVICE_VERSION,
            "host": runtime_settings.host,
            "port": runtime_settings.port,
            "timestamp": format_utc(utc_now()),
            "modules": application.state.modules_status,
            "database": application.state.database_status,
        }

    @application.get("/api/system/modules", tags=["System & Module Compatibility"])
    def system_modules() -> dict[str, Any]:
        """Report availability and compatibility of all AURA modules in the unified server."""
        return {
            "service": "aura_unified",
            "version": SERVICE_VERSION,
            "url": f"http://{runtime_settings.host}:{runtime_settings.port}",
            "integration_mode": "unified_single_server",
            "relative_api_paths": {
                "health": "/health",
                "desktop": "/api/desktop",
                "ai_engine": "/api/ai",
                "healthcare": "/api/healthcare",
                "system_modules": "/api/system/modules",
            },
            "modules": application.state.modules_status,
            "database": application.state.database_status,
            "timestamp": format_utc(utc_now()),
        }

    if dist_path is not None:
        assets_dir = dist_path / "assets"
        if assets_dir.exists() and assets_dir.is_dir():
            application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        resolved_dist = dist_path.resolve()

        @application.get("/", include_in_schema=False)
        def serve_frontend_root() -> FileResponse:
            return FileResponse(str(resolved_dist / "index.html"))

        @application.get("/{full_path:path}", include_in_schema=False)
        def serve_frontend_spa(full_path: str) -> FileResponse:
            if full_path == "api" or full_path.startswith(("api/", "health", "docs", "redoc", "openapi.json")):
                raise HTTPException(status_code=404, detail="Endpoint not found")
            candidate = (resolved_dist / full_path).resolve()
            if candidate.is_relative_to(resolved_dist) and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(resolved_dist / "index.html"))
    else:

        @application.get("/", include_in_schema=False, response_model=None)
        def unified_landing_fallback(request: Request) -> JSONResponse | HTMLResponse:
            accept = request.headers.get("accept", "")
            if "application/json" in accept and "text/html" not in accept:
                return JSONResponse(
                    {
                        "service": "aura_unified",
                        "url": f"http://{runtime_settings.host}:{runtime_settings.port}",
                        "docs": "/docs",
                        "health": "/health",
                        "modules": application.state.modules_status,
                    }
                )
            rows = "".join(
                f"<li><strong>{name}</strong>: {info['status']}"
                + (f" — {info['reason']}" if info.get("reason") else "")
                + "</li>"
                for name, info in application.state.modules_status.items()
            )
            html = (
                "<!doctype html><html><head><meta charset='utf-8'>"
                "<title>AURA Unified Server</title>"
                "<style>body{font-family:system-ui,sans-serif;max-width:720px;margin:48px auto;padding:0 20px;line-height:1.5}"
                "code{background:#f3f4f6;padding:2px 6px;border-radius:4px}</style></head><body>"
                "<h1>AURA Unified Platform</h1>"
                "<p>Running on <code>http://127.0.0.1:8000</code>. "
                "Frontend static bundle (<code>frontend/dist/index.html</code>) is not present yet.</p>"
                f"<ul>{rows}</ul>"
                "<p><a href='/docs'>Open Swagger API Docs</a> | "
                "<a href='/api/system/modules'>Inspect Module Status JSON</a> | "
                "<a href='/health'>Health Check</a></p>"
                "</body></html>"
            )
            return HTMLResponse(content=html, status_code=200)

    return application


app = create_unified_app()


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)
