"""Pydantic schemas for AURA AI Engine compatible with contracts/api-contract.md."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


LanguageCode = Literal["en", "kn", "te", "hi", "ta"]
DiscStyle = Literal["D", "I", "S", "C"]
RiskLevel = Literal["low", "moderate", "urgent", "crisis"]
AllowedPageId = Literal[
    "home",
    "talk",
    "care",
    "safebridge",
    "resources",
    "desktop",
    "handoff",
    "settings",
    "cloak",
]
AllowedWebsiteActionName = Literal[
    "navigate_page",
    "discover_providers",
    "prepare_appointment",
    "confirm_appointment",
    "list_appointments",
    "cancel_appointment",
    "reschedule_appointment",
    "get_safebridge_plan",
    "record_daily_checkin",
    "start_screening",
    "prepare_clinical_handoff",
    "open_wellbeing_resource",
    "activate_quick_cloak",
]


class WebsiteUiAction(BaseModel):
    """Validated structured UI / website action emitted to the frontend."""

    action: AllowedWebsiteActionName
    target_page: AllowedPageId | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    status: Literal["executed", "proposed", "awaiting_confirmation", "failed", "blocked"] = "executed"
    message: str = ""
    data: dict[str, Any] | None = None


class PendingConfirmationSummary(BaseModel):
    """Explicit confirmation payload for sensitive healthcare or desktop changes."""

    kind: Literal[
        "confirm_appointment",
        "cancel_appointment",
        "reschedule_appointment",
        "clinical_handoff",
        "desktop_task",
    ]
    title: str
    summary: str
    confirm_prompt: str
    target_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ScreeningProgress(BaseModel):
    """State of optional PHQ-9 / GAD-7 conversational screening."""

    instrument: Literal["phq9", "gad7"]
    active: bool = False
    completed: bool = False
    current_index: int = 0
    total_questions: int
    current_question: str | None = None
    answers: list[int] = Field(default_factory=list)
    total_score: int | None = None
    max_score: int
    severity_band: str | None = None
    non_diagnostic_note: str = (
        "Self-reflection score only; not a clinical diagnosis or standalone urgency decision."
    )


class DesktopTaskSummary(BaseModel):
    """Structured desktop proposal/outcome metadata created through Desktop Agent."""

    task_id: str | None = None
    proposal_id: str | None = None
    approval_id: str | None = None
    approval_token: str | None = None
    state: str | None = None
    requires_approval: bool = True
    human_summary: str | None = None
    voice_prompt: str | None = None
    actions: list[dict[str, Any]] = Field(default_factory=list)


class SafeBridgeReferralPayload(BaseModel):
    """Sanitized referral/escalation summary for Tarun's healthcare module or Tele-MANAS."""

    escalated: bool = False
    severity: Literal["low", "moderate", "urgent", "crisis"] = "low"
    tele_manas_number: str = "14416"
    emergency_number: str = "112"
    healthcare_module_available: bool = False
    referral_status: str = "standby"
    bace_barriers: list[str] = Field(default_factory=list)
    guidance: str = ""
    desktop_interrupted: bool = False


class RespondRequest(BaseModel):
    """Core AI Engine chat/voice turn request (preserves contracts/api-contract.md)."""

    session_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional anonymous session ID; generated automatically if omitted.",
    )
    user_text: str = Field(min_length=1, max_length=4000)
    language: str | None = Field(
        default=None,
        description="Optional BCP-47 language code: en, kn, te, hi, ta (auto-detected if omitted).",
    )
    context: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional safe turn metadata (e.g., waiting_room_mode, mode, active_minutes).",
    )
    cloud_consent: bool | None = Field(
        default=None,
        description="Optional explicit informed consent override for transmitting sensitive health context to cloud AI.",
    )


class RespondResponse(BaseModel):
    """Core AI Engine response preserving original fields and extending additively."""

    session_id: str
    anonymous_mode: bool = True
    reply_text: str
    voice_text: str
    language: LanguageCode
    intent: str
    risk_level: RiskLevel = "low"
    suggested_actions: list[dict[str, Any]] = Field(default_factory=list)
    next_question: str | None = None
    disc_style: DiscStyle = "S"
    bace_barriers: list[str] = Field(default_factory=list)
    detected_intents: list[str] = Field(default_factory=list)
    emotional_concerns: list[str] = Field(default_factory=list)
    practical_stressors: list[str] = Field(default_factory=list)
    personalized_activity: str | None = None
    clarification_needed: bool = False
    screening: ScreeningProgress | None = None
    desktop_task: DesktopTaskSummary | None = None
    session_timer: dict[str, Any] | None = None
    safebridge: SafeBridgeReferralPayload | None = None
    healthcare_data: dict[str, Any] | None = None
    navigation_target: AllowedPageId | None = None
    ui_actions: list[WebsiteUiAction] = Field(default_factory=list)
    action_results: list[dict[str, Any]] = Field(default_factory=list)
    pending_confirmation: PendingConfirmationSummary | None = None
    gemini_used: bool = False
    openai_used: bool = False
    provider_used: str = "local_offline"
    cloud_consent_granted: bool = False
    cloud_consent_required: bool = False
    fallback_reason: str | None = None
    latency_ms: float | None = None
    model: str = "gemini-4-hydrogen"
    timestamp: str


class CloudConsentRequest(BaseModel):
    """Explicit informed consent update for cloud AI transmission of sensitive patient context."""

    session_id: str = Field(min_length=1, max_length=128)
    cloud_ai_consent: bool


class CloudConsentResponse(BaseModel):
    """Recorded informed consent state returned to client."""

    session_id: str
    cloud_ai_consent: bool
    recorded_at: str
    message: str


class ScreeningStartRequest(BaseModel):
    """Request to start optional PHQ-9 or GAD-7 one-question-at-a-time screening."""

    session_id: str | None = Field(default=None, max_length=128)
    instrument: Literal["phq9", "gad7"] = "phq9"
    language: LanguageCode = "en"


class ScreeningAnswerRequest(BaseModel):
    """Submit a conversational answer (0-3 or natural phrase) to the active screening item."""

    session_id: str = Field(min_length=1, max_length=128)
    answer: str = Field(min_length=1, max_length=300)
    language: LanguageCode | None = None


class WaitMentoringRequest(BaseModel):
    """Adaptive SafeBridge mentoring request during hospital waiting period."""

    session_id: str | None = Field(default=None, max_length=128)
    minutes_waiting: int = Field(default=5, ge=0, le=300)
    user_text: str | None = Field(default=None, max_length=2000)
    language: LanguageCode | None = None
    appointment_label: str | None = Field(default=None, max_length=160)


class WaitMentoringResponse(BaseModel):
    """Adaptive SafeBridge hospital waiting-room mentoring step."""

    session_id: str
    stage: Literal[
        "arrival_check_in",
        "calming_breath",
        "barrier_support",
        "doctor_prep",
        "handoff_ready",
    ]
    minutes_waiting: int
    language: LanguageCode
    reply_text: str
    voice_text: str
    next_question: str | None = None
    bace_barriers: list[str] = Field(default_factory=list)
    doctor_prep_prompts: list[str] = Field(default_factory=list)
    safebridge: SafeBridgeReferralPayload
    healthcare_data: dict[str, Any] | None = None
    timestamp: str


class ReferralRequest(BaseModel):
    """Request to share sanitized context with Tarun's healthcare module or provide helpline links."""

    session_id: str = Field(min_length=1, max_length=128)
    language: LanguageCode | None = None
    consent_to_share_summary: bool = False
    reason: str = Field(default="Patient requested healthcare referral support.", max_length=400)


class ReferralResponse(BaseModel):
    """Healthcare referral & Tele-MANAS guidance response."""

    session_id: str
    healthcare_module_available: bool
    referral_status: str
    tele_manas_number: str = "14416"
    emergency_number: str = "112"
    bace_barriers: list[str] = Field(default_factory=list)
    summary_shared: bool = False
    guidance: str
    voice_text: str
    healthcare_response: dict[str, Any] | None = None
    timestamp: str


class StructuredGeminiTurn(BaseModel):
    """Structured JSON schema requested from Gemini 4 Hydrogen."""

    reply_text: str = Field(description="Warm, empathetic, non-diagnostic reply in the user's language.")
    intent: str = Field(description="Primary intent such as support, stress_guidance, sleep_guidance, study_offload, calm_workspace, night_winddown, timer_control, waiting_mentoring, referral.")
    recommended_desktop_action: str | None = Field(
        default=None,
        description="Optional single action_type from the 18 safe desktop actions, or null.",
    )
    recommended_target: str | None = Field(
        default=None,
        description="Optional target argument for the recommended desktop action.",
    )
    follow_up_question: str | None = Field(
        default=None,
        description="At most ONE gentle open question to gather context if helpful.",
    )
    target_page: str | None = Field(
        default=None,
        description="Optional validated page ID: home, talk, care, safebridge, resources, desktop, handoff, settings, cloak, or null.",
    )
    website_action: str | None = Field(
        default=None,
        description="Optional allowed website action (navigate_page, discover_providers, prepare_appointment, confirm_appointment, list_appointments, cancel_appointment, reschedule_appointment, get_safebridge_plan, record_daily_checkin, start_screening, prepare_clinical_handoff, open_wellbeing_resource, activate_quick_cloak) or null.",
    )
    action_params: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional validated filters such as category, city, max_fee, mode, language, provider_name, preferred_date.",
    )


class TtsRequest(BaseModel):
    """Request for consent-gated server-side Gemini text-to-speech synthesis."""

    session_id: str | None = Field(default=None, max_length=128)
    text: str = Field(min_length=1, max_length=1500)
    language: LanguageCode = "en"
    cloud_consent: bool | None = None
    voice: str = Field(default="Kore", max_length=64)
    style: str = Field(
        default="warm, calm, compassionate, natural conversational pacing",
        max_length=160,
    )


class TtsResponse(BaseModel):
    """Result of consent-gated Gemini TTS audio synthesis."""

    available: bool
    session_id: str
    language: LanguageCode
    provider: str = "local_only"  # "gemini_tts" | "local_only"
    model: str | None = None
    mime_type: str | None = None
    audio_base64: str | None = None
    consent_required: bool = False
    consent_granted: bool = False
    reason: str | None = None
    latency_ms: float | None = None
    timestamp: str
