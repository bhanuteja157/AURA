"""Official google-genai SDK wrapper targeting gemini-4-hydrogen via Interactions API."""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from ai_engine.config import get_gemini_api_key, get_gemini_model
from ai_engine.personalization import VerbosityLevel, style_guidance_for_prompt
from ai_engine.safety import sanitize_context_for_llm, sanitize_user_text_for_llm
from ai_engine.schemas import DiscStyle, LanguageCode, StructuredGeminiTurn

logger = logging.getLogger("aura.ai_engine.gemini")

_LANG_NAMES: dict[LanguageCode, str] = {
    "en": "English",
    "kn": "Kannada",
    "te": "Telugu",
    "hi": "Hindi",
    "ta": "Tamil",
}


class GeminiClient:
    """Wrapper around google-genai Interactions API with fast timeout & clean local fallback."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        client_factory: Callable[[str], Any] | None = None,
        timeout_ms: int = 8000,
    ) -> None:
        self._explicit_api_key = api_key
        self._model = model or get_gemini_model()
        self._client_factory = client_factory
        self._timeout_ms = timeout_ms
        self.last_fallback_reason: str | None = None
        self.last_latency_ms: float | None = None

    @property
    def model(self) -> str:
        return self._model

    def is_configured(self) -> bool:
        return bool(self._explicit_api_key or get_gemini_api_key())

    def _get_client(self) -> Any | None:
        key = self._explicit_api_key if self._explicit_api_key is not None else get_gemini_api_key()
        if not key:
            return None
        if self._client_factory is not None:
            return self._client_factory(key)
        from google import genai
        from google.genai import types

        return genai.Client(
            api_key=key,
            http_options=types.HttpOptions(timeout=self._timeout_ms),
        )

    def build_system_instruction(
        self,
        *,
        language: LanguageCode,
        disc_style: DiscStyle,
        bace_barriers: list[str],
        available_desktop_actions: list[str],
        emotional_concerns: list[str] | None = None,
        practical_stressors: list[str] | None = None,
        verbosity: VerbosityLevel = "concise",
    ) -> str:
        lang_name = _LANG_NAMES.get(language, "English")
        tone = style_guidance_for_prompt(disc_style, verbosity=verbosity)
        barrier_text = ", ".join(bace_barriers) if bace_barriers else "none identified yet"
        emotion_text = ", ".join(emotional_concerns or []) or "none noted yet"
        stressor_text = ", ".join(practical_stressors or []) or "none noted yet"
        actions_text = ", ".join(available_desktop_actions)
        return (
            f"You are AURA, a warm, natural, voice-first mental health and study support companion. "
            f"Respond naturally in {lang_name} (understand mixed-language input naturally). {tone} "
            f"Keep spoken replies short, natural, and conversational without repeating previous questions. "
            f"Hard clinical safety rules: NEVER diagnose disorders, NEVER prescribe or dose medication, "
            f"NEVER judge clinical urgency solely from numeric scores. "
            f"Current emotional context: {emotion_text}. Practical stressors: {stressor_text}. "
            f"Accessibility barriers (BACE): {barrier_text}. "
            f"If one of these approved actions helps ({actions_text}), set recommended_desktop_action "
            f"so AURA asks explicit consent—never execute silently or claim an action already ran."
        )

    def verify_connectivity(self) -> dict[str, Any]:
        """Verify live Gemini connectivity only when API key is configured; never exposes keys."""
        if not self.is_configured():
            return {
                "configured": False,
                "live_connected": False,
                "model": self._model,
                "reason": "GEMINI_API_KEY is not configured in .env or environment.",
            }
        started = time.perf_counter()
        try:
            turn, interaction_id, ok = self.generate_turn(
                user_text="Respond concisely with a calming greeting.",
                language="en",
                disc_style="S",
                bace_barriers=[],
                available_desktop_actions=[],
                verbosity="concise",
            )
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            return {
                "configured": True,
                "live_connected": ok and turn is not None,
                "model": self._model,
                "interaction_id": interaction_id,
                "latency_ms": elapsed,
                "reason": None if ok else (self.last_fallback_reason or "fallback_triggered"),
            }
        except Exception as exc:
            return {
                "configured": True,
                "live_connected": False,
                "model": self._model,
                "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
                "reason": f"api_error:{type(exc).__name__}",
            }

    def generate_turn(
        self,
        *,
        user_text: str,
        language: LanguageCode,
        disc_style: DiscStyle,
        bace_barriers: list[str],
        available_desktop_actions: list[str],
        context: dict[str, Any] | None = None,
        previous_interaction_id: str | None = None,
        emotional_concerns: list[str] | None = None,
        practical_stressors: list[str] | None = None,
        verbosity: VerbosityLevel = "concise",
        recent_summary: str | None = None,
    ) -> tuple[StructuredGeminiTurn | None, str | None, bool]:
        """Generate structured Gemini turn; returns (turn, interaction_id, gemini_used)."""
        started = time.perf_counter()
        try:
            client = self._get_client()
        except Exception as exc:
            self.last_latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            self.last_fallback_reason = f"client_init_error:{type(exc).__name__}"
            logger.warning("Gemini client init failed (%s); falling back locally.", type(exc).__name__)
            return None, None, False

        if client is None:
            self.last_latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            self.last_fallback_reason = "no_api_key"
            return None, None, False

        safe_text = sanitize_user_text_for_llm(user_text)
        safe_ctx = sanitize_context_for_llm(context)
        if recent_summary and not previous_interaction_id:
            safe_ctx["prior_topic"] = sanitize_user_text_for_llm(recent_summary)[:160]
        prompt = safe_text if not safe_ctx else f"{safe_text}\n\n[Safe session context: {safe_ctx}]"
        sys_inst = self.build_system_instruction(
            language=language,
            disc_style=disc_style,
            bace_barriers=bace_barriers,
            available_desktop_actions=available_desktop_actions,
            emotional_concerns=emotional_concerns,
            practical_stressors=practical_stressors,
            verbosity=verbosity,
        )

        kwargs: dict[str, Any] = {
            "model": self._model,
            "input": prompt,
            "system_instruction": sys_inst,
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": StructuredGeminiTurn.model_json_schema(),
            },
            "store": True,
        }
        if previous_interaction_id:
            kwargs["previous_interaction_id"] = previous_interaction_id

        try:
            interaction = client.interactions.create(**kwargs)
            self.last_latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            output_text = getattr(interaction, "output_text", None)
            if not output_text:
                self.last_fallback_reason = "empty_gemini_output"
                return None, getattr(interaction, "id", None), False
            parsed = StructuredGeminiTurn.model_validate_json(output_text)
            self.last_fallback_reason = None
            return parsed, getattr(interaction, "id", None), True
        except Exception as exc:
            self.last_latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            self.last_fallback_reason = f"api_error_fallback:{type(exc).__name__}"
            logger.warning("Gemini API call fell back cleanly (%s): %s", type(exc).__name__, exc)
            return None, None, False
