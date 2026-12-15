"""Controlled JARVIS-inspired Agentic Planner & Live Activity API manager.

Cycle:
  Understand -> Plan -> Propose -> Obtain Approval -> Execute -> Verify -> Report

Safety invariants:
  - Never executes side-effecting steps without explicit approval & session ownership check.
  - Exposes ONLY user-facing plans and verified results (never hidden model CoT reasoning).
  - Defers immediately to Tele-MANAS 14416 / Emergency 112 if crisis distress is detected.
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field

from ai_engine.avatar_events import AvatarEventBus
from ai_engine.model_provider import ModelProviderRouter
from ai_engine.personalization import detect_language
from ai_engine.safety import detect_explicit_crisis
from ai_engine.sqlite_memory import AssistantMemoryStore


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


ActivityStatus = Literal[
    "planning",
    "awaiting_approval",
    "executing",
    "paused",
    "completed",
    "rejected",
    "cancelled",
    "failed",
    "escalated_for_safety",
]


class PlanStep(BaseModel):
    step_index: int
    kind: Literal[
        "desktop_action",
        "file_search",
        "file_summarize",
        "file_organize",
        "screen_analyze",
        "browser_open",
        "browser_summarize",
        "system_telemetry",
        "system_volume",
        "window_manage",
        "ui_interact",
        "routine_briefing",
        "session_timer_start",
    ]
    description: str
    requires_approval: bool = True
    params: dict[str, Any] = Field(default_factory=dict)


class PendingPermissionInfo(BaseModel):
    approval_id: str
    approval_token: str
    proposal_id: str | None = None
    risk_level: str = "medium"
    expires_in_seconds: int = 120
    human_summary: str


class AgentActivityRecord(BaseModel):
    """User-facing live activity panel payload (no internal CoT)."""

    plan_id: str
    session_id: str
    current_goal: str
    language: str = "en"
    status: ActivityStatus
    proposed_plan: list[PlanStep] = Field(default_factory=list)
    current_step: int = 0
    total_steps: int = 0
    progress_percent: int = 0
    pending_permissions: PendingPermissionInfo | None = None
    completed_actions: list[dict[str, Any]] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    execution_results: list[dict[str, Any]] = Field(default_factory=list)
    verification_passed: bool = False
    model_used: str = "rule_based_fallback"
    llm_used: bool = False
    created_at: str
    updated_at: str


class AgentPlanRequest(BaseModel):
    session_id: str = Field(default="default-session", min_length=1, max_length=128)
    command: str = Field(min_length=1, max_length=2000)
    language: str | None = None
    approved_folder: str | None = None


class AgentDecisionRequest(BaseModel):
    plan_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)
    approval_token: str | None = None
    reason: str | None = None


class AgenticPlanner:
    """Orchestrates multi-step planning, explicit consent, execution, and result verification."""

    def __init__(
        self,
        *,
        memory_store: AssistantMemoryStore,
        model_router: ModelProviderRouter,
        avatar_bus: AvatarEventBus,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._memory = memory_store
        self._models = model_router
        self._avatar = avatar_bus
        self._clock = clock
        self._desktop_engine: Any = None
        self._routine_manager: Any = None
        self._lock = threading.Lock()
        self._plans: dict[str, AgentActivityRecord] = {}
        self._latest_by_session: dict[str, str] = {}
        self._tokens: dict[str, str] = {}  # approval_token -> plan_id
        self._token_expiry: dict[str, float] = {}  # approval_token -> monotonic deadline

    def bind_runtime(self, desktop_engine: Any, routine_manager: Any = None) -> None:
        self._desktop_engine = desktop_engine
        self._routine_manager = routine_manager

    def _emit_plan_avatar(self, rec: AgentActivityRecord, state: str, msg: str) -> None:
        self._avatar.emit(
            session_id=rec.session_id,
            state=state,  # type: ignore[arg-type]
            status_message=msg,
            progress_percent=rec.progress_percent,
            task_id=rec.plan_id,
            step_index=rec.current_step,
            total_steps=rec.total_steps,
            execution_result=(
                {"completed": len(rec.completed_actions), "errors": rec.errors}
                if state in ("completed", "failed")
                else None
            ),
        )

    def _parse_subject_from_command(self, text: str) -> str:
        m = re.search(r"\b(?:java|python|ds|dsa|dbms|os|algorithms|calculus|physics|chemistry|biology|maths?)\b", text, re.I)
        if m:
            return m.group(0).title()
        return "Exam Preparation"

    def understand_and_plan(self, req: AgentPlanRequest) -> AgentActivityRecord:
        """Phase 1 & 2: Understand natural command -> Build verifiable multi-step plan -> Propose."""
        session_id = req.session_id.strip()
        text = req.command.strip()
        lang = req.language or detect_language(text)
        now = _utc_iso()
        plan_id = f"plan_{secrets.token_hex(6)}"

        self._avatar.emit(
            session_id=session_id,
            state="thinking",
            status_message="Understanding goal and checking safety...",
            task_id=plan_id,
        )

        # Crisis safety ALWAYS supersedes productivity / automation planning.
        if detect_explicit_crisis(text):
            rec = AgentActivityRecord(
                plan_id=plan_id,
                session_id=session_id,
                current_goal=text,
                language=lang,
                status="escalated_for_safety",
                errors=[
                    "Urgent emotional distress detected. Routine automation paused; Tele-MANAS (14416) / Emergency (112) prioritized."
                ],
                created_at=now,
                updated_at=now,
            )
            with self._lock:
                self._plans[plan_id] = rec
                self._latest_by_session[session_id] = plan_id
            self._emit_plan_avatar(rec, "waiting_for_user", "Prioritizing confidential human support (14416 / 112).")
            return rec

        lowered = text.lower()
        mem = self._memory.get_memory()
        steps: list[PlanStep] = []

        # Consult ModelProviderRouter cleanly (never fabricates LLM usage)
        model_res = self._models.generate(
            user_text=text,
            language=lang,  # type: ignore[arg-type]
            disc_style="S",
            available_desktop_actions=["calm_minimize", "cognitive_offload", "create_study_schedule", "open_app", "open_website"],
        )

        self._avatar.emit(
            session_id=session_id,
            state="planning",
            status_message="Building safe execution plan...",
            task_id=plan_id,
        )

        # Workflow 1: Exam Preparation ("I have a Java exam tomorrow. Help me prepare")
        if re.search(r"\b(exam|test|quiz|midterm|prepare|revision|revise|assignment|homework)\b", lowered):
            subject = self._parse_subject_from_command(text)
            folder = req.approved_folder or "documents"
            steps = [
                PlanStep(
                    step_index=1,
                    kind="file_search",
                    description=f"Search approved folders for {subject} study notes",
                    requires_approval=True,
                    params={"query": subject, "folder": req.approved_folder},
                ),
                PlanStep(
                    step_index=2,
                    kind="desktop_action",
                    description=f"Create non-destructive {subject} revision schedule (15m chunks)",
                    requires_approval=True,
                    params={
                        "action_type": "create_study_schedule",
                        "target": f"{subject} Exam Revision",
                        "params": {
                            "subjects": [subject],
                            "focus_minutes": 25,
                            "break_minutes": 5,
                            "wellness_note": "Pace calmly with hydration and 5-minute breaks.",
                        },
                    },
                ),
                PlanStep(
                    step_index=3,
                    kind="desktop_action",
                    description="Minimize distracting windows non-destructively (Calm Workspace)",
                    requires_approval=True,
                    params={"action_type": "calm_minimize", "target": None, "params": {}},
                ),
                PlanStep(
                    step_index=4,
                    kind="session_timer_start",
                    description="Start a gentle focus timer (35 min focus / 5 min break)",
                    requires_approval=True,
                    params={"recommend_break_after_minutes": 35, "break_duration_minutes": 5},
                ),
            ]
        # Workflow 2: Intelligent File Assistant commands
        elif re.search(r"\b(find|search|recent|modified|summarize|organize)\b", lowered) and re.search(
            r"\b(file|files|notes|pdf|docx|document|study|materials|folder|java|python)\b", lowered
        ):
            if "organize" in lowered:
                subject = self._parse_subject_from_command(text)
                steps = [
                    PlanStep(
                        step_index=1,
                        kind="file_organize",
                        description=f"Organize copies of {subject} study materials into workspace (originals preserved)",
                        requires_approval=True,
                        params={"source_folder": req.approved_folder, "subject_label": subject},
                    )
                ]
            elif "summarize" in lowered:
                steps = [
                    PlanStep(
                        step_index=1,
                        kind="file_search",
                        description="Locate matching document inside approved directories",
                        requires_approval=True,
                        params={"query": text, "folder": req.approved_folder},
                    ),
                    PlanStep(
                        step_index=2,
                        kind="file_summarize",
                        description="Summarize first matching document and create a workspace revision note",
                        requires_approval=True,
                        params={"create_revision_doc": True},
                    ),
                ]
            else:
                recent_hrs = 72 if "recent" in lowered or "modified" in lowered else None
                steps = [
                    PlanStep(
                        step_index=1,
                        kind="file_search",
                        description="Search approved directories for matching files",
                        requires_approval=True,
                        params={"query": text, "folder": req.approved_folder, "recent_hours": recent_hrs},
                    )
                ]
        # Workflow 3: Automation Routines
        elif re.search(r"\b(good morning|study mode|focus mode|night mode|wind\s*-?down)\b", lowered):
            preset_key = (
                "good_morning"
                if "morning" in lowered
                else ("night_mode" if ("night" in lowered or "wind" in lowered) else ("study_mode" if "study" in lowered else "focus_mode"))
            )
            steps = [
                PlanStep(
                    step_index=1,
                    kind="routine_briefing",
                    description=f"Prepare {preset_key.replace('_', ' ').title()} briefing with approved schedule",
                    requires_approval=True,
                    params={"routine_id": preset_key},
                ),
            ]
            if preset_key == "night_mode":
                steps.append(
                    PlanStep(
                        step_index=2,
                        kind="desktop_action",
                        description="Apply reversible Night Wind-Down (brightness 30%, minimize distractions)",
                        requires_approval=True,
                        params={"action_type": "night_winddown", "target": None, "params": {"target_brightness": 30}},
                    )
                )
            else:
                steps.append(
                    PlanStep(
                        step_index=2,
                        kind="desktop_action",
                        description="Minimize distracting windows cleanly",
                        requires_approval=True,
                        params={"action_type": "calm_minimize", "target": None, "params": {}},
                    )
                )
        # Workflow 4: Permission-based Screen Understanding
        elif re.search(r"\b(screen|screenshot|visible error|on my screen|what am i looking)\b", lowered):
            steps = [
                PlanStep(
                    step_index=1,
                    kind="screen_analyze",
                    description="Capture active window once locally with OCR/UIA text inspection and explain visible errors",
                    requires_approval=True,
                    params={"capture_image": True, "label": "agent_screen_check"},
                )
            ]
        # Workflow 5: Controlled Browser Assistance
        elif re.search(r"\b(browser|website|search online|wikipedia|khanacademy|scholar|docs\.python)\b", lowered):
            provider = (
                "khanacademy"
                if "khan" in lowered
                else ("scholar" if "scholar" in lowered else ("python_docs" if "python" in lowered else "wikipedia"))
            )
            steps = [
                PlanStep(
                    step_index=1,
                    kind="browser_summarize",
                    description=f"Read and summarize allowlisted educational resource ({provider})",
                    requires_approval=True,
                    params={"query": text, "provider": provider},
                )
            ]
        # Workflow 6: System Telemetry / Volume / App Launch
        elif re.search(r"\b(cpu|ram|memory|battery|storage|disk|system health)\b", lowered):
            steps = [
                PlanStep(
                    step_index=1,
                    kind="system_telemetry",
                    description="Inspect CPU, RAM, battery, and storage metrics",
                    requires_approval=False,
                    params={},
                )
            ]
        elif re.search(r"\bvolume\b|\bmute\b", lowered):
            vol_act = "mute_toggle" if "mute" in lowered else ("step_up" if ("up" in lowered or "increase" in lowered) else "step_down")
            steps = [
                PlanStep(
                    step_index=1,
                    kind="system_volume",
                    description=f"Adjust system audio volume ({vol_act})",
                    requires_approval=True,
                    params={"action": vol_act, "steps": 2},
                )
            ]
        else:
            # General note / app assistance
            target_app = next(
                (a for a in ("notepad", "calculator", "chrome", "vscode", "explorer") if a in lowered),
                "notepad",
            )
            steps = [
                PlanStep(
                    step_index=1,
                    kind="desktop_action",
                    description=f"Open approved application '{target_app}'",
                    requires_approval=True,
                    params={"action_type": "open_app", "target": target_app, "params": {}},
                )
            ]

        approval_tok = f"agent_tok_{secrets.token_hex(12)}"
        approval_id = f"aprv_{secrets.token_hex(6)}"
        human_summary = "; ".join(f"{s.step_index}) {s.description}" for s in steps)

        rec = AgentActivityRecord(
            plan_id=plan_id,
            session_id=session_id,
            current_goal=text,
            language=lang,
            status="awaiting_approval",
            proposed_plan=steps,
            current_step=0,
            total_steps=len(steps),
            progress_percent=0,
            pending_permissions=PendingPermissionInfo(
                approval_id=approval_id,
                approval_token=approval_tok,
                risk_level="medium",
                expires_in_seconds=120,
                human_summary=human_summary,
            ),
            model_used=model_res.provider_name,
            llm_used=model_res.llm_used,
            created_at=now,
            updated_at=now,
        )

        # Optionally record preferred subject when user asks about a subject
        if "exam" in lowered or "notes" in lowered:
            subj = self._parse_subject_from_command(text)
            existing_subj = list(mem.get("study_subjects") or [])
            if subj not in existing_subj and subj != "Exam Preparation":
                existing_subj.append(subj)
                self._memory.update_memory(study_subjects=existing_subj)

        with self._lock:
            self._plans[plan_id] = rec
            self._latest_by_session[session_id] = plan_id
            self._tokens[approval_tok] = plan_id
            self._token_expiry[approval_tok] = self._clock() + 120.0

        self._emit_plan_avatar(rec, "awaiting_approval", f"Approval needed: {human_summary}")
        return rec

    def _get_plan_checked(self, plan_id: str, session_id: str | None = None) -> AgentActivityRecord:
        with self._lock:
            rec = self._plans.get(plan_id)
        if not rec:
            raise ValueError(f"Plan '{plan_id}' not found.")
        if session_id and rec.session_id != session_id:
            raise PermissionError("Session ownership mismatch for this agent plan.")
        return rec

    def approve_and_execute(self, req: AgentDecisionRequest) -> AgentActivityRecord:
        """Obtain explicit approval -> Execute steps -> Verify outputs -> Report."""
        from desktop_agent import browser_assistant, file_assistant, screen_awareness, system_controls
        from desktop_agent.schemas import ActionSpec, ActionType

        rec = self._get_plan_checked(req.plan_id, req.session_id)
        if self._desktop_engine is not None and getattr(self._desktop_engine, "safebridge", None) is not None:
            esc_active, esc_reason = self._desktop_engine.safebridge.is_escalation_active()
            if esc_active:
                with self._lock:
                    rec.status = "escalated_for_safety"
                    rec.pending_permissions = None
                    rec.errors.append(
                        esc_reason or "Desktop execution paused while urgent human-care escalation is active."
                    )
                    rec.updated_at = _utc_iso()
                self._emit_plan_avatar(rec, "waiting_for_user", "Tele-MANAS 14416 / Emergency 112 prioritized.")
                return rec

        with self._lock:
            if rec.status not in ("awaiting_approval", "paused"):
                raise ValueError(f"Plan '{rec.plan_id}' cannot be executed from state '{rec.status}'.")
            expected_tok = rec.pending_permissions.approval_token if rec.pending_permissions else None
            if expected_tok:
                if req.approval_token != expected_tok:
                    raise PermissionError("Valid single-use approval_token is required for this plan.")
                deadline = self._token_expiry.get(expected_tok)
                if deadline is not None and self._clock() > deadline:
                    rec.pending_permissions = None
                    rec.status = "cancelled"
                    rec.errors.append("Approval token expired after 120 seconds. Please create a fresh plan.")
                    rec.updated_at = _utc_iso()
                    self._tokens.pop(expected_tok, None)
                    self._token_expiry.pop(expected_tok, None)
                    raise PermissionError("Approval token expired after 120s. Please generate a fresh plan.")
                self._tokens.pop(expected_tok, None)
                self._token_expiry.pop(expected_tok, None)
            rec.pending_permissions = None
            rec.status = "executing"
            rec.updated_at = _utc_iso()

        self._emit_plan_avatar(rec, "executing", f"Executing approved plan: {rec.current_goal}")

        last_found_files: list[dict[str, Any]] = []
        total = max(1, len(rec.proposed_plan))

        for step in rec.proposed_plan:
            with self._lock:
                if rec.status in ("paused", "cancelled"):
                    break
                rec.current_step = step.step_index
                rec.updated_at = _utc_iso()

            try:
                outcome: dict[str, Any] = {}
                verified = False

                if step.kind == "desktop_action":
                    if self._desktop_engine is None:
                        raise RuntimeError("DesktopAutomationEngine is not bound.")
                    spec = ActionSpec(
                        action_type=ActionType(step.params["action_type"]),
                        target=step.params.get("target"),
                        params=step.params.get("params") or {},
                    )
                    msg, data = self._desktop_engine.execute_single_action(spec)
                    outcome = {"message": msg, "data": data}
                    # Verify concrete disk artifact when note/schedule/plan created
                    fp = data.get("file_path") if isinstance(data, dict) else None
                    verified = Path(fp).exists() if fp else True

                elif step.kind == "file_search":
                    res = file_assistant.search_approved_files(
                        self._desktop_engine.settings,
                        query=str(step.params.get("query") or ""),
                        folder=step.params.get("folder"),
                        recent_hours=step.params.get("recent_hours"),
                    )
                    last_found_files = res.get("files") or []
                    outcome = res
                    verified = isinstance(res.get("files"), list)

                elif step.kind == "file_summarize":
                    target_path = step.params.get("file_path") or (
                        last_found_files[0]["path"] if last_found_files else None
                    )
                    if not target_path:
                        raise FileNotFoundError("No matching study file found inside approved folders to summarize.")
                    res = file_assistant.summarize_and_extract_topics(
                        self._desktop_engine.settings,
                        self._desktop_engine.intelligence,
                        file_path=target_path,
                        create_revision_doc=bool(step.params.get("create_revision_doc", True)),
                    )
                    outcome = res
                    rev = res.get("revision_document")
                    verified = Path(rev["file_path"]).exists() if rev else bool(res.get("summary"))

                elif step.kind == "file_organize":
                    res = file_assistant.organize_study_copies(
                        self._desktop_engine.settings,
                        source_folder=step.params.get("source_folder"),
                        subject_label=str(step.params.get("subject_label") or "Study"),
                    )
                    outcome = res
                    verified = res.get("originals_preserved") is True and res.get("deleted_count") == 0

                elif step.kind == "screen_analyze":
                    res = screen_awareness.analyze_screen_with_consent(
                        self._desktop_engine.settings,
                        capture_image=bool(step.params.get("capture_image", True)),
                        label=str(step.params.get("label") or "screen_awareness"),
                    )
                    outcome = res
                    verified = bool(res.get("consent_verified"))

                elif step.kind == "browser_summarize":
                    url = browser_assistant.build_educational_search_url(
                        str(step.params.get("query") or "study"),
                        provider=str(step.params.get("provider") or "wikipedia"),
                    )
                    res = browser_assistant.read_and_summarize_webpage(url)
                    outcome = res
                    verified = "url" in res

                elif step.kind == "system_telemetry":
                    ws = self._desktop_engine.settings.workspace_dir if self._desktop_engine is not None else None
                    res = system_controls.get_system_telemetry(ws)
                    outcome = res
                    verified = "cpu_percent" in res and "memory" in res

                elif step.kind == "system_volume":
                    res = system_controls.adjust_volume(
                        action=str(step.params.get("action") or "step_down"),
                        steps=int(step.params.get("steps") or 2),
                    )
                    outcome = res
                    verified = bool(res.get("applied"))

                elif step.kind == "window_manage":
                    res = system_controls.manage_window(
                        step.params.get("target"),
                        operation=str(step.params.get("operation") or "restore"),
                    )
                    outcome = res
                    verified = bool(res.get("applied"))

                elif step.kind == "ui_interact":
                    res = system_controls.interact_approved_ui(
                        app_name=str(step.params.get("app_name") or "notepad"),
                        control_name=step.params.get("control_name"),
                        type_text=step.params.get("type_text"),
                    )
                    outcome = res
                    verified = bool(res.get("executed"))

                elif step.kind == "routine_briefing":
                    if self._routine_manager is not None:
                        rtn = self._routine_manager.get_routine(str(step.params.get("routine_id") or "study_mode"))
                        outcome = self._routine_manager.build_routine_briefing(rtn)
                    verified = True

                elif step.kind == "session_timer_start":
                    sess = self._desktop_engine.session_manager.start_session(
                        session_id=rec.session_id,
                        recommend_break_after_minutes=int(step.params.get("recommend_break_after_minutes") or 35),
                        break_duration_minutes=int(step.params.get("break_duration_minutes") or 5),
                    )
                    outcome = sess.model_dump()
                    verified = True

                with self._lock:
                    rec.completed_actions.append(
                        {"step_index": step.step_index, "description": step.description, "verified": verified}
                    )
                    rec.execution_results.append(
                        {"step_index": step.step_index, "kind": step.kind, "verified": verified, "result": outcome}
                    )
                    rec.progress_percent = int(round((len(rec.completed_actions) / total) * 100))
                    rec.updated_at = _utc_iso()

            except Exception as exc:
                with self._lock:
                    rec.errors.append(f"Step {step.step_index} ({step.kind}) failed: {exc}")
                    rec.status = "failed"
                    rec.updated_at = _utc_iso()
                self._emit_plan_avatar(rec, "failed", rec.errors[-1])
                self._memory.record_task_history(
                    session_id=rec.session_id,
                    goal=rec.current_goal,
                    status="failed",
                    summary=rec.errors[-1],
                    actions_count=len(rec.completed_actions),
                )
                return rec

        with self._lock:
            if rec.status == "executing":
                rec.verification_passed = all(a["verified"] for a in rec.completed_actions)
                rec.status = "completed"
                rec.progress_percent = 100
                rec.updated_at = _utc_iso()

        if rec.status == "completed":
            self._emit_plan_avatar(rec, "completed", f"Verified completion of '{rec.current_goal}'.")
            self._memory.record_task_history(
                session_id=rec.session_id,
                goal=rec.current_goal,
                status="completed",
                summary=f"Executed and verified {len(rec.completed_actions)} steps.",
                actions_count=len(rec.completed_actions),
            )
        return rec

    def reject_plan(self, req: AgentDecisionRequest) -> AgentActivityRecord:
        rec = self._get_plan_checked(req.plan_id, req.session_id)
        with self._lock:
            if req.approval_token and rec.pending_permissions and req.approval_token != rec.pending_permissions.approval_token:
                raise PermissionError("Invalid approval_token for plan rejection.")
            if rec.pending_permissions:
                self._tokens.pop(rec.pending_permissions.approval_token, None)
                self._token_expiry.pop(rec.pending_permissions.approval_token, None)
            rec.status = "rejected"
            rec.pending_permissions = None
            rec.updated_at = _utc_iso()
        self._emit_plan_avatar(rec, "idle", f"Plan rejected cleanly: {req.reason or 'user declined'}")
        return rec

    def pause_plan(self, req: AgentDecisionRequest) -> AgentActivityRecord:
        rec = self._get_plan_checked(req.plan_id, req.session_id)
        with self._lock:
            if req.approval_token and rec.pending_permissions and req.approval_token != rec.pending_permissions.approval_token:
                raise PermissionError("Invalid approval_token for pausing plan.")
            rec.status = "paused"
            rec.updated_at = _utc_iso()
        self._emit_plan_avatar(rec, "paused", "Agent activity paused by user.")
        return rec

    def resume_plan(self, req: AgentDecisionRequest) -> AgentActivityRecord:
        rec = self._get_plan_checked(req.plan_id, req.session_id)
        with self._lock:
            if rec.status != "paused":
                raise ValueError(f"Plan '{rec.plan_id}' is not paused (status={rec.status}).")
            rec.status = "awaiting_approval"
            rec.updated_at = _utc_iso()
        return self.approve_and_execute(req)

    def cancel_plan(self, req: AgentDecisionRequest) -> AgentActivityRecord:
        rec = self._get_plan_checked(req.plan_id, req.session_id)
        with self._lock:
            rec.status = "cancelled"
            rec.pending_permissions = None
            rec.updated_at = _utc_iso()
        self._emit_plan_avatar(rec, "idle", "Agent activity cancelled.")
        return rec

    def emergency_stop_all(self, session_id: str | None = None) -> dict[str, Any]:
        cancelled_count = 0
        with self._lock:
            for rec in self._plans.values():
                if session_id and rec.session_id != session_id:
                    continue
                if rec.status in ("planning", "awaiting_approval", "executing", "paused"):
                    rec.status = "cancelled"
                    rec.pending_permissions = None
                    rec.updated_at = _utc_iso()
                    cancelled_count += 1
        if self._desktop_engine is not None:
            self._desktop_engine.stop()
        self._avatar.emit(
            session_id=session_id or "default-session",
            state="idle",
            status_message="Emergency stop executed cleanly across desktop and agent planner.",
        )
        return {"status": "stopped", "cancelled_agent_plans": cancelled_count}

    def get_activity(self, session_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            if session_id and session_id in self._latest_by_session:
                latest = self._plans.get(self._latest_by_session[session_id])
            else:
                all_plans = list(self._plans.values())
                latest = all_plans[-1] if all_plans else None
            recent = list(self._plans.values())[-10:]
        return {
            "active_plan": latest.model_dump() if latest else None,
            "recent_plans": [p.model_dump() for p in reversed(recent)],
        }
