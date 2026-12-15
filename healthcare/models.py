"""Pydantic schemas for AURA Healthcare Backend matching contracts/api-contract.md."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

TaskState = Literal[
    "proposed",
    "accepted",
    "completed",
    "declined",
    "skipped",
    "rescheduled",
]

ActivityType = Literal[
    "daily_checkin",
    "bedtime_routine",
    "grounding_activity",
    "appointment_reminder",
    "session_break_resume",
]


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    error: ErrorDetail
    request_id: str
    timestamp: str


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    host: str
    port: int
    timestamp: str


class ProviderItem(BaseModel):
    provider_id: str
    name: str
    category: Literal["government_hospital", "private_hospital", "medical_college", "ngo"]
    city: str
    address: str
    fee_inr: int
    fee_tier: str
    next_available_days: int
    available_slots: list[str]
    consultation_modes: list[str]
    languages: list[str]
    specialties: list[str]
    emergency_capable: bool
    accepting_new_patients: bool
    is_simulated: bool = True
    simulated_disclaimer: str


class ProvidersResponse(BaseModel):
    count: int
    filters_applied: dict[str, Any]
    is_simulated: bool = True
    disclaimer: str
    providers: list[ProviderItem]


class AppointmentCreateRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    patient_id: str = Field(default="anonymous_local", min_length=1)
    provider_id: str = Field(..., min_length=1)
    consultation_mode: Literal["in_person", "telehealth", "hybrid"] = "in_person"
    preferred_date: str | None = None
    budget_max_inr: int | None = Field(default=None, ge=0)
    symptoms_summary: str = Field(default="", max_length=2000)
    difficulty_trend: Literal["improving", "stable", "worsening"] = "stable"
    language: str = Field(default="en", min_length=2, max_length=16)


class AppointmentUpdateRequest(BaseModel):
    session_id: str | None = Field(default=None, min_length=1)
    difficulty_trend: Literal["improving", "stable", "worsening"] | None = None
    symptoms_summary: str | None = Field(default=None, max_length=2000)
    budget_max_inr: int | None = Field(default=None, ge=0)
    scheduled_date: str | None = None
    consultation_mode: Literal["in_person", "telehealth", "hybrid"] | None = None
    provider_id: str | None = None
    cancellation_reason: str | None = Field(default=None, max_length=300)
    status: Literal["simulated_confirmed", "rescheduled", "cancelled", "escalated"] | None = None


class AppointmentCancelRequest(BaseModel):
    session_id: str | None = Field(default=None, min_length=1)
    confirmed: bool = False
    reason: str = Field(default="", max_length=300)


class AppointmentRescheduleRequest(BaseModel):
    session_id: str | None = Field(default=None, min_length=1)
    scheduled_date: str | None = None
    consultation_mode: Literal["in_person", "telehealth", "hybrid"] | None = None
    provider_id: str | None = None
    confirmed: bool = False


class AppointmentResponse(BaseModel):
    appointment_id: str
    confirmation_code: str
    session_id: str
    patient_id: str
    provider: ProviderItem
    consultation_mode: str
    scheduled_date: str
    waiting_period_days: int
    status: str
    difficulty_trend: str
    is_simulated: bool = True
    booking_disclaimer: str
    safebridge_plan_id: str | None = None
    alternative_affordable_care: list[ProviderItem] = Field(default_factory=list)
    escalation_required: bool = False
    helpline_resources: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str


class SafeBridgeAssessRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    language: str = Field(default="en", min_length=2, max_length=16)
    functional_difficulty: int | None = Field(default=None, ge=1, le=10)
    difficulty_trend: Literal["improving", "stable", "worsening"] | None = None


class SafeBridgeAssessResponse(BaseModel):
    escalate: bool
    severity: Literal["low", "moderate", "high", "critical"]
    guidance: str
    helpline_resources: list[dict[str, Any]] = Field(default_factory=list)
    urgency_basis: list[str] = Field(default_factory=list)
    clinical_safety_note: str


class SafeBridgePlanRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    patient_id: str = Field(default="anonymous_local", min_length=1)
    waiting_days: int = Field(..., ge=1, le=90)
    appointment_id: str | None = None
    difficulty_trend: Literal["improving", "stable", "worsening"] = "stable"
    primary_concerns: list[str] = Field(default_factory=list)
    language: str = Field(default="en", min_length=2, max_length=16)
    preferred_pace: Literal["gentle", "balanced", "structured"] = "balanced"


class SafeBridgeAdaptRequest(BaseModel):
    waiting_days: int | None = Field(default=None, ge=1, le=90)
    mood_score: int | None = Field(default=None, ge=1, le=10)
    sleep_hours: float | None = Field(default=None, ge=0.0, le=24.0)
    functional_difficulty: int | None = Field(default=None, ge=1, le=10)
    difficulty_trend: Literal["improving", "stable", "worsening"] = "stable"
    primary_concerns: list[str] = Field(default_factory=list)


class InternalActivityItem(BaseModel):
    activity_id: str
    day_index: int
    phase: str
    activity_type: ActivityType
    title: str
    focus_theme: str
    conversational_prompt: str
    micro_routine_suggestion: str
    sleep_or_grounding_cue: str
    reminder_time: str
    state: TaskState = "proposed"
    rescheduled_to: str | None = None
    ai_delivery_mode: Literal["voice_or_text_natural_weave"] = "voice_or_text_natural_weave"


class SafeBridgePlanResponse(BaseModel):
    plan_id: str
    session_id: str
    patient_id: str
    waiting_days: int
    cadence_label: str
    preferred_pace: Literal["gentle", "balanced", "structured"] = "balanced"
    difficulty_trend: Literal["improving", "stable", "worsening"] = "stable"
    patient_facing_checkboxes: bool = False
    presentation_mode: Literal["conversational_weave"] = "conversational_weave"
    internal_ai_schedule: list[InternalActivityItem]
    escalation_pathways: list[dict[str, Any]]
    affordable_care_alternatives: list[ProviderItem] = Field(default_factory=list)
    created_at: str


class ActivityStateUpdateRequest(BaseModel):
    state: TaskState
    rescheduled_to: str | None = Field(default=None, max_length=64)
    patient_feedback: str = Field(default="", max_length=500)
    session_break: bool = False


class ActivityStateResponse(BaseModel):
    activity_id: str
    plan_id: str
    session_id: str
    day_index: int
    activity_type: ActivityType
    state: TaskState
    rescheduled_to: str | None = None
    patient_feedback: str = ""
    session_break_recorded: bool = False
    patient_facing_checkboxes: bool = False
    updated_at: str


class NextActivityResponse(BaseModel):
    session_id: str
    plan_id: str
    waiting_days: int
    days_remaining: int
    cadence_label: str
    patient_facing_checkboxes: bool = False
    presentation_mode: Literal["conversational_weave"] = "conversational_weave"
    next_activity: InternalActivityItem | None
    conversation_prompt: str
    reminder_time: str | None
    pending_reminders: list[dict[str, Any]] = Field(default_factory=list)
    session_break_context: dict[str, Any] = Field(default_factory=dict)
    patient_context: dict[str, Any] = Field(default_factory=dict)
    escalation_required: bool = False
    helpline_resources: list[dict[str, Any]] = Field(default_factory=list)
    reassessed_care_options: list[ProviderItem] = Field(default_factory=list)


class CheckinRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    patient_id: str = Field(default="anonymous_local", min_length=1)
    mood_score: int = Field(..., ge=1, le=10)
    sleep_hours: float = Field(..., ge=0.0, le=24.0)
    sleep_quality: int = Field(default=3, ge=1, le=5)
    functional_difficulty: int = Field(..., ge=1, le=10)
    difficulty_trend: Literal["improving", "stable", "worsening"] = "stable"
    symptom_notes: str = Field(default="", max_length=2000)
    conversational_summary: str = Field(default="", max_length=2000)
    language: str = Field(default="en", min_length=2, max_length=16)
    checkin_date: str | None = None


class CheckinResponse(BaseModel):
    checkin_id: str
    session_id: str
    patient_id: str
    checkin_date: str
    progress_tracking: dict[str, Any]
    plan_adapted: bool = False
    adapted_plan_id: str | None = None
    escalation_required: bool
    helpline_resources: list[dict[str, Any]] = Field(default_factory=list)
    alternative_affordable_care: list[ProviderItem] = Field(default_factory=list)
    created_at: str


class HandoffPreviewRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    patient_id: str = Field(default="anonymous_local", min_length=1)
    patient_alias: str = Field(default="Patient (Local Session)", min_length=1, max_length=120)
    recipient_clinician: str = Field(default="Receiving Mental Health Clinician", max_length=120)
    notes: str = Field(default="", max_length=2000)


class HandoffDraftUpdateRequest(BaseModel):
    session_id: str | None = Field(default=None, min_length=1)
    patient_alias: str | None = Field(default=None, min_length=1, max_length=120)
    recipient_clinician: str | None = Field(default=None, max_length=120)
    symptom_history: list[str] | None = None
    screening_results: dict[str, Any] | None = None
    sleep_trends: list[dict[str, Any]] | None = None
    functional_difficulties: list[str] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    patient_approved: bool | None = None


class HandoffDraftResponse(BaseModel):
    draft_id: str
    session_id: str
    patient_id: str
    patient_alias: str
    recipient_clinician: str
    patient_approved: bool
    symptom_history: list[str]
    screening_results: dict[str, Any]
    sleep_trends: list[dict[str, Any]]
    functional_difficulties: list[str]
    appointment_status: str
    notes: str
    editable_fields: list[str]
    is_simulated_context: bool = True
    created_at: str
    updated_at: str


class HandoffRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    draft_id: str | None = None
    patient_id: str = Field(default="anonymous_local", min_length=1)
    patient_alias: str = Field(default="Patient (Local Session)", min_length=1, max_length=120)
    patient_approved: bool = False
    recipient_clinician: str = Field(default="Receiving Mental Health Clinician", max_length=120)
    symptom_history: list[str] = Field(default_factory=list)
    screening_results: dict[str, Any] = Field(default_factory=dict)
    sleep_trends: list[dict[str, Any]] = Field(default_factory=list)
    functional_difficulties: list[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=2000)


class HandoffResponse(BaseModel):
    handoff_id: str
    session_id: str
    patient_id: str
    patient_approved: bool
    page_count: int
    pdf_filename: str
    download_url: str
    is_simulated_context: bool = True
    summary: dict[str, Any]
    created_at: str
