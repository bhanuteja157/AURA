"""Tests for the AURA Desktop Agent health endpoint and security configuration."""

from __future__ import annotations

import asyncio
import json

from desktop_agent.main import ALLOWED_ORIGINS, HOST, PORT, app


async def _asgi_request(
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (k.lower().encode("latin-1"), v.encode("latin-1"))
            for k, v in (headers or {}).items()
        ],
        "client": ("127.0.0.1", 50000),
        "server": (HOST, PORT),
    }

    sent = False

    async def receive() -> dict[str, object]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    status_code = 0
    response_headers: dict[str, str] = {}
    body_chunks: list[bytes] = []

    async def send(message: dict[str, object]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])  # type: ignore[arg-type]
            for name, value in message.get("headers", []):  # type: ignore[attr-defined]
                response_headers[name.decode("latin-1").lower()] = value.decode("latin-1")
        elif message["type"] == "http.response.body":
            body_chunks.append(message.get("body", b""))  # type: ignore[arg-type]

    await app(scope, receive, send)
    return status_code, response_headers, b"".join(body_chunks)


def test_default_binding_and_cors_origins() -> None:
    assert HOST == "127.0.0.1"
    assert PORT == 8001
    assert "*" not in ALLOWED_ORIGINS
    assert "http://localhost:5173" in ALLOWED_ORIGINS
    assert "http://127.0.0.1:5173" in ALLOWED_ORIGINS


def test_health_endpoint_returns_ok() -> None:
    status, headers, body = asyncio.run(_asgi_request("GET", "/health"))
    assert status == 200
    assert headers.get("content-type", "").startswith("application/json")
    payload = json.loads(body.decode("utf-8"))
    assert payload["status"] == "ok"
    assert payload["service"] == "desktop_agent"
    assert payload["host"] == "127.0.0.1"
    assert payload["port"] == 8001
    assert payload["version"] == "0.1.0"
    assert payload["timestamp"].endswith("Z")


def test_cors_allows_local_frontend_and_rejects_external_origin() -> None:
    status_ok, headers_ok, _ = asyncio.run(
        _asgi_request(
            "GET",
            "/health",
            headers={"Origin": "http://localhost:5173"},
        )
    )
    assert status_ok == 200
    assert headers_ok.get("access-control-allow-origin") == "http://localhost:5173"

    status_ext, headers_ext, _ = asyncio.run(
        _asgi_request(
            "GET",
            "/health",
            headers={"Origin": "https://evil.example.com"},
        )
    )
    assert status_ext == 200
    assert "access-control-allow-origin" not in headers_ext
