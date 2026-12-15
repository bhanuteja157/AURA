"""Conversational Task Mode: natural voice/text approval, 7-state lifecycle, and dynamic sequencing."""

from __future__ import annotations

import re
import secrets
import threading
from dataclasses import dataclass, field
from typing import Any

from desktop_agent.executor import DesktopAutomationEngine
from desktop_agent.safety import (
    SafetyPolicyError,
    format_utc,
    utc_now,
    validate_and_summarize_proposal,
)
from desktop_agent.schemas import (
    ActionSpec,
    ProposedStepSummary,
    ProposeRequest,
    RiskLevel,
    StepExecutionResult,
    TaskAppendRequest,
    TaskDetailResponse,
    TaskListResponse,
    TaskProgress,
    TaskProposeRequest,
    TaskRespondRequest,
    TaskState,
)

_APPROVE_PATTERNS = re.compile(
    r"\b(?:yes|yeah|yep|sure|ok|okay|go ahead|please do|do it|sounds good|approve|approved|confirm|start|proceed)\b",
    re.IGNORECASE,
)
_DECLINE_PATTERNS = re.compile(
    r"\b(?:no|nope|nah|decline|don't|do not|skip|never mind|not now|reject)\b",
    re.IGNORECASE,
)
_PAUSE_PATTERNS = re.compile(
    r"\b(?:pause|hold on|wait|hang on|take a break|stop for a moment)\b",
    re.IGNORECASE,
)
_RESUME_PATTERNS = re.compile(
    r"\b(?:resume|continue|carry on|keep going|unpause)\b",
    re.IGNORECASE,
)
_CANCEL_PATTERNS = re.compile(
    r"\b(?:cancel|abort|stop everything|quit task|nevermind)\b",
    re.IGNORECASE,
)


def parse_conversational_decision(
    *,
    decision: str | None,
    utterance: str | None,
    current_state: TaskState,
) -> str:
    """Resolve natural language utterance or explicit decision without checkboxes."""
    if decision:
        return decision

    text = (utterance or "").strip()
    if not text:
        raise SafetyPolicyError(
            "Provide either a 'decision' or a natural 'utterance' (e.g., 'yes, go ahead', 'pause', 'resume', 'no').",
            code="MISSING_RESPONSE",
            status_code=400,
        )

    if _CANCEL_PATTERNS.search(text):
        return "cancel"
    if _PAUSE_PATTERNS.search(text):
        return "pause"
    if _RESUME_PATTERNS.search(text):
        return "resume" if current_state == TaskState.PAUSED else "approve"
    if _DECLINE_PATTERNS.search(text):
        return "decline" if current_state == TaskState.PROPOSED else "cancel"
    if _APPROVE_PATTERNS.search(text):
        return "approve"

    raise SafetyPolicyError(
        f"Could not understand response '{text}'. Try saying 'yes, go ahead', 'no thanks', 'pause', 'resume', or 'cancel'.",
        code="UNRECOGNIZED_UTTERANCE",
        status_code=400,
    )


@dataclass
class ConversationalTaskRecord:
    """Internal mutable state for a conversational multi-step task."""

    task_id: str
    proposal_id: str
    approval_token: str | None
    session_id: str
    source: str
    state: TaskState
    requires_approval: bool
    risk_level: RiskLevel
    human_summary: str
    voice_prompt: str
    display_text: str
    all_actions: list[ActionSpec]
    steps: list[ProposedStepSummary]
    next_step_index: int = 0
    results: list[StepExecutionResult] = field(default_factory=list)
    expires_in_seconds: int = 120
    created_at: str = ""
    updated_at: str = ""
    expires_at: str | None = None


class ConversationalTaskManager:
    """Manages conversational tasks across all 7 lifecycle states with dynamic sequencing."""

    def __init__(self, engine: DesktopAutomationEngine) -> None:
        self._engine = engine
        self._lock = threading.Lock()
        self._tasks: dict[str, ConversationalTaskRecord] = {}
        self._order: list[str] = []
        self._by_idempotency_key: dict[str, str] = {}

    def _to_response(self, rec: ConversationalTaskRecord, *, include_token: bool = True) -> TaskDetailResponse:
        total = len(rec.all_actions)
        completed = sum(1 for r in rec.results if r.status == "completed")
        current_idx = min(rec.next_step_index + 1, total) if total > 0 and rec.state in (TaskState.RUNNING, TaskState.PAUSED, TaskState.APPROVED) else completed
        percent = int(round((completed / total) * 100)) if total > 0 else 0
        current_label = (
            rec.steps[rec.next_step_index].description
            if 0 <= rec.next_step_index < len(rec.steps)
            else None
        )
        return TaskDetailResponse(
            task_id=rec.task_id,
            proposal_id=rec.proposal_id,
            approval_id=rec.proposal_id,
            approval_token=rec.approval_token if include_token else None,
            session_id=rec.session_id,
            source=rec.source,
            state=rec.state,
            requires_approval=rec.requires_approval,
            risk_level=rec.risk_level,
            human_summary=rec.human_summary,
            voice_prompt=rec.voice_prompt,
            display_text=rec.display_text,
            progress=TaskProgress(
                current_step=current_idx,
                total_steps=total,
                completed_steps=completed,
                percent=percent,
                current_action_label=current_label,
            ),
            steps=list(rec.steps),
            results=list(rec.results),
            expires_in_seconds=rec.expires_in_seconds,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            expires_at=rec.expires_at,
        )

    def propose_task(self, request: TaskProposeRequest) -> TaskDetailResponse:
        """Create a conversational task in 'proposed' state requiring explicit user approval."""
        propose_req = request.to_propose_request()
        actions, steps, risk_level, human_summary = validate_and_summarize_proposal(
            propose_req, self._engine.settings
        )
        if not self._engine.safebridge.allows_during_escalation(actions):
            raise SafetyPolicyError(
                "Urgent human-care escalation is active. Nonessential desktop tasks are blocked until escalation is resolved.",
                code="ESCALATION_ACTIVE",
                status_code=409,
            )

        clean_idem = request.idempotency_key.strip() if request.idempotency_key else None
        if clean_idem:
            with self._lock:
                existing_tid = self._by_idempotency_key.get(clean_idem)
                if existing_tid and existing_tid in self._tasks:
                    existing_rec = self._tasks[existing_tid]
                    if existing_rec.state in (TaskState.PROPOSED, TaskState.APPROVED, TaskState.PAUSED):
                        return self._to_response(existing_rec)
                    if existing_rec.state in (TaskState.RUNNING, TaskState.COMPLETED):
                        raise SafetyPolicyError(
                            f"Task with idempotency_key '{clean_idem}' was already executed (duplicate prevented).",
                            code="DUPLICATE_EXECUTION_PREVENTED",
                            status_code=409,
                            details={"task_id": existing_rec.task_id},
                        )

        stored = self._engine.proposals.create(
            session_id=propose_req.session_id,
            source=propose_req.source,
            actions=actions,
            steps=steps,
            risk_level=risk_level,
            human_summary=human_summary,
            idempotency_key=clean_idem,
        )

        now_iso = format_utc(stored.created_at)
        expires_iso = format_utc(stored.expires_at)
        voice_prompt = (
            f"I have a plan ready: {human_summary}. Say yes to go ahead, or no to skip."
        )
        display_text = f"Proposed ({len(steps)} step(s)): {human_summary}"

        rec = ConversationalTaskRecord(
            task_id=f"task_{secrets.token_hex(6)}",
            proposal_id=stored.proposal_id,
            approval_token=stored.approval_token,
            session_id=stored.session_id,
            source=stored.source,
            state=TaskState.PROPOSED,
            requires_approval=True,
            risk_level=risk_level,
            human_summary=human_summary,
            voice_prompt=voice_prompt,
            display_text=display_text,
            all_actions=list(actions),
            steps=list(steps),
            expires_in_seconds=self._engine.settings.token_ttl_seconds,
            created_at=now_iso,
            updated_at=now_iso,
            expires_at=expires_iso,
        )

        with self._lock:
            self._tasks[rec.task_id] = rec
            self._order.insert(0, rec.task_id)
            if clean_idem:
                self._by_idempotency_key[clean_idem] = rec.task_id

        self._engine.event_bus.emit(
            event_type="task_proposed",
            category="task_lifecycle",
            message=display_text,
            voice_text=voice_prompt,
            task_id=rec.task_id,
            session_id=rec.session_id,
            data={"risk_level": risk_level.value, "step_count": len(steps)},
        )
        return self._to_response(rec)

    def get_task(self, task_id: str) -> TaskDetailResponse:
        with self._lock:
            rec = self._tasks.get(task_id)
            if rec is None:
                raise SafetyPolicyError(
                    f"Task '{task_id}' was not found.",
                    code="TASK_NOT_FOUND",
                    status_code=404,
                )
            return self._to_response(rec)

    def list_tasks(self, limit: int = 25) -> TaskListResponse:
        with self._lock:
            items = [self._to_response(self._tasks[tid]) for tid in self._order[:limit]]
            active = next(
                (tid for tid in self._order if self._tasks[tid].state in (TaskState.RUNNING, TaskState.PAUSED)),
                None,
            )
        return TaskListResponse(active_task_id=active, count=len(items), tasks=items)

    def append_steps(self, task_id: str, request: TaskAppendRequest) -> TaskDetailResponse:
        """Dynamically append new validated steps; always requires fresh approval before execution."""
        with self._lock:
            rec = self._tasks.get(task_id)
            if rec is None:
                raise SafetyPolicyError(
                    f"Task '{task_id}' was not found.",
                    code="TASK_NOT_FOUND",
                    status_code=404,
                )
            if rec.state not in (TaskState.PROPOSED, TaskState.APPROVED, TaskState.PAUSED):
                raise SafetyPolicyError(
                    f"Cannot dynamically append steps while task is in state '{rec.state.value}'.",
                    code="INVALID_TASK_STATE",
                    status_code=409,
                )
            old_token = rec.approval_token
            session_id = rec.session_id
            source = rec.source
            existing_actions = list(rec.all_actions)
            next_idx = rec.next_step_index

        # Validate the newly added actions via safety engine.
        temp_req = ProposeRequest(
            session_id=session_id,
            source="ai_engine",
            goal=request.goal,
            actions=request.actions,
        )
        new_actions, _, _, new_summary = validate_and_summarize_proposal(
            temp_req, self._engine.settings
        )
        if not self._engine.safebridge.allows_during_escalation(new_actions):
            raise SafetyPolicyError(
                "Urgent human-care escalation is active. Cannot append nonessential steps until resolved.",
                code="ESCALATION_ACTIVE",
                status_code=409,
            )

        # Validate combined sequence length & rebuild step numbering cleanly.
        combined_actions = [*existing_actions, *new_actions]
        combined_req = ProposeRequest(
            session_id=session_id,
            source=source,  # type: ignore[arg-type]
            goal=request.goal,
            actions=combined_actions,
        )
        _, combined_steps, combined_risk, combined_summary = validate_and_summarize_proposal(
            combined_req, self._engine.settings
        )

        # Invalidate prior unconsumed token (if any) and issue a fresh 120s approval token for remaining steps.
        if old_token:
            try:
                self._engine.proposals.claim_for_decision(
                    approval_token=old_token,
                    approved=False,
                )
            except SafetyPolicyError:
                pass

        remaining_actions = combined_actions[next_idx:]
        remaining_steps = combined_steps[next_idx:]
        stored = self._engine.proposals.create(
            session_id=session_id,
            source=source,
            actions=remaining_actions,
            steps=remaining_steps,
            risk_level=combined_risk,
            human_summary=new_summary,
        )

        now_iso = format_utc(utc_now())
        voice_prompt = (
            f"I added {len(new_actions)} new step(s): {new_summary}. Would you like me to proceed?"
        )
        display_text = f"Updated plan (+{len(new_actions)} step(s)) awaiting approval: {new_summary}"

        with self._lock:
            rec.all_actions = combined_actions
            rec.steps = combined_steps
            rec.risk_level = combined_risk
            rec.human_summary = combined_summary
            rec.approval_token = stored.approval_token
            rec.proposal_id = stored.proposal_id
            rec.requires_approval = True
            rec.state = TaskState.PROPOSED
            rec.voice_prompt = voice_prompt
            rec.display_text = display_text
            rec.expires_at = format_utc(stored.expires_at)
            rec.updated_at = now_iso
            snapshot = self._to_response(rec)

        self._engine.event_bus.emit(
            event_type="task_steps_appended",
            category="task_lifecycle",
            message=display_text,
            voice_text=voice_prompt,
            task_id=rec.task_id,
            session_id=rec.session_id,
            data={"added_steps": len(new_actions), "total_steps": len(combined_actions)},
        )
        return snapshot

    def respond_to_task(self, task_id: str, request: TaskRespondRequest) -> TaskDetailResponse:
        """Handle conversational approve/decline/pause/resume/cancel without requiring checkboxes."""
        with self._lock:
            rec = self._tasks.get(task_id)
            if rec is None:
                raise SafetyPolicyError(
                    f"Task '{task_id}' was not found.",
                    code="TASK_NOT_FOUND",
                    status_code=404,
                )
            current_state = rec.state
            token = request.approval_token or rec.approval_token

        action = parse_conversational_decision(
            decision=request.decision,
            utterance=request.utterance,
            current_state=current_state,
        )

        if action == "pause":
            if current_state == TaskState.RUNNING:
                self._engine.request_pause()
                with self._lock:
                    rec.voice_prompt = "Pausing after the current step."
                    rec.display_text = "Pause requested..."
                    rec.updated_at = format_utc(utc_now())
                    return self._to_response(rec)
            if current_state == TaskState.APPROVED:
                with self._lock:
                    rec.state = TaskState.PAUSED
                    rec.voice_prompt = "Paused before starting. Say resume whenever you are ready."
                    rec.display_text = "Task paused before execution."
                    rec.updated_at = format_utc(utc_now())
                    snap = self._to_response(rec)
                self._engine.event_bus.emit(
                    event_type="task_paused",
                    category="task_lifecycle",
                    message=snap.display_text,
                    voice_text=snap.voice_prompt,
                    task_id=rec.task_id,
                    session_id=rec.session_id,
                )
                return snap
            raise SafetyPolicyError(
                f"Cannot pause task in state '{current_state.value}'.",
                code="INVALID_TASK_STATE",
                status_code=409,
            )

        if action == "decline":
            if current_state != TaskState.PROPOSED:
                raise SafetyPolicyError(
                    f"Only proposed tasks can be declined (current state: '{current_state.value}').",
                    code="INVALID_TASK_STATE",
                    status_code=409,
                )
            if token:
                self._engine.proposals.claim_for_decision(approval_token=token, approved=False)
            now_iso = format_utc(utc_now())
            with self._lock:
                rec.state = TaskState.DECLINED
                rec.approval_token = None
                rec.requires_approval = False
                rec.voice_prompt = "Okay, I won't make any changes."
                rec.display_text = f"Declined: {rec.human_summary}"
                rec.updated_at = now_iso
                snap = self._to_response(rec)

            self._engine.record_history(
                proposal_id=rec.proposal_id,
                session_id=rec.session_id,
                source=rec.source,
                status="declined",
                risk_level=rec.risk_level,
                human_summary=rec.human_summary,
                step_count=len(rec.all_actions),
                completed_steps=0,
                created_at=rec.created_at,
                results=[],
            )
            self._engine.event_bus.emit(
                event_type="task_declined",
                category="task_lifecycle",
                message=snap.display_text,
                voice_text=snap.voice_prompt,
                task_id=rec.task_id,
                session_id=rec.session_id,
            )
            return snap

        if action == "cancel":
            if current_state == TaskState.RUNNING:
                self._engine.stop()
                with self._lock:
                    rec.voice_prompt = "Cancelling the running task now."
                    rec.display_text = "Cancellation requested..."
                    rec.updated_at = format_utc(utc_now())
                    return self._to_response(rec)
            if current_state in (TaskState.COMPLETED, TaskState.DECLINED, TaskState.CANCELLED):
                raise SafetyPolicyError(
                    f"Task is already finished (state: '{current_state.value}').",
                    code="INVALID_TASK_STATE",
                    status_code=409,
                )
            if token:
                try:
                    self._engine.proposals.claim_for_decision(approval_token=token, approved=False)
                except SafetyPolicyError:
                    pass
            now_iso = format_utc(utc_now())
            with self._lock:
                rec.state = TaskState.CANCELLED
                rec.approval_token = None
                rec.requires_approval = False
                rec.voice_prompt = "Cancelled the task cleanly."
                rec.display_text = f"Cancelled: {rec.human_summary}"
                rec.updated_at = now_iso
                snap = self._to_response(rec)

            self._engine.record_history(
                proposal_id=rec.proposal_id,
                session_id=rec.session_id,
                source=rec.source,
                status="cancelled",
                risk_level=rec.risk_level,
                human_summary=rec.human_summary,
                step_count=len(rec.all_actions),
                completed_steps=sum(1 for r in rec.results if r.status == "completed"),
                created_at=rec.created_at,
                results=rec.results,
            )
            self._engine.event_bus.emit(
                event_type="task_cancelled",
                category="task_lifecycle",
                message=snap.display_text,
                voice_text=snap.voice_prompt,
                task_id=rec.task_id,
                session_id=rec.session_id,
            )
            return snap

        if action == "approve":
            if current_state != TaskState.PROPOSED:
                if current_state == TaskState.PAUSED and not rec.requires_approval:
                    action = "resume"
                else:
                    raise SafetyPolicyError(
                        f"Task is in state '{current_state.value}' and cannot be approved again.",
                        code="INVALID_TASK_STATE",
                        status_code=409,
                    )

        if action == "approve":
            if not token:
                raise SafetyPolicyError(
                    "Approval token is required.",
                    code="INVALID_APPROVAL_TOKEN",
                    status_code=400,
                )
            if not self._engine.safebridge.allows_during_escalation(rec.all_actions[rec.next_step_index :]):
                raise SafetyPolicyError(
                    "Urgent human-care escalation is active. Nonessential task execution is blocked until resolved.",
                    code="ESCALATION_ACTIVE",
                    status_code=409,
                )
            self._engine.proposals.claim_for_decision(
                approval_token=token,
                approved=True,
                approval_id=request.approval_id,
            )
            with self._lock:
                rec.state = TaskState.APPROVED
                rec.approval_token = None
                rec.requires_approval = False
                rec.voice_prompt = "Approved. Starting now."
                rec.display_text = f"Approved: {rec.human_summary}"
                rec.updated_at = format_utc(utc_now())
            self._engine.event_bus.emit(
                event_type="task_approved",
                category="task_lifecycle",
                message=rec.display_text,
                voice_text=rec.voice_prompt,
                task_id=rec.task_id,
                session_id=rec.session_id,
            )
            return self._execute_from_current_index(rec)

        if action == "resume":
            with self._lock:
                if rec.state != TaskState.PAUSED:
                    raise SafetyPolicyError(
                        f"Only paused tasks can be resumed (current state: '{rec.state.value}').",
                        code="INVALID_TASK_STATE",
                        status_code=409,
                    )
                if rec.requires_approval:
                    raise SafetyPolicyError(
                        "Newly appended steps require explicit approval before resuming.",
                        code="APPROVAL_REQUIRED",
                        status_code=403,
                    )
                if not self._engine.safebridge.allows_during_escalation(rec.all_actions[rec.next_step_index :]):
                    raise SafetyPolicyError(
                        "Urgent human-care escalation is active. Nonessential task execution is blocked until resolved.",
                        code="ESCALATION_ACTIVE",
                        status_code=409,
                    )
                rec.state = TaskState.RUNNING
                rec.updated_at = format_utc(utc_now())
            return self._execute_from_current_index(rec)

        raise SafetyPolicyError(
            f"Unsupported task action: {action}",
            code="INVALID_DECISION",
            status_code=400,
        )

    def _execute_from_current_index(self, rec: ConversationalTaskRecord) -> TaskDetailResponse:
        """Execute remaining steps sequentially while supporting mid-flight pause and stop."""
        self._engine.acquire_execution_slot(rec.task_id)

        with self._lock:
            rec.state = TaskState.RUNNING
            rec.voice_prompt = f"Working on step {rec.next_step_index + 1} of {len(rec.all_actions)}."
            rec.display_text = f"Running step {rec.next_step_index + 1}/{len(rec.all_actions)}..."
            rec.updated_at = format_utc(utc_now())

        self._engine.event_bus.emit(
            event_type="task_running",
            category="task_lifecycle",
            message=rec.display_text,
            voice_text=rec.voice_prompt,
            task_id=rec.task_id,
            session_id=rec.session_id,
        )

        paused = False
        cancelled = False

        try:
            while rec.next_step_index < len(rec.all_actions):
                step_num = rec.next_step_index + 1
                step = rec.all_actions[rec.next_step_index]

                interrupt = self._engine.wait_or_interrupt(step.delay_seconds)
                if interrupt == "stop":
                    cancelled = True
                    rec.results.append(
                        StepExecutionResult(
                            step_index=step_num,
                            action_type=step.action_type,
                            status="cancelled",
                            message="Cancelled due to stop request.",
                        )
                    )
                    break

                if interrupt == "pause":
                    paused = True
                    break

                try:
                    msg, data = self._engine.execute_single_action(step)
                    rec.results.append(
                        StepExecutionResult(
                            step_index=step_num,
                            action_type=step.action_type,
                            status="completed",
                            message=msg,
                            data=data,
                        )
                    )
                    rec.next_step_index += 1
                    self._engine.event_bus.emit(
                        event_type="task_step_completed",
                        category="task_lifecycle",
                        message=f"Step {step_num}/{len(rec.all_actions)}: {msg}",
                        voice_text=msg,
                        task_id=rec.task_id,
                        session_id=rec.session_id,
                    )
                except SafetyPolicyError as exc:
                    rec.results.append(
                        StepExecutionResult(
                            step_index=step_num,
                            action_type=step.action_type,
                            status="failed",
                            message=exc.message,
                            data={"error_code": exc.code, **exc.details},
                        )
                    )
                    rec.next_step_index += 1
                except Exception as exc:  # pragma: no cover
                    rec.results.append(
                        StepExecutionResult(
                            step_index=step_num,
                            action_type=step.action_type,
                            status="failed",
                            message=f"Execution error: {exc}",
                        )
                    )
                    rec.next_step_index += 1
        finally:
            self._engine.release_execution_slot()

        now_iso = format_utc(utc_now())
        completed_count = sum(1 for r in rec.results if r.status == "completed")

        with self._lock:
            if cancelled:
                rec.state = TaskState.CANCELLED
                rec.voice_prompt = "Cancelled the task cleanly."
                rec.display_text = f"Cancelled at step {rec.next_step_index + 1}/{len(rec.all_actions)}."
                evt = "task_cancelled"
            elif paused:
                rec.state = TaskState.PAUSED
                rec.voice_prompt = (
                    f"Paused at step {completed_count} of {len(rec.all_actions)}. "
                    "Say resume whenever you are ready to continue."
                )
                rec.display_text = (
                    f"Paused ({completed_count}/{len(rec.all_actions)} completed)."
                )
                evt = "task_paused"
            else:
                rec.state = TaskState.COMPLETED
                last_msg = rec.results[-1].message if rec.results else "Finished."
                rec.voice_prompt = (
                    f"All {len(rec.all_actions)} steps finished. {last_msg}"
                )
                rec.display_text = (
                    f"Completed {completed_count}/{len(rec.all_actions)} step(s)."
                )
                evt = "task_completed"
            rec.updated_at = now_iso
            snap = self._to_response(rec)

        if rec.state in (TaskState.COMPLETED, TaskState.CANCELLED):
            self._engine.record_history(
                proposal_id=rec.proposal_id,
                session_id=rec.session_id,
                source=rec.source,
                status=rec.state.value,
                risk_level=rec.risk_level,
                human_summary=rec.human_summary,
                step_count=len(rec.all_actions),
                completed_steps=completed_count,
                created_at=rec.created_at,
                results=rec.results,
            )

        self._engine.event_bus.emit(
            event_type=evt,
            category="task_lifecycle",
            message=snap.display_text,
            voice_text=snap.voice_prompt,
            task_id=rec.task_id,
            session_id=rec.session_id,
        )
        return snap

    def cancel_non_running_tasks(self) -> None:
        """Mark proposed/approved/paused tasks cancelled during global emergency stop."""
        now_iso = format_utc(utc_now())
        with self._lock:
            for rec in self._tasks.values():
                if rec.state in (TaskState.PROPOSED, TaskState.APPROVED, TaskState.PAUSED):
                    rec.state = TaskState.CANCELLED
                    rec.approval_token = None
                    rec.requires_approval = False
                    rec.voice_prompt = "Task cancelled by stop request."
                    rec.display_text = f"Cancelled: {rec.human_summary}"
                    rec.updated_at = now_iso

    def active_summary(self) -> dict[str, Any] | None:
        """Return compact active/paused task info for /api/desktop/status."""
        with self._lock:
            for tid in self._order:
                rec = self._tasks[tid]
                if rec.state in (TaskState.PROPOSED, TaskState.APPROVED, TaskState.RUNNING, TaskState.PAUSED):
                    return {
                        "task_id": rec.task_id,
                        "state": rec.state.value,
                        "human_summary": rec.human_summary,
                        "completed_steps": sum(1 for r in rec.results if r.status == "completed"),
                        "total_steps": len(rec.all_actions),
                        "voice_prompt": rec.voice_prompt,
                    }
        return None
