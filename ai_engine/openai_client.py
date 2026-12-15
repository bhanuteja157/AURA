"""OpenAI REST API fallback client with model discovery and structured JSON responses."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from ai_engine.config import (
    OPENAI_FALLBACK_MODELS,
    get_openai_api_key,
    get_openai_model,
)
from ai_engine.schemas import StructuredGeminiTurn

logger = logging.getLogger("aura.ai_engine.openai")


class OpenAIClient:
    """Lightweight OpenAI fallback provider over httpx with structured output validation."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 8.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._explicit_api_key = api_key
        self._model = model or get_openai_model()
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._transport = transport
        self.last_error: str | None = None
        self.last_latency_ms: float | None = None
        self.last_used_model: str | None = None

    @property
    def model(self) -> str:
        return self._model

    def _resolve_key(self) -> str | None:
        if self._explicit_api_key is not None:
            return self._explicit_api_key.strip() or None
        return get_openai_api_key()

    def is_configured(self) -> bool:
        return bool(self._resolve_key())

    def _build_http_client(self) -> httpx.Client:
        kwargs: dict[str, Any] = {"timeout": self._timeout_seconds}
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.Client(**kwargs)

    def discover_models(self) -> list[str]:
        """List available OpenAI chat models from /v1/models without logging secrets."""
        key = self._resolve_key()
        if not key:
            return []
        try:
            with self._build_http_client() as client:
                res = client.get(
                    f"{self._base_url}/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
            if res.status_code != 200:
                self.last_error = f"http_{res.status_code}"
                return []
            ids = sorted(item.get("id", "") for item in res.json().get("data", []))
            return [m for m in ids if any(p in m for p in ("gpt-", "o1", "o3", "o4"))]
        except Exception as exc:
            self.last_error = f"list_error:{type(exc).__name__}"
            return []

    def generate_turn(
        self,
        *,
        prompt: str,
        system_instruction: str,
        history_messages: list[dict[str, str]] | None = None,
    ) -> tuple[StructuredGeminiTurn | None, str | None, bool]:
        """Call OpenAI chat/completions cleanly; returns (parsed_turn, used_model, ok)."""
        started = time.perf_counter()
        key = self._resolve_key()
        if not key:
            self.last_error = "no_openai_api_key"
            self.last_latency_ms = 0.0
            return None, None, False

        candidates: list[str] = []
        for m in (self._model, *OPENAI_FALLBACK_MODELS):
            if m and m not in candidates:
                candidates.append(m)

        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    f"{system_instruction} "
                    "Respond ONLY with valid JSON containing keys: "
                    "reply_text, intent, recommended_desktop_action, recommended_target, follow_up_question."
                ),
            }
        ]
        for msg in (history_messages or [])[-4:]:
            role = "assistant" if msg.get("role") == "assistant" else "user"
            txt = str(msg.get("text") or "").strip()
            if txt:
                messages.append({"role": role, "content": txt[:350]})
        messages.append({"role": "user", "content": prompt})

        for candidate_model in candidates:
            try:
                with self._build_http_client() as client:
                    res = client.post(
                        f"{self._base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": candidate_model,
                            "messages": messages,
                            "response_format": {"type": "json_object"},
                            "max_tokens": 220,
                            "temperature": 0.4,
                        },
                    )
                self.last_latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
                if res.status_code == 200:
                    content = res.json()["choices"][0]["message"]["content"]
                    parsed = StructuredGeminiTurn.model_validate_json(content)
                    self.last_error = None
                    self.last_used_model = candidate_model
                    return parsed, candidate_model, True

                err_code = ""
                try:
                    err_code = str(res.json().get("error", {}).get("code") or res.status_code)
                except Exception:
                    err_code = str(res.status_code)
                self.last_error = f"http_{res.status_code}:{err_code}"
                logger.warning("OpenAI model %s failed (%s)", candidate_model, self.last_error)
                # Quota exhaustion / auth failure applies to entire OpenAI account; fail fast.
                if res.status_code in (401, 429):
                    break
            except Exception as exc:
                self.last_latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
                self.last_error = f"openai_error:{type(exc).__name__}"
                logger.warning("OpenAI fallback failed cleanly (%s): %s", type(exc).__name__, exc)

        return None, None, False

    def verify_connectivity(self) -> dict[str, Any]:
        """Verify live OpenAI connectivity & credit availability without exposing keys."""
        if not self.is_configured():
            return {
                "provider": "openai",
                "configured": False,
                "live_connected": False,
                "model": self._model,
                "discovered_models": [],
                "reason": "OPENAI_API_KEY is not configured.",
            }
        discovered = self.discover_models()
        turn, used_model, ok = self.generate_turn(
            prompt="Say a calm one-sentence greeting.",
            system_instruction="You are AURA, a gentle mental wellbeing assistant.",
        )
        return {
            "provider": "openai",
            "configured": True,
            "live_connected": ok and turn is not None,
            "model": used_model or self._model,
            "discovered_models_count": len(discovered),
            "sample_models": discovered[:8],
            "latency_ms": self.last_latency_ms,
            "reason": None if ok else self.last_error,
        }
