"""Configuration for AURA AI Engine loaded from .env without transmitting private data."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent

# Load .env safely if present; never override explicit process environment variables.
load_dotenv(PROJECT_ROOT / ".env", override=False)

SERVICE_NAME = "ai_engine"
SERVICE_VERSION = "0.1.0"
DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
GEMINI_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
)
DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-lite-tts"
GEMINI_TTS_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash-lite-tts",
    "gemini-3.8-flash-tts",
)
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
OPENAI_FALLBACK_MODELS: tuple[str, ...] = (
    "gpt-4o-mini",
    "gpt-4.1-mini",
)

SUPPORTED_LANGUAGES: dict[str, str] = {
    "en": "English",
    "kn": "Kannada",
    "te": "Telugu",
    "hi": "Hindi",
    "ta": "Tamil",
}

HELPLINE_TELE_MANAS = "14416"
HELPLINE_TELE_MANAS_ALT = "1-800-891-4416"
HELPLINE_EMERGENCY = "112"

DEFAULT_BREAK_RECOMMEND_MINUTES = 35
MIN_BREAK_RECOMMEND_MINUTES = 30
MAX_BREAK_RECOMMEND_MINUTES = 45
DEFAULT_BREAK_DURATION_MINUTES = 5

NON_CLINICAL_BOUNDARY = (
    "AURA offers supportive guidance and optional non-diagnostic check-ins. "
    "It does not diagnose conditions, prescribe medication, or replace a licensed clinician."
)

_PLACEHOLDER_KEYS = frozenset(
    {
        "",
        "your_gemini_api_key_here",
        "changeme",
        "none",
        "null",
    }
)


def get_gemini_api_key() -> str | None:
    """Return configured GEMINI_API_KEY if set and non-placeholder."""
    raw = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if raw.lower() in _PLACEHOLDER_KEYS:
        return None
    return raw


def get_gemini_model() -> str:
    """Return configured Gemini model (defaults to gemini-4-hydrogen)."""
    configured = (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    legacy_prefixes = ("gemini-1.5", "gemini-2.0", "gemini-2.5")
    if not configured or configured.lower().startswith(legacy_prefixes):
        return DEFAULT_GEMINI_MODEL
    return configured


def get_openai_api_key() -> str | None:
    """Return configured OPENAI_API_KEY if set and non-placeholder."""
    raw = (os.getenv("OPENAI_API_KEY") or "").strip()
    if raw.lower() in _PLACEHOLDER_KEYS:
        return None
    return raw


def get_openai_model() -> str:
    """Return configured OpenAI fallback model (defaults to gpt-4o-mini)."""
    configured = (os.getenv("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL).strip()
    return configured or DEFAULT_OPENAI_MODEL
