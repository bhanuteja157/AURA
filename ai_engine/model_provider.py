"""Model-provider abstraction for AURA 2.0 supporting Gemini (with 503/429 handling),
optional local Ollama inference, and honest rule-based fallback.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from ai_engine.config import get_gemini_api_key, get_gemini_model
from ai_engine.gemini_client import GeminiClient
from ai_engine.safety import contains_sensitive_patient_info
from ai_engine.schemas import DiscStyle, LanguageCode, StructuredGeminiTurn


@dataclass
class ModelTurnResult:
    """Normalized LLM/fallback turn outcome carrying strict provenance."""

    reply_text: str | None
    intent: str | None = None
    recommended_desktop_action: str | None = None
    recommended_target: str | None = None
    follow_up_question: str | None = None
    llm_used: bool = False
    provider_name: str = "rule_based_fallback"
    model: str = "rule_based"
    fallback_reason: str | None = None
    latency_ms: float | None = None
    retries_attempted: int = 0
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


def get_ollama_config() -> dict[str, Any]:
    """Read optional local Ollama configuration from environment variables."""
    base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "llama3.2").strip() or "llama3.2"
    enabled = os.getenv("OLLAMA_ENABLED", "false").strip().lower() in ("1", "true", "yes")
    return {"enabled": enabled, "base_url": base_url, "model": model}


class ModelProviderRouter:
    """Provider-agnostic router with Gemini 503 backoff retry, 429 quota detection, and optional Ollama."""

    def __init__(
        self,
        *,
        gemini_client: GeminiClient | None = None,
        max_503_retries: int = 1,
        retry_delay_seconds: float = 0.25,
    ) -> None:
        self.gemini = gemini_client or GeminiClient()
        self.max_503_retries = max(0, max_503_retries)
        self.retry_delay_seconds = retry_delay_seconds

    def status(self) -> dict[str, Any]:
        """Return non-secret provider availability metadata."""
        ollama_cfg = get_ollama_config()
        ollama_reachable = False
        if ollama_cfg["enabled"]:
            try:
                r = httpx.get(f"{ollama_cfg['base_url']}/api/tags", timeout=0.8)
                ollama_reachable = r.status_code == 200
            except Exception:
                ollama_reachable = False

        gemini_configured = bool(self.gemini.is_configured())
        openai_configured = bool(self.gemini.openai.is_configured())
        preferred = (
            "gemini"
            if gemini_configured
            else ("openai" if openai_configured else ("ollama" if ollama_reachable else "rule_based_fallback"))
        )
        return {
            "active_preferred": preferred,
            "gemini": {
                "configured": gemini_configured,
                "model": get_gemini_model(),
                "last_fallback_reason": self.gemini.last_fallback_reason,
                "last_latency_ms": self.gemini.last_latency_ms,
            },
            "openai": {
                "configured": openai_configured,
                "model": self.gemini.openai.model,
                "last_error": self.gemini.openai.last_error,
            },
            "ollama": {
                "enabled": ollama_cfg["enabled"],
                "reachable": ollama_reachable,
                "base_url": ollama_cfg["base_url"],
                "model": ollama_cfg["model"],
            },
        }

    def _invoke_gemini_compat(
        self,
        *,
        user_text: str,
        language: LanguageCode,
        disc_style: DiscStyle,
        barriers: list[str],
        actions: list[str],
        emotional_concerns: list[str] | None,
        practical_stressors: list[str] | None,
        verbosity: str,
        allow_sensitive_patient_fields: bool,
    ) -> tuple[StructuredGeminiTurn | None, str, str, bool]:
        """Support both patched generate_turn mocks and full Gemini/OpenAI fallback chain."""
        if "generate_turn" in self.gemini.__dict__:
            raw = self.gemini.generate_turn(
                user_text=user_text,
                language=language,
                disc_style=disc_style,
                bace_barriers=barriers,
                available_desktop_actions=actions,
                emotional_concerns=emotional_concerns,
                practical_stressors=practical_stressors,
                verbosity=verbosity,  # type: ignore[arg-type]
            )
            if isinstance(raw, tuple):
                turn = raw[0] if len(raw) >= 1 else None
                return turn, "gemini", self.gemini.model, False
            if isinstance(raw, StructuredGeminiTurn):
                return raw, "gemini", self.gemini.model, False
            return None, "rule_based_fallback", "rule_based", False

        outcome = self.gemini.generate_turn_with_fallback(
            user_text=user_text,
            language=language,
            disc_style=disc_style,
            bace_barriers=barriers,
            available_desktop_actions=actions,
            emotional_concerns=emotional_concerns,
            practical_stressors=practical_stressors,
            verbosity=verbosity,  # type: ignore[arg-type]
            allow_sensitive_patient_fields=allow_sensitive_patient_fields,
        )
        return outcome.turn, outcome.provider_used, outcome.model_used, outcome.openai_used

    def generate(
        self,
        *,
        user_text: str,
        language: LanguageCode = "en",
        disc_style: DiscStyle = "S",
        bace_barriers: list[str] | None = None,
        available_desktop_actions: list[str] | None = None,
        emotional_concerns: list[str] | None = None,
        practical_stressors: list[str] | None = None,
        verbosity: str = "concise",
        preferred_provider: str | None = None,
        timeout_seconds: float = 8.0,
        allow_sensitive_patient_fields: bool = False,
    ) -> ModelTurnResult:
        """Invoke configured LLM provider with 503 recovery, OpenAI fallback, & informed consent."""
        barriers = bace_barriers or []
        actions = available_desktop_actions or []
        provider_choice = (preferred_provider or os.getenv("AURA_LLM_PROVIDER", "auto")).strip().lower()

        has_phi, phi_reasons = contains_sensitive_patient_info(user_text)
        if has_phi and not allow_sensitive_patient_fields:
            return ModelTurnResult(
                reply_text=None,
                llm_used=False,
                provider_name="local_offline_consent_required",
                model="local_offline",
                fallback_reason=f"informed_consent_required:{','.join(phi_reasons)}",
            )

        if provider_choice in ("auto", "gemini", "openai") and (
            self.gemini.is_configured() or self.gemini.openai.is_configured()
        ):
            attempts = 0
            last_reason: str | None = None
            t0 = time.perf_counter()

            while attempts <= self.max_503_retries:
                structured, provider_used, used_model, _used_openai = self._invoke_gemini_compat(
                    user_text=user_text,
                    language=language,
                    disc_style=disc_style,
                    barriers=barriers,
                    actions=actions,
                    emotional_concerns=emotional_concerns,
                    practical_stressors=practical_stressors,
                    verbosity=verbosity,
                    allow_sensitive_patient_fields=allow_sensitive_patient_fields,
                )
                latency = round((time.perf_counter() - t0) * 1000.0, 2)
                if structured is not None:
                    return ModelTurnResult(
                        reply_text=structured.reply_text,
                        intent=structured.intent,
                        recommended_desktop_action=structured.recommended_desktop_action,
                        recommended_target=structured.recommended_target,
                        follow_up_question=structured.follow_up_question,
                        llm_used=True,
                        provider_name=provider_used,
                        model=used_model,
                        fallback_reason=self.gemini.last_fallback_reason,
                        latency_ms=latency,
                        retries_attempted=attempts,
                    )

                reason = self.gemini.last_fallback_reason or "gemini_unavailable"
                last_reason = reason
                if "429" in reason or "quota" in reason.lower() or "resource_exhausted" in reason.lower():
                    last_reason = "quota_exhausted"
                    break
                if "503" in reason or "unavailable" in reason.lower() or "timeout" in reason.lower():
                    if attempts < self.max_503_retries:
                        attempts += 1
                        time.sleep(self.retry_delay_seconds)
                        continue
                break

            return ModelTurnResult(
                reply_text=None,
                llm_used=False,
                provider_name="rule_based_fallback",
                model="rule_based",
                fallback_reason=last_reason or "gemini_fallback",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                retries_attempted=attempts,
            )

        ollama_cfg = get_ollama_config()
        if provider_choice == "ollama" or (provider_choice == "auto" and ollama_cfg["enabled"]):
            t0 = time.perf_counter()
            try:
                resp = httpx.post(
                    f"{ollama_cfg['base_url']}/api/generate",
                    json={
                        "model": ollama_cfg["model"],
                        "prompt": (
                            f"You are AURA, a concise, kind personal study and wellness companion. "
                            f"Never diagnose medical conditions. User message: {user_text}"
                        ),
                        "stream": False,
                    },
                    timeout=timeout_seconds,
                )
                latency = round((time.perf_counter() - t0) * 1000.0, 2)
                if resp.status_code == 200:
                    data = resp.json()
                    text = str(data.get("response") or "").strip()
                    if text:
                        return ModelTurnResult(
                            reply_text=text,
                            intent="support",
                            llm_used=True,
                            provider_name="ollama",
                            model=ollama_cfg["model"],
                            fallback_reason=None,
                            latency_ms=latency,
                        )
            except Exception as exc:
                return ModelTurnResult(
                    reply_text=None,
                    llm_used=False,
                    provider_name="rule_based_fallback",
                    model="rule_based",
                    fallback_reason=f"ollama_error:{type(exc).__name__}",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )

        reason = "no_api_key" if not self.gemini.is_configured() else "provider_unavailable"
        return ModelTurnResult(
            reply_text=None,
            llm_used=False,
            provider_name="rule_based_fallback",
            model="rule_based",
            fallback_reason=reason,
        )
