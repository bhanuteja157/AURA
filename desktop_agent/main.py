"""AURA Desktop Agent FastAPI application.

Provides local-only desktop automation service scaffolding bound to 127.0.0.1:8001
with CORS restricted to the local frontend origin.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

SERVICE_NAME = "desktop_agent"
SERVICE_VERSION = "0.1.0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8001
DEFAULT_ALLOWED_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def _get_allowed_origins() -> list[str]:
    """Return non-wildcard local frontend origins for CORS."""
    raw = os.getenv("CORS_ALLOWED_ORIGINS", "")
    if not raw.strip():
        return list(DEFAULT_ALLOWED_ORIGINS)

    origins = [
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip() and origin.strip() != "*"
    ]
    return origins or list(DEFAULT_ALLOWED_ORIGINS)


def _get_host() -> str:
    """Return loopback host binding for the desktop agent."""
    configured = os.getenv("DESKTOP_AGENT_HOST", DEFAULT_HOST).strip()
    if configured not in ("127.0.0.1", "localhost"):
        return DEFAULT_HOST
    return configured


def _get_port() -> int:
    """Return configured TCP port for the desktop agent."""
    raw_port = os.getenv("DESKTOP_AGENT_PORT", str(DEFAULT_PORT)).strip()
    try:
        return int(raw_port)
    except ValueError:
        return DEFAULT_PORT


HOST = _get_host()
PORT = _get_port()
ALLOWED_ORIGINS = _get_allowed_origins()


class HealthResponse(BaseModel):
    """Health check response matching contracts/api-contract.md."""

    status: str
    service: str
    version: str
    host: str
    port: int
    timestamp: str


app = FastAPI(
    title="AURA Desktop Agent",
    description="Local desktop automation service for AURA",
    version=SERVICE_VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Return service health status and binding metadata."""
    return HealthResponse(
        status="ok",
        service=SERVICE_NAME,
        version=SERVICE_VERSION,
        host=HOST,
        port=PORT,
        timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)
