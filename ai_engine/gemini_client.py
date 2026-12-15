"""Official google-genai SDK wrapper targeting gemini-4-hydrogen via Interactions API."""

from __future__ import annotations

import logging
from typing import Any, Callable

from ai_engine.config import get_gemini_api_key, get_gemini_model
from ai_engine.personalization import style_guidance_for_prompt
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
    """Wrapper around google-genai Interactions API with clean fallback when offline."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        client_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self._explicit_api_key = api_key
        self._model = model or get_gemini_model()
        self._client_factory = client_factory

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

        return genai.Client(api_key=key)

    def build_system_instruction(
        self,
        *,
        language: LanguageCode,
        disc_style: DiscStyle,
        bace_barriers: list[str],
        available_desktop_actions: list[str],
    ) -> str:
        lang_name = _LANG_NAMES.get(language, "English")
        tone = style_guidance_for_prompt(disc_style)
        barrier_text = ", ".join(bace_barriers) if bace_barriers else "none identified yet"
        actions_text = ", ".join(available_desktop_actions)
        return (
            f"You are AURA, an empathetic, non-clinical mental health and study support companion. "
            f"Always respond in {lang_name}. {tone} "
            f"Hard safety rules: NEVER diagnose medical/psychiatric disorders, NEVER prescribe or recommend medication dosages, "
            f"and NEVER determine clinical urgency solely from numeric scores. "
            f"Ask at most ONE gentle question per turn so the user never feels overwhelmed. "
            f"Known access barriers (BACE): {barrier_text}. "
            f"If a desktop action helps (only from: {actions_text}), set recommended_desktop_action "
            f"so AURA can ask the patient for explicit consent—never claim an action has already run."
        )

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
    ) -> tuple[StructuredGeminiTurn | None, str | None, bool]:
        """Generate structured Gemini turn; returns (turn, interaction_id, gemini_used)."""
        client = self._get_client()
        if client is None:
            return None, None, False

        safe_text = sanitize_user_text_for_llm(user_text)
        safe_ctx = sanitize_context_for_llm(context)
        prompt = safe_text if not safe_ctx else f"{safe_text}\n\n[Safe session context: {safe_ctx}]"
        sys_inst = self.build_system_instruction(
            language=language,
            disc_style=disc_style,
            bace_barriers=bace_barriers,
            available_desktop_actions=available_desktop_actions,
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
            output_text = getattr(interaction, "output_text", None)
            if not output_text:
                return None, getattr(interaction, "id", None), False
            parsed = StructuredGeminiTurn.model_validate_json(output_text)
            return parsed, getattr(interaction, "id", None), True
        except Exception as exc:
            logger.warning("Gemini API call fell back to local mentoring: %s", exc)
            return None, None, False
