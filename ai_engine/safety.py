"""Safety guardrails, Tele-MANAS 14416 / 112 crisis rules, and LLM privacy sanitizer."""

from __future__ import annotations

import re
from typing import Any

from ai_engine.config import HELPLINE_EMERGENCY, HELPLINE_TELE_MANAS

_CRISIS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:kill(?:ing)? myself|end(?:ing)? my life|suicide|suicidal|want to die|better off dead|hurt(?:ing)? myself|harm(?:ing)? myself|self[- ]?harm|cut myself|overdose|no reason to live)\b", re.I),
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

# Private / desktop-sensitive keys that must NEVER be sent to any cloud LLM.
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

_SENSITIVE_PATIENT_CONTEXT_KEYS = frozenset(
    {
        "checkin",
        "symptom_notes",
        "screening",
        "screening_summary",
        "functional_difficulty",
        "sleep_hours",
        "mood_score",
        "patient_id",
        "patient_alias",
        "medical_history",
        "diagnosis",
        "medication",
        "intake_answers",
    }
)

_SENSITIVE_PATIENT_TEXT_RE = re.compile(
    r"\b(?:phq[- ]?9|gad[- ]?7|mood\s*score|diagnosis|diagnos(?:ed|is)|prescri(?:bed|ption)|antidepressant|ssri|medication|dosage|panic\s*attacks?|suicidal|self[- ]?harm|depressive\s*(?:disorder|episode)|psychiatrist|therapist\s+notes|medical\s*history|symptom\s*log)\b",
    re.I,
)

_PATH_LIKE_RE = re.compile(r"(?:[A-Za-z]:\\[^\s]+|/Users/[^\s]+|/home/[^\s]+|\.env\b)", re.I)


def contains_sensitive_patient_info(
    user_text: str,
    context: dict[str, Any] | None = None,
    *,
    has_recorded_clinical_data: bool = False,
) -> tuple[bool, list[str]]:
    """Detect whether turn/context includes sensitive patient health info requiring explicit cloud consent."""
    reasons: list[str] = []
    if context:
        for key in context:
            if str(key).lower() in _SENSITIVE_PATIENT_CONTEXT_KEYS:
                reasons.append(f"context:{key}")
    if _SENSITIVE_PATIENT_TEXT_RE.search(user_text or ""):
        reasons.append("health_disclosure_text")
    if has_recorded_clinical_data and any(
        w in (user_text or "").lower()
        for w in ("my score", "my screening", "my symptoms", "my check-in", "report", "summary", "doctor")
    ):
        reasons.append("recorded_patient_summary")
    return bool(reasons), reasons


def detect_explicit_crisis(text: str) -> bool:
    """Return True ONLY for explicit acute distress/self-harm disclosure (never from score totals alone)."""
    return any(pat.search(text) for pat in _CRISIS_PATTERNS)


def requests_diagnosis_or_medication(text: str) -> bool:
    """Return True if user asks AI to diagnose a disorder or prescribe/dose medication."""
    return bool(_DIAGNOSIS_OR_RX_REQUEST_RE.search(text))


def sanitize_context_for_llm(
    context: dict[str, Any] | None,
    *,
    allow_sensitive_patient_fields: bool = False,
) -> dict[str, Any]:
    """Strip unrelated private desktop files, credentials, and unconsented PHI before cloud calls."""
    if not context:
        return {}

    safe: dict[str, Any] = {}
    for key, value in context.items():
        lower_key = str(key).lower()
        if lower_key in _BLOCKED_CONTEXT_KEYS or any(
            bad in lower_key for bad in ("secret", "password", "token", "path", "screenshot", "phi")
        ):
            continue
        if not allow_sensitive_patient_fields and lower_key in _SENSITIVE_PATIENT_CONTEXT_KEYS:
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
