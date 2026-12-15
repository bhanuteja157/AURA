"""AURA Desktop Agent standalone FastAPI entrypoint (routes shared via router.py)."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from desktop_agent.config import (
    SERVICE_NAME,
    SERVICE_VERSION,
    DesktopAgentSettings,
    get_allowed_origins,
    get_host,
    get_port,
    load_settings,
)
from desktop_agent.executor import DesktopAutomationEngine
from desktop_agent.night_winddown import BrightnessBackend
from desktop_agent.router import create_desktop_router, register_desktop_exception_handlers
from desktop_agent.safety import format_utc, utc_now
from desktop_agent.schemas import HealthResponse
from desktop_agent.session_manager import play_gentle_chime
from desktop_agent.task_mode import ConversationalTaskManager

HOST = get_host()
PORT = get_port()
ALLOWED_ORIGINS = get_allowed_origins()


def create_app(
    settings: DesktopAgentSettings | None = None,
    *,
    clock: Callable[[], float] = time.monotonic,
    brightness_backend: BrightnessBackend | None = None,
    local_now_fn: Callable[[], Any] | None = None,
    sound_player: Callable[[], None] = play_gentle_chime,
    enable_session_monitor: bool = True,
    healthcare_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    """Create and configure the standalone Desktop Agent FastAPI application."""
    runtime_settings = settings or load_settings()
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

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.shutdown()

    application = FastAPI(
        title="AURA Desktop Agent",
        description=(
            "Local Windows desktop automation, digital de-escalation, session timer, "
            "and conversational task service for AURA. Sensitive actions require explicit "
            "single-use 120-second user approval."
        ),
        version=SERVICE_VERSION,
        lifespan=lifespan,
    )
    application.state.engine = engine
    application.state.task_manager = task_manager
    application.state.settings = runtime_settings

    application.add_middleware(
        CORSMiddleware,
        allow_origins=runtime_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    register_desktop_exception_handlers(application)

    @application.get("/health", response_model=HealthResponse, tags=["Health"])
    def health() -> HealthResponse:
        """Return service health status and binding metadata."""
        return HealthResponse(
            status="ok",
            service=SERVICE_NAME,
            version=SERVICE_VERSION,
            host=runtime_settings.host,
            port=runtime_settings.port,
            timestamp=format_utc(utc_now()),
        )

    application.include_router(create_desktop_router(engine, task_manager))
    return application


app = create_app()


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)
