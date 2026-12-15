"""Task orchestration, sequential execution, action history, and cancellation engine."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, Callable

import httpx

from desktop_agent.app_control import AppController
from desktop_agent.calm_workspace import CalmWorkspaceManager
from desktop_agent.cognitive import CognitiveOffloader
from desktop_agent.config import (
    APPROVED_APPS,
    APPROVED_WEBSITES,
    MAX_HISTORY_ITEMS,
    MAX_SEQUENCE_ACTIONS,
    SERVICE_NAME,
    SERVICE_VERSION,
    SUPPORTED_DOCUMENT_EXTENSIONS,
    DesktopAgentSettings,
)
from desktop_agent.events import EventBus
from desktop_agent.integrations import SafeBridgeBridge, build_ai_tool_definitions
from desktop_agent.intelligence import DesktopIntelligence
from desktop_agent.night_winddown import BrightnessBackend, NightWindDownManager
from desktop_agent.safety import (
    ProposalStore,
    SafetyPolicyError,
    format_utc,
    utc_now,
    validate_and_summarize_proposal,
)
from desktop_agent.schemas import (
    ActionCatalogItem,
    ActionHistoryItem,
    ActionsCatalogResponse,
    ActionSpec,
    ActionType,
    ConfirmRequest,
    ConfirmResponse,
    DesktopStatusResponse,
    ProposeRequest,
    ProposeResponse,
    RiskLevel,
    SafeBridgeActivityResponse,
    SafeBridgeEscalationRequest,
    SafeBridgeEscalationResponse,
    StepExecutionResult,
    StopResponse,
    ToolsSchemaResponse,
)
from desktop_agent.session_manager import SessionManager, play_gentle_chime

ACTION_CATALOG: tuple[ActionCatalogItem, ...] = (
    ActionCatalogItem(
        action_type=ActionType.OPEN_APP,
        category="application_control",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Open an approved desktop app (calculator, notepad, explorer, chrome, vscode).",
        target_hint="App name or alias (e.g. 'calculator', 'notepad', 'explorer', 'chrome', 'vscode')",
        optional_params=["path"],
    ),
    ActionCatalogItem(
        action_type=ActionType.OPEN_WEBSITE,
        category="application_control",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Open an approved HTTPS/HTTP website URL in the browser.",
        target_hint="Approved URL (e.g. 'https://khanacademy.org')",
        optional_params=[],
    ),
    ActionCatalogItem(
        action_type=ActionType.LIST_RUNNING_APPS,
        category="application_control",
        risk_level=RiskLevel.LOW,
        requires_approval=True,
        description="Identify running applications and visible desktop windows.",
        target_hint="Omit target",
        optional_params=[],
    ),
    ActionCatalogItem(
        action_type=ActionType.SWITCH_WINDOW,
        category="application_control",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Switch focus to an open window by title, app name, or hwnd.",
        target_hint="Window title substring or app name",
        optional_params=["hwnd"],
    ),
    ActionCatalogItem(
        action_type=ActionType.MINIMIZE_WINDOW,
        category="application_control",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Minimize a selected window.",
        target_hint="Window title substring or app name",
        optional_params=["hwnd"],
    ),
    ActionCatalogItem(
        action_type=ActionType.RESTORE_WINDOW,
        category="application_control",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Restore a minimized window.",
        target_hint="Window title substring or app name",
        optional_params=["hwnd"],
    ),
    ActionCatalogItem(
        action_type=ActionType.CAPTURE_SCREENSHOT,
        category="desktop_intelligence",
        risk_level=RiskLevel.HIGH,
        requires_approval=True,
        description="Capture a screenshot locally after explicit approval.",
        target_hint="Omit target (saved under desktop_agent/screenshots/)",
        optional_params=["label"],
    ),
    ActionCatalogItem(
        action_type=ActionType.GET_ACTIVE_WINDOW,
        category="desktop_intelligence",
        risk_level=RiskLevel.LOW,
        requires_approval=True,
        description="Identify the currently active foreground window.",
        target_hint="Omit target",
        optional_params=[],
    ),
    ActionCatalogItem(
        action_type=ActionType.INSPECT_FOLDER,
        category="desktop_intelligence",
        risk_level=RiskLevel.LOW,
        requires_approval=True,
        description="List non-sensitive files inside a user-approved folder.",
        target_hint="Folder path or shorthand ('documents', 'desktop', 'downloads', 'workspace')",
        optional_params=["include_hidden", "limit"],
    ),
    ActionCatalogItem(
        action_type=ActionType.READ_DOCUMENT,
        category="desktop_intelligence",
        risk_level=RiskLevel.HIGH,
        requires_approval=True,
        description="Read text from a supported assignment document (.txt, .md, .csv, .json, .py, .pdf, .docx).",
        target_hint="File path inside an approved folder",
        optional_params=["max_chars"],
    ),
    ActionCatalogItem(
        action_type=ActionType.CREATE_NOTE,
        category="desktop_intelligence",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Create a Markdown note in the AURA workspace.",
        target_hint="Note title",
        optional_params=["content", "tags", "overwrite", "open_in_notepad"],
    ),
    ActionCatalogItem(
        action_type=ActionType.CREATE_STUDY_SCHEDULE,
        category="desktop_intelligence",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Create a break-paced study schedule Markdown file in the AURA workspace.",
        target_hint="Schedule title",
        optional_params=["subjects", "focus_minutes", "break_minutes", "start_time", "wellness_note", "overwrite", "open_in_notepad"],
    ),
    ActionCatalogItem(
        action_type=ActionType.CREATE_ASSIGNMENT_PLAN,
        category="desktop_intelligence",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Create a step-by-step assignment plan Markdown file in the AURA workspace.",
        target_hint="Assignment title",
        optional_params=["course", "due_date", "tasks", "notes", "overwrite", "open_in_notepad"],
    ),
    ActionCatalogItem(
        action_type=ActionType.CALM_MINIMIZE,
        category="digital_deescalation",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Minimize distracting windows non-destructively (preserves all unsaved work).",
        target_hint="Omit target or specify optional params",
        optional_params=["hwnds", "keep_apps", "distracting_keywords"],
    ),
    ActionCatalogItem(
        action_type=ActionType.CALM_RESTORE,
        category="digital_deescalation",
        risk_level=RiskLevel.LOW,
        requires_approval=True,
        description="Restore windows previously minimized by Calm Workspace Mode.",
        target_hint="Omit target",
        optional_params=["hwnds"],
    ),
    ActionCatalogItem(
        action_type=ActionType.COGNITIVE_OFFLOAD,
        category="digital_deescalation",
        risk_level=RiskLevel.HIGH,
        requires_approval=True,
        description="Analyze approved assignment documents read-only and create 15-minute study plans, schedules, and notes.",
        target_hint="Approved folder or document path (or omit target when passing params.files)",
        optional_params=["files", "title", "course", "due_date", "open_in_notepad"],
    ),
    ActionCatalogItem(
        action_type=ActionType.NIGHT_WINDDOWN,
        category="digital_deescalation",
        risk_level=RiskLevel.MEDIUM,
        requires_approval=True,
        description="Apply reversible Night Wind-Down (dim brightness where supported and minimize distracting windows).",
        target_hint="Omit target",
        optional_params=["target_brightness", "minimize_distractions", "hwnds", "keep_apps"],
    ),
    ActionCatalogItem(
        action_type=ActionType.REVERT_NIGHT_WINDDOWN,
        category="digital_deescalation",
        risk_level=RiskLevel.LOW,
        requires_approval=True,
        description="Revert Night Wind-Down brightness and restore minimized windows.",
        target_hint="Omit target",
        optional_params=[],
    ),
)


class DesktopAutomationEngine:
    """Coordinates proposal validation, explicit approval, sequential execution, and emergency stop."""

    def __init__(
        self,
        settings: DesktopAgentSettings,
        *,
        clock: Callable[[], float] = time.monotonic,
        app_controller: AppController | None = None,
        intelligence: DesktopIntelligence | None = None,
        brightness_backend: BrightnessBackend | None = None,
        local_now_fn: Callable[[], Any] | None = None,
        sound_player: Callable[[], None] = play_gentle_chime,
        enable_session_monitor: bool = True,
        healthcare_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.event_bus = EventBus()
        self.proposals = ProposalStore(ttl_seconds=settings.token_ttl_seconds, clock=clock)
        self.app_controller = app_controller or AppController(settings)
        self.intelligence = intelligence or DesktopIntelligence(settings, self.app_controller)
        self.calm_workspace = CalmWorkspaceManager(self.event_bus)
        self.night_winddown = NightWindDownManager(
            self.calm_workspace,
            self.event_bus,
            local_now_fn=local_now_fn,
            brightness_backend=brightness_backend,
        )
        self.cognitive = CognitiveOffloader(settings, self.intelligence, self.event_bus)
        self.session_manager = SessionManager(
            self.event_bus,
            clock=clock,
            sound_player=sound_player,
            enable_background_monitor=enable_session_monitor,
        )
        self.safebridge = SafeBridgeBridge(
            settings,
            self.event_bus,
            sound_player=sound_player,
            healthcare_transport=healthcare_transport,
        )

        self._state_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._active_task_id: str | None = None
        self._history: deque[ActionHistoryItem] = deque(maxlen=MAX_HISTORY_ITEMS)
        self.task_manager: Any = None  # Bound by create_app

    def shutdown(self) -> None:
        """Cleanly stop background session monitor threads."""
        self.session_manager.shutdown()

    def get_actions_catalog(self) -> ActionsCatalogResponse:
        """Return available actions, allowlists, and constraints."""
        return ActionsCatalogResponse(
            service=SERVICE_NAME,
            version=SERVICE_VERSION,
            token_ttl_seconds=self.settings.token_ttl_seconds,
            max_sequence_actions=MAX_SEQUENCE_ACTIONS,
            approved_apps={
                k: str(v["display_name"]) for k, v in APPROVED_APPS.items()
            },
            approved_websites=list(APPROVED_WEBSITES),
            approved_folders=[str(p) for p in [*self.settings.approved_dirs, self.settings.workspace_dir]],
            workspace_dir=str(self.settings.workspace_dir),
            supported_document_extensions=list(SUPPORTED_DOCUMENT_EXTENSIONS),
            actions=list(ACTION_CATALOG),
        )

    def get_ai_tools_schema(self) -> ToolsSchemaResponse:
        """Return structured JSON Schema tool definitions for AI Engine (port 8002)."""
        return build_ai_tool_definitions(self.settings, ACTION_CATALOG)

    def propose(self, request: ProposeRequest) -> ProposeResponse:
        """Validate action(s) and return a single-use 120s approval token."""
        actions, steps, risk_level, human_summary = validate_and_summarize_proposal(
            request, self.settings
        )
        if not self.safebridge.allows_during_escalation(actions):
            raise SafetyPolicyError(
                "Urgent human-care escalation is active. Nonessential desktop activities are paused until escalation is resolved.",
                code="ESCALATION_ACTIVE",
                status_code=409,
            )
        stored = self.proposals.create(
            session_id=request.session_id,
            source=request.source,
            actions=actions,
            steps=steps,
            risk_level=risk_level,
            human_summary=human_summary,
            idempotency_key=request.idempotency_key,
        )
        voice_prompt = f"I can do that for you: {human_summary}. Would you like me to proceed?"
        return ProposeResponse(
            proposal_id=stored.proposal_id,
            approval_id=stored.proposal_id,
            approval_token=stored.approval_token,
            session_id=stored.session_id,
            source=stored.source,
            requires_approval=True,
            risk_level=stored.risk_level,
            human_summary=stored.human_summary,
            voice_prompt=voice_prompt,
            steps=stored.steps,
            expires_in_seconds=self.settings.token_ttl_seconds,
            created_at=format_utc(stored.created_at),
            expires_at=format_utc(stored.expires_at),
        )

    def record_history(
        self,
        *,
        proposal_id: str,
        session_id: str,
        source: str,
        status: str,
        risk_level: RiskLevel,
        human_summary: str,
        step_count: int,
        completed_steps: int,
        created_at: str,
        results: list[StepExecutionResult],
    ) -> None:
        item = ActionHistoryItem(
            proposal_id=proposal_id,
            session_id=session_id,
            source=source,
            status=status,
            risk_level=risk_level,
            human_summary=human_summary,
            step_count=step_count,
            completed_steps=completed_steps,
            created_at=created_at,
            updated_at=format_utc(utc_now()),
            results=results,
        )
        with self._state_lock:
            self._history.appendleft(item)

    def execute_single_action(self, spec: ActionSpec) -> tuple[str, dict[str, Any]]:
        """Dispatch a single validated action to its domain controller."""
        atype = spec.action_type

        if atype == ActionType.OPEN_APP:
            data = self.app_controller.open_app(spec.target, spec.params)
            return f"Opened {data['display_name']}", data
        if atype == ActionType.OPEN_WEBSITE:
            data = self.app_controller.open_website(spec.target)
            return f"Opened approved website {data['url']}", data
        if atype == ActionType.LIST_RUNNING_APPS:
            data = self.app_controller.list_running_apps()
            return f"Identified {data['window_count']} open windows", data
        if atype == ActionType.SWITCH_WINDOW:
            data = self.app_controller.switch_window(spec.target, spec.params)
            return f"Switched focus to '{data['window']['title']}'", data
        if atype == ActionType.MINIMIZE_WINDOW:
            data = self.app_controller.minimize_window(spec.target, spec.params)
            return f"Minimized '{data['window']['title']}'", data
        if atype == ActionType.RESTORE_WINDOW:
            data = self.app_controller.restore_window(spec.target, spec.params)
            return f"Restored '{data['window']['title']}'", data
        if atype == ActionType.CAPTURE_SCREENSHOT:
            data = self.intelligence.capture_screenshot(spec.params)
            return f"Saved screenshot '{data['filename']}'", data
        if atype == ActionType.GET_ACTIVE_WINDOW:
            data = self.intelligence.get_active_window()
            return f"Active window: {data.get('title') or 'none'}", data
        if atype == ActionType.INSPECT_FOLDER:
            data = self.intelligence.inspect_folder(spec.target, spec.params)
            return f"Inspected folder ({data['entry_count']} entries)", data
        if atype == ActionType.READ_DOCUMENT:
            data = self.intelligence.read_document(spec.target, spec.params)
            return f"Read document '{data['filename']}'", data
        if atype == ActionType.CREATE_NOTE:
            data = self.intelligence.create_note(spec.target, spec.params)
            return f"Created note at {data['file_path']}", data
        if atype == ActionType.CREATE_STUDY_SCHEDULE:
            data = self.intelligence.create_study_schedule(spec.target, spec.params)
            return f"Created study schedule at {data['file_path']}", data
        if atype == ActionType.CREATE_ASSIGNMENT_PLAN:
            data = self.intelligence.create_assignment_plan(spec.target, spec.params)
            return f"Created assignment plan at {data['file_path']}", data
        if atype == ActionType.CALM_MINIMIZE:
            data = self.calm_workspace.minimize_approved(spec.params)
            return data["voice_prompt"], data
        if atype == ActionType.CALM_RESTORE:
            data = self.calm_workspace.restore_previous(spec.params)
            return data["voice_prompt"], data
        if atype == ActionType.COGNITIVE_OFFLOAD:
            data = self.cognitive.offload(spec.target, spec.params)
            return data["voice_prompt"], data
        if atype == ActionType.NIGHT_WINDDOWN:
            data = self.night_winddown.apply_winddown(spec.params)
            return data["voice_prompt"], data
        if atype == ActionType.REVERT_NIGHT_WINDDOWN:
            data = self.night_winddown.revert_winddown()
            return data["voice_prompt"], data

        raise SafetyPolicyError(f"Unsupported action type: {atype}", code="UNSUPPORTED_ACTION", status_code=400)

    def acquire_execution_slot(self, task_id: str) -> None:
        """Reserve single active execution slot and clear stop/pause flags."""
        with self._state_lock:
            if self._active_task_id is not None:
                raise SafetyPolicyError(
                    f"Another automation task ({self._active_task_id}) is currently running.",
                    code="TASK_ALREADY_RUNNING",
                    status_code=409,
                )
            self._active_task_id = task_id
            self._stop_event.clear()
            self._pause_event.clear()

    def release_execution_slot(self) -> None:
        """Release active execution slot cleanly."""
        with self._state_lock:
            self._active_task_id = None
            self._stop_event.clear()
            self._pause_event.clear()

    def wait_or_interrupt(self, delay_seconds: float) -> str | None:
        """Wait up to delay_seconds, returning 'stop' or 'pause' immediately if signaled."""
        if self._stop_event.is_set():
            return "stop"
        if self._pause_event.is_set():
            return "pause"
        if delay_seconds <= 0:
            return None

        deadline = time.monotonic() + delay_seconds
        while time.monotonic() < deadline:
            if self._stop_event.is_set():
                return "stop"
            if self._pause_event.is_set():
                return "pause"
            time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
        if self._stop_event.is_set():
            return "stop"
        if self._pause_event.is_set():
            return "pause"
        return None

    def request_pause(self) -> None:
        """Signal an active sequential run to pause cleanly before its next step."""
        self._pause_event.set()

    def confirm(self, request: ConfirmRequest) -> ConfirmResponse:
        """Validate single-use token; deny cleanly or execute sequential steps."""
        try:
            proposal = self.proposals.claim_for_decision(
                approval_token=request.approval_token,
                approved=request.approved,
                proposal_id=request.proposal_id,
                approval_id=request.approval_id,
            )
        except SafetyPolicyError as exc:
            if exc.code == "APPROVAL_TOKEN_EXPIRED":
                self.record_history(
                    proposal_id=request.proposal_id or request.approval_id or "expired",
                    session_id="unknown",
                    source="system",
                    status="expired",
                    risk_level=RiskLevel.MEDIUM,
                    human_summary=exc.message,
                    step_count=0,
                    completed_steps=0,
                    created_at=format_utc(utc_now()),
                    results=[],
                )
            raise

        created_iso = format_utc(proposal.created_at)

        if not request.approved:
            reason_suffix = f" ({request.reason.strip()})" if request.reason and request.reason.strip() else ""
            self.record_history(
                proposal_id=proposal.proposal_id,
                session_id=proposal.session_id,
                source=proposal.source,
                status="denied",
                risk_level=proposal.risk_level,
                human_summary=proposal.human_summary,
                step_count=len(proposal.actions),
                completed_steps=0,
                created_at=created_iso,
                results=[],
            )
            return ConfirmResponse(
                proposal_id=proposal.proposal_id,
                session_id=proposal.session_id,
                status="denied",
                executed=False,
                human_summary=f"Denied by user{reason_suffix}: {proposal.human_summary}",
                voice_prompt="Okay, I skipped that action and left everything unchanged.",
                results=[],
                started_at=None,
                completed_at=format_utc(utc_now()),
            )

        self.acquire_execution_slot(proposal.proposal_id)

        started_at = format_utc(utc_now())
        results: list[StepExecutionResult] = []
        completed_steps = 0
        failed_steps = 0
        cancelled = False

        try:
            for idx, step in enumerate(proposal.actions, start=1):
                interrupt = self.wait_or_interrupt(step.delay_seconds)
                if interrupt == "stop":
                    cancelled = True
                    msg = (
                        "Cancelled during step wait due to stop request."
                        if step.delay_seconds > 0
                        else "Cancelled before step execution due to stop request."
                    )
                    results.append(
                        StepExecutionResult(
                            step_index=idx,
                            action_type=step.action_type,
                            status="cancelled",
                            message=msg,
                        )
                    )
                    break

                try:
                    msg, data = self.execute_single_action(step)
                    completed_steps += 1
                    results.append(
                        StepExecutionResult(
                            step_index=idx,
                            action_type=step.action_type,
                            status="completed",
                            message=msg,
                            data=data,
                        )
                    )
                except SafetyPolicyError as exc:
                    failed_steps += 1
                    results.append(
                        StepExecutionResult(
                            step_index=idx,
                            action_type=step.action_type,
                            status="failed",
                            message=exc.message,
                            data={"error_code": exc.code, **exc.details},
                        )
                    )
                except Exception as exc:  # pragma: no cover - defensive runtime isolation
                    failed_steps += 1
                    results.append(
                        StepExecutionResult(
                            step_index=idx,
                            action_type=step.action_type,
                            status="failed",
                            message=f"Execution error: {exc}",
                        )
                    )
        finally:
            self.release_execution_slot()

        if cancelled:
            final_status = "cancelled"
            voice_prompt = "Stopped the desktop automation right away."
        elif failed_steps == 0:
            final_status = "completed"
            voice_prompt = f"Done. Completed {completed_steps} step(s)."
        elif completed_steps > 0:
            final_status = "partial"
            voice_prompt = f"Completed {completed_steps} step(s), though {failed_steps} step(s) had an issue."
        else:
            final_status = "failed"
            voice_prompt = "I could not complete the requested step."

        self.record_history(
            proposal_id=proposal.proposal_id,
            session_id=proposal.session_id,
            source=proposal.source,
            status=final_status,
            risk_level=proposal.risk_level,
            human_summary=proposal.human_summary,
            step_count=len(proposal.actions),
            completed_steps=completed_steps,
            created_at=created_iso,
            results=results,
        )

        return ConfirmResponse(
            proposal_id=proposal.proposal_id,
            session_id=proposal.session_id,
            status=final_status,  # type: ignore[arg-type]
            executed=completed_steps > 0,
            human_summary=proposal.human_summary,
            voice_prompt=voice_prompt,
            results=results,
            started_at=started_at,
            completed_at=format_utc(utc_now()),
        )

    def stop(self) -> StopResponse:
        """Immediately signal cancellation of any running automation and expire pending proposals."""
        with self._state_lock:
            active_id = self._active_task_id
            had_active = active_id is not None
            self._stop_event.set()

        cancelled_pending = self.proposals.cancel_all_pending()
        if self.task_manager is not None:
            self.task_manager.cancel_non_running_tasks()

        message = (
            f"Stop signal sent to active task '{active_id}'."
            if had_active
            else "No active automation task running; pending proposals cleared."
        )
        voice_prompt = (
            "Stopping automation immediately."
            if had_active
            else "Everything is stopped and pending requests have been cleared."
        )
        self.event_bus.emit(
            event_type="automation_stopped",
            category="task_lifecycle",
            message=message,
            voice_text=voice_prompt,
            task_id=active_id,
        )
        return StopResponse(
            cancelled_active_task=had_active,
            active_task_id=active_id,
            cancelled_pending_proposals=cancelled_pending,
            message=message,
            voice_prompt=voice_prompt,
            timestamp=format_utc(utc_now()),
        )

    def status(self) -> DesktopStatusResponse:
        """Return live agent status, active window, telemetry, session, de-escalation, and history."""
        with self._state_lock:
            active_id = self._active_task_id
            stop_requested = self._stop_event.is_set()
            history_snapshot = list(self._history)

        if active_id and stop_requested:
            state = "stopping"
        elif active_id:
            state = "running"
        else:
            state = "idle"

        try:
            active_window = self.intelligence.get_active_window()
        except Exception:
            active_window = None

        active_conv_task = (
            self.task_manager.active_summary() if self.task_manager is not None else None
        )
        esc_active, esc_reason = self.safebridge.is_escalation_active()

        return DesktopStatusResponse(
            status=state,  # type: ignore[arg-type]
            service=SERVICE_NAME,
            version=SERVICE_VERSION,
            host=self.settings.host,
            port=self.settings.port,
            active_task_id=active_id,
            pending_proposals_count=self.proposals.pending_count(),
            stop_requested=stop_requested,
            active_window=active_window,
            system=self.intelligence.system_metrics(),
            recent_history=history_snapshot,
            session=self.session_manager.compact_summary(),
            active_conversational_task=active_conv_task,
            calm_workspace=self.calm_workspace.state_summary(),
            night_winddown=self.night_winddown.state_summary(),
            escalation_active=esc_active,
            escalation_reason=esc_reason,
            active_reminders_count=self.safebridge.reminders_count(),
            recent_events=self.event_bus.recent(limit=20),
            timestamp=format_utc(utc_now()),
        )

    def trigger_urgent_escalation(
        self, request: SafeBridgeEscalationRequest
    ) -> SafeBridgeEscalationResponse:
        """Interrupt nonessential desktop activities and pause timers for urgent human-care escalation."""
        stop_result = self.stop()
        timers_paused = False
        if request.pause_timers:
            timers_paused = self.session_manager.pause_for_escalation(request.reason)
        if request.minimize_distractions:
            self.calm_workspace.minimize_approved()

        return self.safebridge.mark_escalated(
            request,
            interrupted_task_id=stop_result.active_task_id,
            cancelled_pending_proposals=stop_result.cancelled_pending_proposals,
            timers_paused=timers_paused,
        )

    def get_safebridge_activity(self) -> SafeBridgeActivityResponse:
        """Build sanitized PHI-free activity snapshot for Tarun's Healthcare/SafeBridge service."""
        with self._state_lock:
            history_snapshot = list(self._history)
        return self.safebridge.build_activity_snapshot(
            session_summary=self.session_manager.compact_summary(),
            calm_summary=self.calm_workspace.state_summary(),
            winddown_summary=self.night_winddown.state_summary(),
            recent_history=history_snapshot,
        )
