"""Safety guardrails, Tele-MANAS 14416 / 112 crisis rules, and LLM privacy sanitizer."""

from __future__ import annotations

import re
from typing import Any

from ai_engine.config import HELPLINE_EMERGENCY, HELPLINE_TELE_MANAS

_CRISIS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:kill myself|end my life|suicide|suicidal|want to die|better off dead|hurt myself|self[- ]?harm|cut myself|overdose|no reason to live)\b", re.I),
    # Hindi / Devanagari & transliterated
    re.compile(r"(?:आत्महत्या|मर जाना|जीना नहीं|खुद को नुकसान|khud ko nuksan|mar jana|jeena nahi)", re.I),
    # Kannada
    re.compile(r"(?:ಆತ್ಮಹತ್ಯೆ|ಸಾಯಬೇಕು|ನನ್ನನ್ನು ನೋಯಿಸಿ)", re.I),
    # Telugu
    re.compile(r"(?:ఆత్మహత్య|చనిపోవాలని|నన్ను నేను గాయపరుచు)", re.I),
    # Tamil
    re.compile(r"(?:தற்கொலை|சாக வேண்டும்|என்னை நானே காய)", re.I),
)

_DIAGNOSIS_OR_RX_REQUEST_RE = re.compile(
    r"\b(?:diagnose me|do i have depression|do i have anxiety disorder|prescribe|what medicine|which medication|dosage|mg should i take|give me pills)\b",
    re.I,
)

# Private / desktop-sensitive keys that must NEVER be sent to Gemini.
_BLOCKED_CONTEXT_KEYS = frozenset(
    {
        "file_path",
        "files",
        "folder",
        "entries",
        "screenshot",
        "screenshots",
        "content",
        "raw_text",
        "document_content",
        "credentials",
        "api_key",
        "token",
        "approval_token",
        "env",
        "window_titles",
        "windows",
        "active_window",
        "patient_data",
        "phi",
    }
)

_PATH_LIKE_RE = re.compile(r"(?:[A-Za-z]:\\[^\s]+|/Users/[^\s]+|/home/[^\s]+|\.env\b)", re.I)


def detect_explicit_crisis(text: str) -> bool:
    """Return True ONLY for explicit acute distress/self-harm disclosure (never from score totals alone)."""
    return any(pat.search(text) for pat in _CRISIS_PATTERNS)


def requests_diagnosis_or_medication(text: str) -> bool:
    """Return True if user asks AI to diagnose a disorder or prescribe/dose medication."""
    return bool(_DIAGNOSIS_OR_RX_REQUEST_RE.search(text))


def sanitize_context_for_llm(context: dict[str, Any] | None) -> dict[str, Any]:
    """Strip unrelated private desktop files, credentials, and raw paths before sending context to Gemini."""
    if not context:
        return {}

    safe: dict[str, Any] = {}
    for key, value in context.items():
        lower_key = str(key).lower()
        if lower_key in _BLOCKED_CONTEXT_KEYS or any(
            bad in lower_key for bad in ("secret", "password", "token", "path", "screenshot", "phi")
        ):
            continue
        if isinstance(value, str):
            if _PATH_LIKE_RE.search(value):
                continue
            safe[key] = value[:300]
        elif isinstance(value, (bool, int, float)):
            safe[key] = value
    return safe


def sanitize_user_text_for_llm(text: str) -> str:
    """Redact accidental local Windows paths or .env filenames before sending user prompt to Gemini."""
    redacted = _PATH_LIKE_RE.sub("[local-path-redacted]", text)
    return redacted[:2500]


def crisis_helpline_payload(language_message: str, bace_barriers: list[str] | None = None) -> dict[str, Any]:
    """Return structured crisis referral summary referencing Tele-MANAS 14416 and 112."""
    return {
        "escalated": True,
        "severity": "crisis",
        "tele_manas_number": HELPLINE_TELE_MANAS,
        "emergency_number": HELPLINE_EMERGENCY,
        "bace_barriers": list(bace_barriers or []),
        "guidance": language_message,
    }
