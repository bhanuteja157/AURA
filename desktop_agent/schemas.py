"""Pydantic request and response models for the AURA Desktop Agent API."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class ActionType(str, Enum):
    """Supported safe desktop automation, intelligence, and de-escalation actions."""

    OPEN_APP = "open_app"
    OPEN_WEBSITE = "open_website"
    LIST_RUNNING_APPS = "list_running_apps"
    SWITCH_WINDOW = "switch_window"
    MINIMIZE_WINDOW = "minimize_window"
    RESTORE_WINDOW = "restore_window"
    CAPTURE_SCREENSHOT = "capture_screenshot"
    GET_ACTIVE_WINDOW = "get_active_window"
    INSPECT_FOLDER = "inspect_folder"
    READ_DOCUMENT = "read_document"
    CREATE_NOTE = "create_note"
    CREATE_STUDY_SCHEDULE = "create_study_schedule"
    CREATE_ASSIGNMENT_PLAN = "create_assignment_plan"
    CALM_MINIMIZE = "calm_minimize"
    CALM_RESTORE = "calm_restore"
    COGNITIVE_OFFLOAD = "cognitive_offload"
    NIGHT_WINDDOWN = "night_winddown"
    REVERT_NIGHT_WINDDOWN = "revert_night_winddown"


class RiskLevel(str, Enum):
    """Risk classification for action proposals."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskState(str, Enum):
    """Conversational task lifecycle states."""

    PROPOSED = "proposed"
    APPROVED = "approved"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    DECLINED = "declined"
    CANCELLED = "cancelled"


class HealthResponse(BaseModel):
    """Health check response matching contracts/api-contract.md."""

    status: str
    service: str
    version: str
    host: str
    port: int
    timestamp: str


class ActionSpec(BaseModel):
    """A single structured action requested by the AI engine or frontend."""

    action_type: ActionType
    target: str | None = Field(
        default=None,
        description="Target application name, website URL, window title/handle, folder path, file path, or note title.",
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional action-specific parameters.",
    )
    delay_seconds: float = Field(
        default=0.0,
        ge=0.0,
        le=10.0,
        description="Optional delay before executing this step (supports mid-sequence stop/pause).",
    )


class ProposeRequest(BaseModel):
    """Request to validate and propose one or more sequential desktop actions."""

    session_id: str = Field(default="default-session", min_length=1, max_length=128)
    source: Literal["ai_engine", "frontend", "user", "system"] = "ai_engine"
    goal: str | None = Field(
        default=None,
        max_length=500,
        description="Optional high-level goal summary from the AI engine.",
    )
    action: ActionSpec | None = Field(
        default=None,
        description="Single action object shorthand (use 'action', 'actions', or top-level 'action_type').",
    )
    actions: list[ActionSpec] | None = Field(
        default=None,
        description="Ordered list of sequential actions to execute after approval.",
    )
    action_type: ActionType | None = Field(
        default=None,
        description="Optional flat single-action shorthand field.",
    )
    target: str | None = Field(
        default=None,
        description="Optional target when using flat 'action_type' shorthand.",
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional params when using flat 'action_type' shorthand.",
    )
    delay_seconds: float = Field(
        default=0.0,
        ge=0.0,
        le=10.0,
        description="Optional delay when using flat 'action_type' shorthand.",
    )
    requires_confirmation: bool = Field(
        default=True,
        description="Preserved compatibility flag; sensitive and state-changing actions always require explicit approval.",
    )
    idempotency_key: str | None = Field(
        default=None,
        max_length=128,
        description="Optional client deduplication key to prevent duplicate proposals or executions on retry.",
    )

    @model_validator(mode="after")
    def validate_actions_present(self) -> ProposeRequest:
        """Ensure exactly one action input shape ('actions', 'action', or flat 'action_type') is supplied."""
        has_single = self.action is not None
        has_multi = bool(self.actions)
        has_flat = self.action_type is not None
        count = int(has_single) + int(has_multi) + int(has_flat)
        if count == 0:
            raise ValueError("Provide 'actions', 'action', or top-level 'action_type'.")
        if count > 1:
            raise ValueError("Provide only one of 'actions', 'action', or top-level 'action_type'.")
        return self

    def normalized_actions(self) -> list[ActionSpec]:
        """Return ordered action list regardless of input shorthand."""
        if self.actions is not None:
            return self.actions
        if self.action is not None:
            return [self.action]
        if self.action_type is not None:
            return [
                ActionSpec(
                    action_type=self.action_type,
                    target=self.target,
                    params=self.params,
                    delay_seconds=self.delay_seconds,
                )
            ]
        return []


class ProposedStepSummary(BaseModel):
    """Human-readable description of one proposed action step."""

    step_index: int
    action_type: ActionType
    target: str | None = None
    risk_level: RiskLevel
    description: str


class ProposeResponse(BaseModel):
    """Response containing a single-use 120-second approval token and readable plan."""

    proposal_id: str
    approval_id: str
    approval_token: str
    session_id: str
    source: str
    status: Literal["pending_approval"] = "pending_approval"
    requires_approval: bool = True
    risk_level: RiskLevel
    human_summary: str
    voice_prompt: str = ""
    steps: list[ProposedStepSummary]
    expires_in_seconds: int
    created_at: str
    expires_at: str


class ConfirmRequest(BaseModel):
    """Patient/user approval or denial decision for a proposed action plan."""

    approval_token: str | None = Field(default=None, min_length=8, max_length=256)
    approval_id: str | None = Field(default=None, max_length=128)
    approved: bool
    proposal_id: str | None = Field(default=None, max_length=128)
    reason: str | None = Field(default=None, max_length=300)


class StepExecutionResult(BaseModel):
    """Execution outcome for a single step in an approved proposal."""

    step_index: int
    action_type: ActionType
    status: Literal["completed", "failed", "cancelled", "paused"]
    message: str
    data: dict[str, Any] = Field(default_factory=dict)


class ConfirmResponse(BaseModel):
    """Execution or denial outcome returned to the frontend/AI engine."""

    proposal_id: str
    session_id: str
    status: Literal["completed", "partial", "denied", "cancelled", "failed", "paused"]
    executed: bool
    human_summary: str
    voice_prompt: str = ""
    results: list[StepExecutionResult] = Field(default_factory=list)
    started_at: str | None = None
    completed_at: str


class ActionHistoryItem(BaseModel):
    """Audit record of proposed/confirmed/denied/cancelled/executed tasks."""

    proposal_id: str
    session_id: str
    source: str
    status: str
    risk_level: RiskLevel
    human_summary: str
    step_count: int
    completed_steps: int
    created_at: str
    updated_at: str
    results: list[StepExecutionResult] = Field(default_factory=list)


class ActionCatalogItem(BaseModel):
    """Metadata describing a supported desktop action."""

    action_type: ActionType
    category: Literal[
        "application_control",
        "desktop_intelligence",
        "digital_deescalation",
    ]
    risk_level: RiskLevel
    requires_approval: bool
    description: str
    target_hint: str
    optional_params: list[str] = Field(default_factory=list)


class ActionsCatalogResponse(BaseModel):
    """Response for GET /api/desktop/actions."""

    service: str
    version: str
    token_ttl_seconds: int
    max_sequence_actions: int
    approved_apps: dict[str, str]
    approved_websites: list[str]
    approved_folders: list[str]
    workspace_dir: str
    supported_document_extensions: list[str]
    actions: list[ActionCatalogItem]


class EventRecord(BaseModel):
    """Structured timer, calm workspace, wind-down, or task lifecycle event."""

    event_id: str
    event_type: str
    category: str
    message: str
    voice_text: str
    task_id: str | None = None
    session_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: str


class EventsFeedResponse(BaseModel):
    """Response for GET /api/desktop/events."""

    count: int
    events: list[EventRecord] = Field(default_factory=list)
    timestamp: str


class DistractingWindowItem(BaseModel):
    """Candidate distracting window identified by Calm Workspace Mode."""

    hwnd: int
    title: str
    process_name: str
    reason: str
    is_minimized: bool


class CalmAnalyzeResponse(BaseModel):
    """Response for GET /api/desktop/calm/analyze."""

    distracting_count: int
    distracting_windows: list[DistractingWindowItem] = Field(default_factory=list)
    previously_minimized_count: int
    unsaved_work_preserved: bool = True
    suggestion: str
    voice_prompt: str
    recommended_action: dict[str, Any] | None = None
    timestamp: str


class WindDownCheckResponse(BaseModel):
    """Response for GET /api/desktop/winddown/check."""

    local_time: str
    local_hour: int
    is_night_time: bool
    brightness_supported: bool
    current_brightness: int | None = None
    recommended_brightness: int | None = None
    distracting_windows: list[DistractingWindowItem] = Field(default_factory=list)
    bedtime_recommendations: list[str] = Field(default_factory=list)
    reversible: bool = True
    consent_required: bool = True
    voice_prompt: str
    display_text: str
    winddown_active: bool = False
    timestamp: str


class SessionStartRequest(BaseModel):
    """Start or configure focus session tracking."""

    session_id: str = Field(default="default-session", min_length=1, max_length=128)
    recommend_break_after_minutes: int = Field(default=35, ge=30, le=45)
    break_duration_minutes: int = Field(default=5, ge=1, le=30)


class SessionTimerRequest(BaseModel):
    """Start, pause, resume, or cancel break/focus timers."""

    action: Literal["start_break", "pause", "resume", "cancel"]
    duration_seconds: int | None = Field(default=None, ge=1, le=3600)


class SessionRespondRequest(BaseModel):
    """Patient response after break end or recommendation to resume conversation."""

    action: Literal["resume_conversation", "start_break", "acknowledge"] = "resume_conversation"
    response_text: str | None = Field(default=None, max_length=300)


class SessionStatusResponse(BaseModel):
    """Response for GET /api/desktop/session and session mutations."""

    session_id: str
    state: Literal[
        "idle",
        "active",
        "paused",
        "on_break",
        "break_paused",
        "awaiting_patient_response",
    ]
    active_elapsed_seconds: float
    active_elapsed_minutes: float
    recommend_break_after_minutes: int
    break_recommended: bool
    break_duration_seconds: int
    break_remaining_seconds: float
    conversation_paused: bool
    awaiting_patient_response: bool
    audible_reminder_played: bool
    reminder_count: int
    reminder_suppressed_no_response: bool
    voice_prompt: str
    display_text: str
    recent_events: list[EventRecord] = Field(default_factory=list)
    timestamp: str


class TaskProposeRequest(BaseModel):
    """Structured AI-engine or frontend proposal for Conversational Task Mode."""

    session_id: str = Field(default="default-session", min_length=1, max_length=128)
    source: Literal["ai_engine", "frontend", "user", "system"] = "ai_engine"
    goal: str | None = Field(default=None, max_length=500)
    action: ActionSpec | None = None
    actions: list[ActionSpec] | None = None
    action_type: ActionType | None = None
    target: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    delay_seconds: float = Field(default=0.0, ge=0.0, le=10.0)
    idempotency_key: str | None = Field(default=None, max_length=128)

    def to_propose_request(self) -> ProposeRequest:
        """Convert into validated ProposeRequest."""
        return ProposeRequest(
            session_id=self.session_id,
            source=self.source,
            goal=self.goal,
            action=self.action,
            actions=self.actions,
            action_type=self.action_type,
            target=self.target,
            params=self.params,
            delay_seconds=self.delay_seconds,
            requires_confirmation=True,
            idempotency_key=self.idempotency_key,
        )


class TaskRespondRequest(BaseModel):
    """Conversational response without checkboxes (natural utterance or explicit decision)."""

    decision: Literal["approve", "decline", "pause", "resume", "cancel"] | None = None
    utterance: str | None = Field(default=None, max_length=300)
    approval_token: str | None = Field(default=None, max_length=256)
    approval_id: str | None = Field(default=None, max_length=128)
    reason: str | None = Field(default=None, max_length=300)


class TaskAppendRequest(BaseModel):
    """Dynamically append new validated steps to an existing task."""

    actions: list[ActionSpec] = Field(min_length=1, max_length=10)
    goal: str | None = Field(default=None, max_length=300)


class TaskProgress(BaseModel):
    """Step progress summary for voice/UI feedback."""

    current_step: int
    total_steps: int
    completed_steps: int
    percent: int
    current_action_label: str | None = None


class TaskDetailResponse(BaseModel):
    """Full state of a conversational task."""

    task_id: str
    proposal_id: str
    approval_id: str
    approval_token: str | None = None
    session_id: str
    source: str
    state: TaskState
    requires_approval: bool
    risk_level: RiskLevel
    human_summary: str
    voice_prompt: str
    display_text: str
    progress: TaskProgress
    steps: list[ProposedStepSummary]
    results: list[StepExecutionResult] = Field(default_factory=list)
    expires_in_seconds: int
    created_at: str
    updated_at: str
    expires_at: str | None = None


class TaskListResponse(BaseModel):
    """Response for GET /api/desktop/tasks."""

    active_task_id: str | None = None
    count: int
    tasks: list[TaskDetailResponse] = Field(default_factory=list)


class ToolDefinitionItem(BaseModel):
    """Structured tool schema ready for AI Engine tool calling (port 8002)."""

    name: str
    action_type: ActionType
    category: str
    risk_level: RiskLevel
    requires_approval: bool = True
    description: str
    parameters: dict[str, Any]


class ToolsSchemaResponse(BaseModel):
    """Response for GET /api/desktop/tools."""

    service: str
    version: str
    base_url: str
    ai_engine_url: str
    healthcare_url: str
    tools: list[ToolDefinitionItem]


class AppointmentReminderRequest(BaseModel):
    """Healthcare/SafeBridge appointment reminder notification (PHI-free)."""

    session_id: str = Field(default="default-session", min_length=1, max_length=128)
    source: Literal["healthcare", "safebridge", "ai_engine", "frontend"] = "healthcare"
    title: str = Field(min_length=1, max_length=200)
    appointment_time: str = Field(min_length=1, max_length=100)
    minutes_until: int | None = Field(default=None, ge=0, le=10080)
    provider_label: str | None = Field(default=None, max_length=120)
    audible: bool = True


class AppointmentReminderResponse(BaseModel):
    """Response after queuing/surfacing an appointment reminder."""

    reminder_id: str
    title: str
    appointment_time: str
    minutes_until: int | None = None
    provider_label: str | None = None
    audible_played: bool
    voice_prompt: str
    display_text: str
    timestamp: str


class SafeBridgeEscalationRequest(BaseModel):
    """Urgent human-care escalation interrupting nonessential desktop automation."""

    session_id: str = Field(default="default-session", min_length=1, max_length=128)
    source: Literal["safebridge", "healthcare", "ai_engine", "frontend"] = "safebridge"
    severity: Literal["urgent", "crisis"] = "urgent"
    reason: str = Field(min_length=1, max_length=400)
    helpline_info: str = Field(
        default="If you need immediate support, reach out to a trusted person or call 988 (US) / 14416 (Tele-MANAS India).",
        max_length=400,
    )
    pause_timers: bool = True
    minimize_distractions: bool = False


class SafeBridgeEscalationResponse(BaseModel):
    """Response confirming nonessential desktop tasks were interrupted for human-care escalation."""

    status: Literal["escalated"] = "escalated"
    escalation_active: bool = True
    severity: str
    reason: str
    interrupted_task_id: str | None = None
    cancelled_pending_proposals: int
    timers_paused: bool
    helpline_info: str
    voice_prompt: str
    display_text: str
    timestamp: str


class SafeBridgeResolveRequest(BaseModel):
    """Explicitly clear active SafeBridge escalation lock once safe to resume normal tasks."""

    session_id: str = Field(default="default-session", min_length=1, max_length=128)
    resolved_by: Literal["user", "safebridge", "healthcare", "ai_engine"] = "user"
    note: str | None = Field(default=None, max_length=300)


class SafeBridgeResolveResponse(BaseModel):
    """Confirmation that normal desktop automation is unlocked."""

    escalation_active: bool = False
    message: str
    voice_prompt: str
    timestamp: str


class SafeBridgeActivityResponse(BaseModel):
    """PHI-free desktop wellness/activity summary for Tarun's healthcare backend (port 8003)."""

    service: str
    phi_included: Literal[False] = False
    escalation_active: bool
    escalation_reason: str | None = None
    session: dict[str, Any]
    calm_workspace: dict[str, Any]
    night_winddown: dict[str, Any]
    active_reminders: list[dict[str, Any]] = Field(default_factory=list)
    recent_task_outcomes: list[dict[str, Any]] = Field(default_factory=list)
    timestamp: str


class DesktopStatusResponse(BaseModel):
    """Response for GET /api/desktop/status (backward compatible, additively extended)."""

    status: Literal["idle", "running", "stopping"]
    service: str
    version: str
    host: str
    port: int
    active_task_id: str | None = None
    pending_proposals_count: int
    stop_requested: bool
    active_window: dict[str, Any] | None = None
    system: dict[str, Any]
    recent_history: list[ActionHistoryItem] = Field(default_factory=list)
    session: dict[str, Any] | None = None
    active_conversational_task: dict[str, Any] | None = None
    calm_workspace: dict[str, Any] | None = None
    night_winddown: dict[str, Any] | None = None
    escalation_active: bool = False
    escalation_reason: str | None = None
    active_reminders_count: int = 0
    recent_events: list[EventRecord] = Field(default_factory=list)
    timestamp: str


class StopResponse(BaseModel):
    """Response for POST /api/desktop/stop."""

    status: Literal["stopped"] = "stopped"
    cancelled_active_task: bool
    active_task_id: str | None = None
    cancelled_pending_proposals: int
    message: str
    voice_prompt: str = ""
    timestamp: str
