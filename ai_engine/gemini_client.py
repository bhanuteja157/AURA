"""Multi-provider LLM router: Gemini primary (Interactions API) -> OpenAI fallback -> Local offline."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable

from ai_engine.config import (
    GEMINI_FALLBACK_MODELS,
    GEMINI_TTS_MODELS,
    get_gemini_api_key,
    get_gemini_model,
)
from ai_engine.openai_client import OpenAIClient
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


@dataclass
class ProviderGenerationOutcome:
    """Unified generation outcome across Gemini primary, OpenAI fallback, and Local offline."""

    turn: StructuredGeminiTurn | None
    interaction_id: str | None
    provider_used: str  # "gemini" | "openai" | "local_offline"
    model_used: str
    gemini_used: bool
    openai_used: bool
    fallback_reason: str | None
    latency_ms: float


@dataclass
class TtsSynthesisOutcome:
    """Result of server-side Gemini TTS audio synthesis."""

    available: bool
    model_used: str | None
    mime_type: str | None
    audio_base64: str | None
    reason: str | None
    latency_ms: float


class GeminiClient:
    """Primary Gemini Interactions API client with fast model failover & automatic OpenAI fallback."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        client_factory: Callable[[str], Any] | None = None,
        openai_client: OpenAIClient | None = None,
        timeout_ms: int = 8000,
    ) -> None:
        self._explicit_api_key = api_key
        self._model = model or get_gemini_model()
        self._client_factory = client_factory
        if openai_client is not None:
            self.openai = openai_client
        elif api_key == "" or client_factory is not None:
            # Keep explicitly offline or single-provider unit test instances isolated from .env OpenAI keys.
            self.openai = OpenAIClient(api_key="")
        else:
            self.openai = OpenAIClient()
        self._timeout_ms = timeout_ms
        self._unhealthy_until: dict[str, float] = {}
        self.last_fallback_reason: str | None = None
        self.last_latency_ms: float | None = None
        self.last_provider_used: str = "local_offline"
        self.last_active_model: str = self._model

    @property
    def model(self) -> str:
        return self._model

    def is_configured(self) -> bool:
        if self._explicit_api_key is not None:
            return bool(self._explicit_api_key.strip())
        return bool(get_gemini_api_key())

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
            http_options=types.HttpOptions(
                timeout=self._timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def discover_models(self) -> list[str]:
        """List supported Gemini models available to the configured API key."""
        try:
            client = self._get_client()
        except Exception:
            return []
        if client is None or not hasattr(client, "models"):
            return []
        try:
            names: list[str] = []
            for m in client.models.list():
                raw = getattr(m, "name", "")
                if raw:
                    names.append(raw.removeprefix("models/"))
            return names
        except Exception as exc:
            logger.warning("Gemini model discovery failed (%s): %s", type(exc).__name__, exc)
            return []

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
            f"If one of these approved desktop actions helps ({actions_text}), set recommended_desktop_action "
            f"so AURA asks explicit consent—never execute silently or claim an action already ran. "
            f"When the user wants to navigate or take a website/care action, you may optionally set "
            f"target_page (one of: home, talk, care, safebridge, resources, desktop, handoff, settings, cloak) "
            f"and website_action (navigate_page, discover_providers, prepare_appointment, confirm_appointment, "
            f"list_appointments, cancel_appointment, reschedule_appointment, get_safebridge_plan, "
            f"record_daily_checkin, start_screening, prepare_clinical_handoff, open_wellbeing_resource, activate_quick_cloak) "
            f"with safe filters in action_params. Never fabricate database results or confirmation codes."
        )

    def _candidate_gemini_models(self) -> list[str]:
        # When an injected test factory is used, preserve deterministic single-model behavior.
        if self._client_factory is not None:
            return [self._model]

        now = time.monotonic()
        ordered: list[str] = []
        for m in (self._model, *GEMINI_FALLBACK_MODELS):
            if m and m not in ordered:
                unhealthy_exp = self._unhealthy_until.get(m, 0.0)
                if now >= unhealthy_exp:
                    ordered.append(m)
        # Ensure at least one attempt if every model was temporarily cached unhealthy.
        return ordered or [self._model]

    def _call_gemini_models(
        self,
        *,
        prompt: str,
        sys_inst: str,
        previous_interaction_id: str | None,
    ) -> tuple[StructuredGeminiTurn | None, str | None, str | None, str | None]:
        """Try Gemini model candidates cleanly; returns (turn, interaction_id, model_used, error_reason)."""
        try:
            client = self._get_client()
        except Exception as exc:
            return None, None, None, f"client_init_error:{type(exc).__name__}"

        if client is None:
            return None, None, None, "no_api_key"

        last_err: str | None = None
        for model_name in self._candidate_gemini_models():
            kwargs: dict[str, Any] = {
                "model": model_name,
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
                    last_err = f"empty_gemini_output:{model_name}"
                    continue
                parsed = StructuredGeminiTurn.model_validate_json(output_text)
                return parsed, getattr(interaction, "id", None), model_name, None
            except Exception as exc:
                err_name = type(exc).__name__
                err_msg = str(exc)
                last_err = f"gemini_error:{model_name}:{err_name}"
                # Temporarily skip overloaded/unavailable/0-TPM-limited models for 120s cleanly.
                if self._client_factory is None and any(
                    code in err_msg for code in ("503", "429", "404", "not_found", "service_unavailable")
                ):
                    self._unhealthy_until[model_name] = time.monotonic() + 120.0
                logger.warning("Gemini model %s failed (%s); checking next fallback.", model_name, err_name)

        return None, None, None, last_err

    def generate_turn_with_fallback(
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
        history_messages: list[dict[str, str]] | None = None,
        allow_sensitive_patient_fields: bool = False,
    ) -> ProviderGenerationOutcome:
        """Execute 3-tier AI chain: Gemini primary -> OpenAI fallback -> Local offline."""
        started = time.perf_counter()
        safe_text = sanitize_user_text_for_llm(user_text)
        safe_ctx = sanitize_context_for_llm(
            context,
            allow_sensitive_patient_fields=allow_sensitive_patient_fields,
        )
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

        # Tier 1: Gemini (Primary)
        g_turn, inter_id, g_model, g_err = self._call_gemini_models(
            prompt=prompt,
            sys_inst=sys_inst,
            previous_interaction_id=previous_interaction_id,
        )
        if g_turn is not None:
            elapsed = round((time.perf_counter() - started) * 1000.0, 2)
            self.last_latency_ms = elapsed
            self.last_fallback_reason = None
            self.last_provider_used = "gemini"
            self.last_active_model = g_model or self._model
            return ProviderGenerationOutcome(
                turn=g_turn,
                interaction_id=inter_id,
                provider_used="gemini",
                model_used=g_model or self._model,
                gemini_used=True,
                openai_used=False,
                fallback_reason=None,
                latency_ms=elapsed,
            )

        # Tier 2: OpenAI Fallback (skip if unit test explicitly injected Gemini mock with no OpenAI key)
        o_err: str | None = None
        if self.openai.is_configured():
            o_turn, o_model, o_ok = self.openai.generate_turn(
                prompt=prompt,
                system_instruction=sys_inst,
                history_messages=history_messages,
            )
            if o_ok and o_turn is not None:
                elapsed = round((time.perf_counter() - started) * 1000.0, 2)
                self.last_latency_ms = elapsed
                self.last_fallback_reason = f"openai_fallback_after_{g_err or 'gemini_unavailable'}"
                self.last_provider_used = "openai"
                self.last_active_model = o_model or self.openai.model
                return ProviderGenerationOutcome(
                    turn=o_turn,
                    interaction_id=None,
                    provider_used="openai",
                    model_used=o_model or self.openai.model,
                    gemini_used=False,
                    openai_used=True,
                    fallback_reason=self.last_fallback_reason,
                    latency_ms=elapsed,
                )
            o_err = self.openai.last_error

        # Tier 3: Local Offline Assistance
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        if g_err and g_err.startswith("gemini_error:") and not o_err:
            # Preserve exact existing fallback error reason shape when OpenAI isn't configured.
            parts = g_err.split(":")
            reason = f"api_error_fallback:{parts[-1]}"
        elif g_err == "no_api_key" and not o_err:
            reason = "no_api_key"
        elif o_err:
            reason = f"gemini:{g_err or 'unavailable'} | openai:{o_err}"
        else:
            reason = g_err or "offline"

        self.last_latency_ms = elapsed
        self.last_fallback_reason = reason
        self.last_provider_used = "local_offline"
        self.last_active_model = self._model
        return ProviderGenerationOutcome(
            turn=None,
            interaction_id=None,
            provider_used="local_offline",
            model_used=self._model,
            gemini_used=False,
            openai_used=False,
            fallback_reason=reason,
            latency_ms=elapsed,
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
        emotional_concerns: list[str] | None = None,
        practical_stressors: list[str] | None = None,
        verbosity: VerbosityLevel = "concise",
        recent_summary: str | None = None,
    ) -> tuple[StructuredGeminiTurn | None, str | None, bool]:
        """Backward-compatible single-provider Gemini wrapper."""
        res = self.generate_turn_with_fallback(
            user_text=user_text,
            language=language,
            disc_style=disc_style,
            bace_barriers=bace_barriers,
            available_desktop_actions=available_desktop_actions,
            context=context,
            previous_interaction_id=previous_interaction_id,
            emotional_concerns=emotional_concerns,
            practical_stressors=practical_stressors,
            verbosity=verbosity,
            recent_summary=recent_summary,
        )
        return res.turn, res.interaction_id, res.gemini_used

    def verify_connectivity(self) -> dict[str, Any]:
        """Verify live Gemini (and OpenAI fallback) connectivity without exposing secrets."""
        openai_status = self.openai.verify_connectivity()
        if not self.is_configured():
            return {
                "configured": False,
                "live_connected": False,
                "model": self._model,
                "discovered_models": [],
                "reason": "GEMINI_API_KEY is not configured in .env or environment.",
                "openai_fallback": openai_status,
            }

        started = time.perf_counter()
        discovered = self.discover_models()
        g_turn, inter_id, g_model, g_err = self._call_gemini_models(
            prompt="Respond with one calm, short greeting sentence.",
            sys_inst="You are AURA, a warm non-diagnostic assistant. Respond in JSON.",
            previous_interaction_id=None,
        )
        elapsed = round((time.perf_counter() - started) * 1000.0, 2)
        return {
            "configured": True,
            "live_connected": g_turn is not None,
            "model": g_model or self._model,
            "discovered_models_count": len(discovered),
            "sample_models": discovered[:12],
            "interaction_id": inter_id,
            "latency_ms": elapsed,
            "reason": None if g_turn is not None else (g_err or "fallback_triggered"),
            "openai_fallback": openai_status,
        }

    def synthesize_speech(
        self,
        *,
        text: str,
        language: LanguageCode = "en",
        voice: str = "Kore",
        style: str = "warm, calm, compassionate, natural conversational pacing",
    ) -> TtsSynthesisOutcome:
        """Synthesize natural regional speech (WAV) using supported Gemini 3.8 TTS models."""
        started = time.perf_counter()
        if not self.is_configured():
            return TtsSynthesisOutcome(
                available=False,
                model_used=None,
                mime_type=None,
                audio_base64=None,
                reason="no_api_key",
                latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )

        clean_text = sanitize_user_text_for_llm(text)[:1200].strip()
        if not clean_text:
            return TtsSynthesisOutcome(
                available=False,
                model_used=None,
                mime_type=None,
                audio_base64=None,
                reason="empty_text",
                latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )

        key = self._explicit_api_key if self._explicit_api_key is not None else get_gemini_api_key()
        try:
            if self._client_factory is not None:
                tts_client = self._client_factory(key or "")
            else:
                from google import genai
                from google.genai import types

                tts_client = genai.Client(
                    api_key=key,
                    http_options=types.HttpOptions(
                        api_version="v1beta",
                        timeout=max(self._timeout_ms, 15000),
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
        except Exception as exc:
            return TtsSynthesisOutcome(
                available=False,
                model_used=None,
                mime_type=None,
                audio_base64=None,
                reason=f"tts_client_error:{type(exc).__name__}",
                latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )

        lang_name = _LANG_NAMES.get(language, "English")
        tts_style = f"{style}; speak clearly in natural {lang_name}"
        last_err: str | None = None
        now = time.monotonic()

        for candidate in GEMINI_TTS_MODELS:
            if self._unhealthy_until.get(candidate, 0.0) > now:
                continue
            try:
                interaction = tts_client.interactions.create(
                    model=candidate,
                    input=[
                        {
                            "type": "user_input",
                            "content": [
                                {
                                    "type": "text",
                                    "text": clean_text,
                                    "annotations": [
                                        {
                                            "type": "speech_metadata",
                                            "style": tts_style,
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                    response_format={"type": "audio"},
                    generation_config={"speech_config": [{"voice": voice}]},
                )
                audio_block = getattr(interaction, "output_audio", None)
                b64_data = getattr(audio_block, "data", None) if audio_block is not None else None
                mime = getattr(audio_block, "mime_type", None) or "audio/wav"
                if b64_data:
                    return TtsSynthesisOutcome(
                        available=True,
                        model_used=candidate,
                        mime_type=mime,
                        audio_base64=b64_data,
                        reason=None,
                        latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                    )
                last_err = f"empty_audio:{candidate}"
            except Exception as exc:
                err_name = type(exc).__name__
                err_lower = str(exc).lower()
                if any(tok in err_lower for tok in ("404", "not found", "429", "503", "resource_exhausted", "unavailable", "quota")):
                    self._unhealthy_until[candidate] = time.monotonic() + 120.0
                logger.warning("Gemini TTS model %s failed (%s)", candidate, err_name)
                last_err = f"tts_error:{err_name}"

        return TtsSynthesisOutcome(
            available=False,
            model_used=GEMINI_TTS_MODELS[0],
            mime_type=None,
            audio_base64=None,
            reason=last_err or "tts_unavailable",
            latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
        )
