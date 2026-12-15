"""Central AI orchestrator linking Gemini, mentoring, screenings, desktop tasks, and healthcare."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable

from ai_engine.config import (
    DEFAULT_BREAK_DURATION_MINUTES,
    DEFAULT_BREAK_RECOMMEND_MINUTES,
    HELPLINE_EMERGENCY,
    HELPLINE_TELE_MANAS,
    MAX_BREAK_RECOMMEND_MINUTES,
    MIN_BREAK_RECOMMEND_MINUTES,
    NON_CLINICAL_BOUNDARY,
)
from ai_engine.gemini_client import GeminiClient
from ai_engine.memory import AnonymousSession, AnonymousSessionMemory
from ai_engine.personalization import (
    LOCALIZED_MESSAGES,
    detect_bace_barriers,
    detect_language,
    infer_disc_communication_style,
)
from ai_engine.safety import (
    crisis_helpline_payload,
    detect_explicit_crisis,
    requests_diagnosis_or_medication,
)
from ai_engine.schemas import (
    DesktopTaskSummary,
    LanguageCode,
    ReferralRequest,
    ReferralResponse,
    RespondRequest,
    RespondResponse,
    SafeBridgeReferralPayload,
    ScreeningProgress,
    WaitMentoringRequest,
    WaitMentoringResponse,
)
from ai_engine.screenings import (
    INTAKE_STEPS,
    advance_screening_state,
    format_screening_prompt,
    parse_screening_answer,
    start_screening_state,
)

ALL_18_DESKTOP_ACTIONS: tuple[str, ...] = (
    "open_app",
    "open_website",
    "list_running_apps",
    "switch_window",
    "minimize_window",
    "restore_window",
    "capture_screenshot",
    "get_active_window",
    "inspect_folder",
    "read_document",
    "create_note",
    "create_study_schedule",
    "create_assignment_plan",
    "calm_minimize",
    "calm_restore",
    "cognitive_offload",
    "night_winddown",
    "revert_night_winddown",
)

_TASK_DECISION_RE = re.compile(
    r"\b(?:yes|yeah|yep|sure|ok|okay|go ahead|please do|do it|sounds good|approve|no|nope|decline|skip|pause|hold on|resume|continue|cancel|stop)\b",
    re.IGNORECASE,
)

_WAITING_STAGES: tuple[tuple[str, str, list[str]], ...] = (
    (
        "arrival_check_in",
        "Welcome. You've already done the hardest part by showing up today. How are you feeling while waiting?",
        ["What is the #1 thing you want your doctor to know today?"],
    ),
    (
        "calming_breath",
        "Waiting rooms can feel tense. Let's try 3 slow breaths together: in for 4 seconds, out for 6 seconds.",
        ["Would it help to mute noisy tabs or jot a quick note while you wait?"],
    ),
    (
        "barrier_support",
        "If anything feels confusing or intimidating about the visit, you can speak in your preferred language and ask questions anytime.",
        ["Is there anything making this appointment feel stressful—like cost, privacy, or uncertainty?"],
    ),
    (
        "doctor_prep",
        "Let's prepare 2 brief points you can share easily when called: 1) how your sleep and stress felt this week, and 2) what support feels most helpful.",
        ["Would you like me to save a calm prep note for your session?"],
    ),
    (
        "handoff_ready",
        "You're ready whenever your name is called. Keep your points simple, take your time, and ask for clarification anytime.",
        ["Ready to review your brief summary together?"],
    ),
)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _extract_desktop_intent(user_text: str) -> tuple[str, str | None, dict[str, Any], str] | None:
    """Detect natural-language desktop automation requests across all 18 safe actions."""
    t = user_text.lower()

    if any(k in t for k in ("restore calm", "bring back windows", "restore minimized windows", "restore my windows")):
        return "calm_restore", None, {}, "Restore windows minimized during Calm Workspace"

    if any(k in t for k in ("calm workspace", "minimize distractions", "distracting apps", "clear distractions", "too many tabs")):
        return "calm_minimize", None, {}, "Minimize distracting windows while preserving unsaved work"

    if any(k in t for k in ("revert wind down", "revert night", "restore brightness")):
        return "revert_night_winddown", None, {}, "Restore previous brightness and windows"

    if any(k in t for k in ("night wind down", "wind down", "dim screen", "lower brightness", "bedtime mode")):
        return "night_winddown", None, {"target_brightness": 30, "minimize_distractions": True}, "Apply reversible Night Wind-Down"

    if any(k in t for k in ("offload", "assignment", "homework", "15-minute", "15 minute", "break down my work", "overwhelmed with tasks", "overwhelmed with study")):
        folder = "desktop" if "desktop" in t else ("downloads" if "downloads" in t else "documents")
        return "cognitive_offload", folder, {}, f"Review '{folder}' read-only and create a 15-minute study plan"

    if "study schedule" in t or "create schedule" in t:
        return "create_study_schedule", "Calm Study Schedule", {"subjects": ["Focus Block 1", "Focus Block 2"], "focus_minutes": 35, "break_minutes": 5}, "Create a break-paced study schedule"

    if "assignment plan" in t:
        return "create_assignment_plan", "Assignment Plan", {}, "Create a structured assignment plan"

    if "create a note" in t or "save a note" in t or "take a note" in t:
        return "create_note", "AURA Reflection Note", {"content": user_text}, "Save a Markdown reflection note in your AURA workspace"

    if "screenshot" in t:
        return "capture_screenshot", None, {}, "Capture a local screenshot"

    if "running apps" in t or "what apps are open" in t or "list apps" in t:
        return "list_running_apps", None, {}, "List running desktop applications"

    if "active window" in t or "what window am i on" in t:
        return "get_active_window", None, {}, "Check the currently active foreground window"

    if "inspect folder" in t or "check downloads" in t or "check documents" in t:
        folder = "downloads" if "downloads" in t else ("desktop" if "desktop" in t else "documents")
        return "inspect_folder", folder, {}, f"Inspect approved folder '{folder}'"

    if "open " in t:
        for app_key, aliases in (
            ("calculator", ("calculator", "calc")),
            ("notepad", ("notepad",)),
            ("explorer", ("file explorer", "explorer")),
            ("chrome", ("chrome", "browser")),
            ("vscode", ("vs code", "vscode")),
        ):
            if any(a in t for a in aliases):
                return "open_app", app_key, {}, f"Open {app_key}"

        url_match = re.search(r"(https?://[^\s]+|\b(?:khanacademy\.org|wikipedia\.org|988lifeline\.org|nimhans\.ac\.in|who\.int|docs\.python\.org)\b[^\s]*)", user_text, re.I)
        if url_match:
            url = url_match.group(1)
            return "open_website", url, {}, f"Open approved website {url}"

    return None


class AURAOrchestrator:
    """Coordinates Gemini, screenings, personalization, desktop tasks, timers, and SafeBridge."""

    def __init__(
        self,
        *,
        gemini_client: GeminiClient | None = None,
        memory: AnonymousSessionMemory | None = None,
        desktop_engine: Any | None = None,
        task_manager: Any | None = None,
        healthcare_referral_handler: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        healthcare_bridge: dict[str, Any] | None = None,
    ) -> None:
        self.gemini = gemini_client or GeminiClient()
        self.memory = memory or AnonymousSessionMemory()
        self.desktop_engine = desktop_engine
        self.task_manager = task_manager
        self.healthcare_referral_handler = healthcare_referral_handler
        self.healthcare_bridge = healthcare_bridge

    def bind_desktop(self, engine: Any, task_manager: Any) -> None:
        """Attach in-process DesktopAutomationEngine and ConversationalTaskManager."""
        self.desktop_engine = engine
        self.task_manager = task_manager

    def bind_healthcare_referral(self, handler: Callable[[dict[str, Any]], dict[str, Any]] | None) -> None:
        """Attach optional in-process healthcare referral callback from Tarun's module."""
        self.healthcare_referral_handler = handler

    def bind_healthcare_bridge(self, bridge: dict[str, Any] | None) -> None:
        """Attach full in-process healthcare/SafeBridge bridge functions."""
        self.healthcare_bridge = bridge

    def _propose_desktop_action(
        self,
        *,
        session: AnonymousSession,
        action_type: str,
        target: str | None,
        params: dict[str, Any],
        goal: str,
    ) -> tuple[DesktopTaskSummary, list[dict[str, Any]]]:
        """Create an approval-gated desktop task proposal (never executes without explicit consent)."""
        raw_action = {"action_type": action_type, "target": target, "params": params}
        if self.task_manager is not None:
            from desktop_agent.safety import SafetyPolicyError
            from desktop_agent.schemas import TaskProposeRequest

            task_req = TaskProposeRequest(
                session_id=session.session_id,
                source="ai_engine",
                goal=goal,
                action_type=action_type,  # type: ignore[arg-type]
                target=target,
                params=params,
            )
            try:
                detail = self.task_manager.propose_task(task_req)
            except SafetyPolicyError as exc:
                summary = DesktopTaskSummary(
                    requires_approval=True,
                    state="blocked",
                    human_summary=exc.message,
                    voice_prompt=exc.message,
                    actions=[raw_action],
                )
                return summary, []

            session.pending_desktop_task_id = detail.task_id
            session.pending_approval_token = detail.approval_token
            summary = DesktopTaskSummary(
                task_id=detail.task_id,
                proposal_id=detail.proposal_id,
                approval_id=detail.approval_id,
                approval_token=detail.approval_token,
                state=detail.state.value,
                requires_approval=True,
                human_summary=detail.human_summary,
                voice_prompt=detail.voice_prompt,
                actions=[raw_action],
            )
            return summary, [raw_action]

        summary = DesktopTaskSummary(
            requires_approval=True,
            state="proposed",
            human_summary=goal,
            voice_prompt=f"I can {goal}. Would you like me to go ahead?",
            actions=[raw_action],
        )
        return summary, [raw_action]

    def _maybe_handle_pending_desktop_reply(
        self,
        session: AnonymousSession,
        user_text: str,
        language: LanguageCode,
    ) -> RespondResponse | None:
        """Handle natural yes/no/pause/resume/cancel replies to a pending desktop task."""
        if not session.pending_desktop_task_id or self.task_manager is None:
            return None
        if not _TASK_DECISION_RE.search(user_text):
            return None

        from desktop_agent.schemas import TaskRespondRequest

        try:
            task = self.task_manager.get_task(session.pending_desktop_task_id)
            if task.state.value not in ("proposed", "approved", "running", "paused"):
                session.pending_desktop_task_id = None
                session.pending_approval_token = None
                return None

            updated = self.task_manager.respond_to_task(
                session.pending_desktop_task_id,
                TaskRespondRequest(
                    utterance=user_text,
                    approval_token=session.pending_approval_token,
                ),
            )
        except Exception:
            return None

        if updated.state.value in ("completed", "declined", "cancelled"):
            session.pending_desktop_task_id = None
            session.pending_approval_token = None

        reply = updated.voice_prompt or updated.display_text
        self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
        return RespondResponse(
            session_id=session.session_id,
            reply_text=reply,
            voice_text=reply,
            language=language,
            intent=f"desktop_task_{updated.state.value}",
            risk_level="low",
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            desktop_task=DesktopTaskSummary(
                task_id=updated.task_id,
                proposal_id=updated.proposal_id,
                approval_id=updated.approval_id,
                state=updated.state.value,
                requires_approval=updated.requires_approval,
                human_summary=updated.human_summary,
                voice_prompt=updated.voice_prompt,
            ),
            model=self.gemini.model,
            timestamp=_utc_iso(),
        )

    def _handle_timer_controls(
        self,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> tuple[dict[str, Any] | None, RespondResponse | None]:
        """Integrate with Desktop Agent SessionManager for 30-45m breaks and 5-min break timer."""
        if self.desktop_engine is None:
            return None, None

        sm = self.desktop_engine.session_manager
        status = sm.get_status()
        lowered = user_text.lower()

        # 1. If break ended and conversation is paused waiting for patient response, resume now!
        if status.awaiting_patient_response:
            resumed = sm.respond(action="resume_conversation", response_text=user_text)
            timer_info = resumed.model_dump()
            # Continue processing user_text cleanly while attaching resumed session info!
            return timer_info, None

        # 2. Explicit timer commands via voice/text.
        timer_action: str | None = None
        if re.search(r"\b(?:start|take|begin)\s+(?:a\s+)?(?:\d+[ -]?min(?:ute)?\s+)?break\b|\b5[- ]?minute\s+break\b", lowered):
            timer_action = "start_break"
        elif re.search(r"\bpause\s+(?:the\s+)?(?:timer|break)\b", lowered):
            timer_action = "pause"
        elif re.search(r"\bresume\s+(?:the\s+)?(?:timer|break)\b", lowered):
            timer_action = "resume"
        elif re.search(r"\b(?:cancel|stop)\s+(?:the\s+)?(?:timer|break)\b", lowered):
            timer_action = "cancel"

        if timer_action:
            if status.state == "idle" and timer_action == "start_break":
                sm.start_session(
                    session_id=session.session_id,
                    recommend_break_after_minutes=DEFAULT_BREAK_RECOMMEND_MINUTES,
                    break_duration_minutes=DEFAULT_BREAK_DURATION_MINUTES,
                )
            updated = sm.control_timer(
                action=timer_action,
                duration_seconds=DEFAULT_BREAK_DURATION_MINUTES * 60 if timer_action == "start_break" else None,
            )
            msg = updated.voice_prompt or updated.display_text
            self.memory.append_turn(session.session_id, user_text=user_text, reply_text=msg)
            return updated.model_dump(), RespondResponse(
                session_id=session.session_id,
                reply_text=msg,
                voice_text=msg,
                language=language,
                intent=f"session_timer_{timer_action}",
                risk_level="low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                session_timer=updated.model_dump(),
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # 3. Auto-start session tracking on first interaction if idle.
        if status.state == "idle":
            rec_min = int(context.get("recommend_break_after_minutes", DEFAULT_BREAK_RECOMMEND_MINUTES))
            rec_min = max(MIN_BREAK_RECOMMEND_MINUTES, min(MAX_BREAK_RECOMMEND_MINUTES, rec_min))
            status = sm.start_session(
                session_id=session.session_id,
                recommend_break_after_minutes=rec_min,
                break_duration_minutes=DEFAULT_BREAK_DURATION_MINUTES,
            )

        return status.model_dump(), None

    def handle_turn(self, request: RespondRequest) -> RespondResponse:
        """Process one anonymous multilingual chat/voice turn end-to-end."""
        session = self.memory.get_or_create(request.session_id)
        language = detect_language(request.user_text, request.language)
        session.language = language
        session.disc_style = infer_disc_communication_style(request.user_text, session.disc_style)
        session.bace_barriers, barrier_tips = detect_bace_barriers(
            request.user_text, session.bace_barriers
        )

        # 1. Explicit Crisis Escalation (never inferred solely from screening score totals!)
        if detect_explicit_crisis(request.user_text):
            return self._trigger_crisis_response(session, request.user_text, language)

        # 2. Anti-diagnosis / anti-prescribing guardrail
        if requests_diagnosis_or_medication(request.user_text):
            reply = LOCALIZED_MESSAGES["non_diagnostic_boundary"][language]
            self.memory.append_turn(session.session_id, user_text=request.user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=language,
                intent="clinical_boundary",
                risk_level="low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # 3. Check conversational approval/pause/cancel for an existing pending desktop task
        pending_reply = self._maybe_handle_pending_desktop_reply(session, request.user_text, language)
        if pending_reply is not None:
            return pending_reply

        # 4. Intelligent session tracking & 5-min break timer integration
        timer_info, timer_reply = self._handle_timer_controls(
            session, request.user_text, request.context, language
        )
        if timer_reply is not None:
            return timer_reply

        # 4b. Connected Healthcare, SafeBridge, Check-in & Handoff PDF integration
        hc_reply = self._maybe_handle_healthcare_conversation(
            session, request.user_text, request.context, language, timer_info
        )
        if hc_reply is not None:
            return hc_reply

        # 5. Adaptive SafeBridge hospital waiting-room mentoring shortcut
        if request.context.get("waiting_room_mode") or any(
            k in request.user_text.lower() for k in ("waiting room", "hospital wait", "waiting for the doctor", "waiting to see")
        ):
            wm = self.waiting_mentoring(
                WaitMentoringRequest(
                    session_id=session.session_id,
                    minutes_waiting=int(request.context.get("minutes_waiting", 5)),
                    user_text=request.user_text,
                    language=language,
                )
            )
            return RespondResponse(
                session_id=session.session_id,
                reply_text=wm.reply_text,
                voice_text=wm.voice_text,
                language=language,
                intent="waiting_period_mentoring",
                risk_level="low",
                next_question=wm.next_question,
                disc_style=session.disc_style,
                bace_barriers=wm.bace_barriers,
                session_timer=timer_info,
                safebridge=wm.safebridge,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # 6. Optional PHQ-9 / GAD-7 Screening Flow (one question at a time)
        lowered = request.user_text.lower()
        if any(k in lowered for k in ("start phq", "phq-9", "phq9")):
            session.screening = start_screening_state("phq9")
            prompt = format_screening_prompt(session.screening, language)
            reply = f"Of course—this brief optional check-in is purely for reflection, not a diagnosis. {prompt}"
            self.memory.append_turn(session.session_id, user_text=request.user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=language,
                intent="screening_phq9",
                risk_level="low",
                next_question=session.screening.current_question,
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                screening=session.screening,
                session_timer=timer_info,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )
        if any(k in lowered for k in ("start gad", "gad-7", "gad7")):
            session.screening = start_screening_state("gad7")
            prompt = format_screening_prompt(session.screening, language)
            reply = f"Of course—this brief optional check-in is purely for reflection, not a diagnosis. {prompt}"
            self.memory.append_turn(session.session_id, user_text=request.user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=language,
                intent="screening_gad7",
                risk_level="low",
                next_question=session.screening.current_question,
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                screening=session.screening,
                session_timer=timer_info,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )
        if session.screening and session.screening.active:
            score_val = parse_screening_answer(request.user_text)
            if score_val is not None:
                return self._advance_screening(session, score_val, request.user_text, language, timer_info)

        # 7. Check for explicit desktop automation request (propose only, never bypass consent!)
        desktop_match = _extract_desktop_intent(request.user_text)
        desktop_summary: DesktopTaskSummary | None = None
        suggested_actions: list[dict[str, Any]] = []
        if desktop_match is not None:
            a_type, a_target, a_params, a_goal = desktop_match
            desktop_summary, suggested_actions = self._propose_desktop_action(
                session=session,
                action_type=a_type,
                target=a_target,
                params=a_params,
                goal=a_goal,
            )

        # 8. Call Gemini 4 Hydrogen (if API key configured) or structured empathetic fallback
        gemini_turn, interaction_id, gemini_used = self.gemini.generate_turn(
            user_text=request.user_text,
            language=language,
            disc_style=session.disc_style,
            bace_barriers=session.bace_barriers,
            available_desktop_actions=list(ALL_18_DESKTOP_ACTIONS),
            context=request.context,
            previous_interaction_id=session.previous_interaction_id,
        )

        # If Gemini recommended one of the 18 safe actions and we haven't created one yet, propose safely.
        if (
            gemini_turn is not None
            and desktop_summary is None
            and gemini_turn.recommended_desktop_action in ALL_18_DESKTOP_ACTIONS
        ):
            desktop_summary, suggested_actions = self._propose_desktop_action(
                session=session,
                action_type=gemini_turn.recommended_desktop_action,
                target=gemini_turn.recommended_target,
                params={},
                goal=f"AI suggested {gemini_turn.recommended_desktop_action}",
            )

        # Build fallback reply if Gemini isn't configured or offline
        if gemini_turn is not None:
            reply = gemini_turn.reply_text
            intent = gemini_turn.intent
            follow_up = gemini_turn.follow_up_question
        else:
            reply, intent, follow_up = self._local_empathetic_reply(
                session=session,
                user_text=request.user_text,
                language=language,
                barrier_tips=barrier_tips,
                desktop_summary=desktop_summary,
            )

        # Automatic break suggestion after 30-45 minutes active duration
        break_suggested = bool(
            (timer_info and timer_info.get("break_recommended"))
            or float(request.context.get("active_minutes", 0)) >= MIN_BREAK_RECOMMEND_MINUTES
        )
        if break_suggested and "break" not in reply.lower():
            break_note = "You've been focusing steadily for over 30 minutes—would you like to start a calm 5-minute break timer?"
            reply = f"{reply} {break_note}"
            if not follow_up:
                follow_up = break_note

        if desktop_summary is not None and desktop_summary.voice_prompt and desktop_summary.voice_prompt not in reply:
            reply = f"{reply} {desktop_summary.voice_prompt}"

        self.memory.append_turn(
            session.session_id,
            user_text=request.user_text,
            reply_text=reply,
            interaction_id=interaction_id,
        )

        return RespondResponse(
            session_id=session.session_id,
            reply_text=reply,
            voice_text=reply,
            language=language,
            intent=intent,
            risk_level="low",
            suggested_actions=suggested_actions,
            next_question=follow_up,
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            screening=session.screening,
            desktop_task=desktop_summary,
            session_timer=timer_info,
            gemini_used=gemini_used,
            model=self.gemini.model,
            timestamp=_utc_iso(),
        )

    def _trigger_crisis_response(
        self,
        session: AnonymousSession,
        user_text: str,
        language: LanguageCode,
    ) -> RespondResponse:
        """Escalate urgent distress to Tele-MANAS 14416 & 112 and interrupt desktop tasks."""
        msg = LOCALIZED_MESSAGES["crisis_support"][language]
        interrupted = False

        if self.desktop_engine is not None:
            from desktop_agent.schemas import SafeBridgeEscalationRequest

            esc = self.desktop_engine.trigger_urgent_escalation(
                SafeBridgeEscalationRequest(
                    session_id=session.session_id,
                    source="ai_engine",
                    severity="crisis",
                    reason="Explicit distress or self-harm expression detected in conversation",
                    helpline_info=f"Tele-MANAS: {HELPLINE_TELE_MANAS} | Emergency: {HELPLINE_EMERGENCY}",
                    pause_timers=True,
                )
            )
            interrupted = esc.escalation_active
            session.pending_desktop_task_id = None
            session.pending_approval_token = None

        hc_available = self.healthcare_referral_handler is not None
        referral_status = "standby_helpline_provided"
        if hc_available and self.healthcare_referral_handler is not None:
            try:
                self.healthcare_referral_handler(
                    {
                        "session_id": session.session_id,
                        "severity": "crisis",
                        "bace_barriers": list(session.bace_barriers),
                    }
                )
                referral_status = "escalated_to_healthcare"
            except Exception:
                referral_status = "healthcare_hook_error"

        self.memory.append_turn(session.session_id, user_text=user_text, reply_text=msg)
        return RespondResponse(
            session_id=session.session_id,
            reply_text=msg,
            voice_text=msg,
            language=language,
            intent="crisis_support",
            risk_level="crisis",
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            safebridge=SafeBridgeReferralPayload(
                escalated=True,
                severity="crisis",
                tele_manas_number=HELPLINE_TELE_MANAS,
                emergency_number=HELPLINE_EMERGENCY,
                healthcare_module_available=hc_available,
                referral_status=referral_status,
                bace_barriers=list(session.bace_barriers),
                guidance=msg,
                desktop_interrupted=interrupted,
            ),
            model=self.gemini.model,
            timestamp=_utc_iso(),
        )

    def _advance_screening(
        self,
        session: AnonymousSession,
        score_val: int,
        raw_text: str,
        language: LanguageCode,
        timer_info: dict[str, Any] | None,
    ) -> RespondResponse:
        """Advance PHQ-9/GAD-7 one question at a time without diagnosing or auto-escalating solely on score."""
        assert session.screening is not None
        updated, item9_endorsed = advance_screening_state(session.screening, score_val)
        session.screening = updated

        # Item 9 endorsement of self-harm thoughts warrants compassionate Tele-MANAS 14416/112 support.
        if item9_endorsed:
            return self._trigger_crisis_response(session, raw_text, language)

        if updated.completed:
            reply = (
                f"Thank you for completing the {updated.instrument.upper()} check-in. "
                f"Your self-reflection total is {updated.total_score}/{updated.max_score} ({updated.severity_band} range). "
                f"{NON_CLINICAL_BOUNDARY} Would you like stress/sleep tips or help connecting with a counselor?"
            )
            next_q = "Would you like stress/sleep tips or help connecting with a counselor?"
        else:
            prompt = format_screening_prompt(updated, language)
            reply = f"Got it, thank you. {prompt}"
            next_q = updated.current_question

        self.memory.append_turn(session.session_id, user_text=raw_text, reply_text=reply)
        return RespondResponse(
            session_id=session.session_id,
            reply_text=reply,
            voice_text=reply,
            language=language,
            intent=f"screening_{updated.instrument}",
            risk_level="low",
            next_question=next_q,
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            screening=updated,
            session_timer=timer_info,
            model=self.gemini.model,
            timestamp=_utc_iso(),
        )

    def _local_empathetic_reply(
        self,
        *,
        session: AnonymousSession,
        user_text: str,
        language: LanguageCode,
        barrier_tips: list[str],
        desktop_summary: DesktopTaskSummary | None,
    ) -> tuple[str, str, str | None]:
        """Generate personalized local empathetic guidance & one-question-at-a-time intake."""
        lowered = user_text.lower()
        parts: list[str] = []

        if any(w in lowered for w in ("sleep", "insomnia", "can't sleep", "night", "tired", "नींद", "ನಿದ್ರೆ", "నిద్ర", "தூக்கம்")):
            intent = "sleep_guidance"
            parts.append(LOCALIZED_MESSAGES["sleep_guidance"][language])
        elif any(w in lowered for w in ("stress", "anxious", "overwhelm", "panic", "worried", "तनाव", "ಒತ್ತಡ", "ఒత్తిడి", "மன அழுத்தம்")):
            intent = "stress_guidance"
            parts.append(LOCALIZED_MESSAGES["stress_guidance"][language])
        elif desktop_summary is not None:
            intent = "desktop_assistance"
            parts.append(LOCALIZED_MESSAGES["empathy_default"][language])
        else:
            intent = "mentoring_support"
            parts.append(LOCALIZED_MESSAGES["empathy_default"][language])

        if barrier_tips:
            parts.append(barrier_tips[0])

        # Record intake progression and pick at most ONE gentle follow-up question.
        follow_up: str | None = None
        if desktop_summary is None and session.intake_step_index < len(INTAKE_STEPS):
            step_key, step_prompts = INTAKE_STEPS[session.intake_step_index]
            if session.turn_count > 0:
                session.intake_answers[step_key] = user_text[:300]
                session.intake_step_index += 1
            if session.intake_step_index < len(INTAKE_STEPS):
                _, next_prompts = INTAKE_STEPS[session.intake_step_index]
                follow_up = next_prompts.get(language, next_prompts["en"])
                if session.disc_style == "D":
                    parts.append(follow_up)
                else:
                    parts.append(f"When you're ready: {follow_up}")

        return " ".join(parts), intent, follow_up

    def start_screening(self, session_id: str | None, instrument: str, language: LanguageCode) -> RespondResponse:
        session = self.memory.get_or_create(session_id)
        session.language = language
        session.screening = start_screening_state("gad7" if instrument == "gad7" else "phq9")
        prompt = format_screening_prompt(session.screening, language)
        reply = f"Let's take this slowly—one question at a time. {NON_CLINICAL_BOUNDARY} {prompt}"
        return RespondResponse(
            session_id=session.session_id,
            reply_text=reply,
            voice_text=reply,
            language=language,
            intent=f"screening_{session.screening.instrument}",
            risk_level="low",
            next_question=session.screening.current_question,
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            screening=session.screening,
            model=self.gemini.model,
            timestamp=_utc_iso(),
        )

    def answer_screening(self, session_id: str, answer_text: str, language: LanguageCode | None = None) -> RespondResponse:
        session = self.memory.get_or_create(session_id)
        lang = language or session.language
        if not session.screening or not session.screening.active:
            return self.start_screening(session.session_id, "phq9", lang)

        score_val = parse_screening_answer(answer_text)
        if score_val is None:
            prompt = format_screening_prompt(session.screening, lang)
            reply = f"I didn't quite catch a 0–3 rating. {prompt}"
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=lang,
                intent=f"screening_{session.screening.instrument}",
                risk_level="low",
                next_question=session.screening.current_question,
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                screening=session.screening,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )
        return self._advance_screening(session, score_val, answer_text, lang, None)

    def _maybe_handle_healthcare_conversation(
        self,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
        timer_info: dict[str, Any] | None,
    ) -> RespondResponse | None:
        """Route hospital discovery, simulated booking, SafeBridge, check-ins, and handoff PDF."""
        if not self.healthcare_bridge:
            return None

        t = user_text.lower()

        # A. Explicit patient approval for clinical handoff PDF
        if any(p in t for p in ("approve handoff", "approve clinical handoff", "generate handoff pdf", "export handoff pdf", "yes generate handoff")) or context.get("patient_approved_handoff") is True:
            screen_dict: dict[str, str] = {}
            if session.screening and session.screening.completed:
                screen_dict[session.screening.instrument.upper()] = (
                    f"{session.screening.total_score}/{session.screening.max_score} ({session.screening.severity_band})"
                )
            payload: dict[str, Any] = {
                "session_id": session.session_id,
                "patient_id": str(context.get("patient_id") or session.session_id),
                "patient_alias": str(context.get("patient_alias") or "Patient (Local Session)"),
                "patient_approved": True,
                "screening_results": screen_dict,
                "notes": str(context.get("notes") or "Generated with explicit patient consent via AURA chat."),
            }
            if session.pending_handoff_draft_id:
                payload["draft_id"] = session.pending_handoff_draft_id

            handoff = self.healthcare_bridge["create_clinical_handoff"](payload)
            session.pending_handoff_draft_id = None
            reply = (
                f"Your one-page clinical handoff PDF ({handoff['pdf_filename']}) is ready with your explicit approval. "
                f"You can download it at {handoff['download_url']}."
            )
            self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=language,
                intent="clinical_handoff_pdf",
                risk_level="low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                session_timer=timer_info,
                healthcare_data=handoff,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # B. Handoff preview (requires subsequent patient approval before PDF generation)
        if any(p in t for p in ("handoff preview", "prepare handoff", "prepare clinical handoff", "doctor summary preview")):
            preview = self.healthcare_bridge["create_handoff_preview"](
                {
                    "session_id": session.session_id,
                    "patient_id": str(context.get("patient_id") or session.session_id),
                    "patient_alias": str(context.get("patient_alias") or "Patient (Local Session)"),
                    "notes": "Draft created in conversation; awaiting patient approval.",
                }
            )
            session.pending_handoff_draft_id = preview["draft_id"]
            reply = (
                f"I've prepared an editable clinical handoff preview ({preview['draft_id']}) summarizing your check-ins and appointment status. "
                "Nothing will be exported until you explicitly say 'approve handoff' to generate the 1-page PDF."
            )
            self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=language,
                intent="clinical_handoff_preview",
                risk_level="low",
                next_question="Would you like to approve this handoff and generate the 1-page PDF?",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                session_timer=timer_info,
                healthcare_data=preview,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # C. Daily wellbeing check-in (via context["checkin"] or conversational phrase)
        if isinstance(context.get("checkin"), dict) or any(p in t for p in ("daily check-in", "daily checkin", "log check-in", "record check-in")):
            chk_ctx = dict(context.get("checkin") or {})
            mood_m = re.search(r"\bmood\s*[:=]?\s*(\d{1,2})\b", t)
            sleep_m = re.search(r"\bsleep\s*[:=]?\s*(\d+(?:\.\d+)?)\b", t)
            diff_m = re.search(r"\bdifficulty\s*[:=]?\s*(\d{1,2})\b", t)
            trend = "worsening" if "worsening" in t else ("improving" if "improving" in t else str(chk_ctx.get("difficulty_trend") or "stable"))
            checkin_payload = {
                "session_id": session.session_id,
                "patient_id": str(chk_ctx.get("patient_id") or context.get("patient_id") or session.session_id),
                "mood_score": int(chk_ctx.get("mood_score") or (mood_m.group(1) if mood_m else 5)),
                "sleep_hours": float(chk_ctx.get("sleep_hours") or (sleep_m.group(1) if sleep_m else 6.0)),
                "sleep_quality": int(chk_ctx.get("sleep_quality") or 3),
                "functional_difficulty": int(chk_ctx.get("functional_difficulty") or (diff_m.group(1) if diff_m else 5)),
                "difficulty_trend": trend,
                "symptom_notes": str(chk_ctx.get("symptom_notes") or user_text[:250]),
                "conversational_summary": user_text[:250],
                "language": language,
            }
            chk_res = self.healthcare_bridge["record_checkin"](checkin_payload)
            cue = chk_res["progress_tracking"]["conversational_followup_cue"]
            reply = f"I recorded your daily check-in (total check-ins: {chk_res['progress_tracking']['total_checkins']}). {cue}"
            risk = "urgent" if chk_res.get("escalation_required") else "low"
            self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=language,
                intent="healthcare_checkin",
                risk_level=risk,  # type: ignore[arg-type]
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                session_timer=timer_info,
                safebridge=(
                    SafeBridgeReferralPayload(
                        escalated=bool(chk_res.get("escalation_required")),
                        severity=risk,
                        tele_manas_number=HELPLINE_TELE_MANAS,
                        emergency_number=HELPLINE_EMERGENCY,
                        healthcare_module_available=True,
                        referral_status="checkin_recorded",
                        bace_barriers=list(session.bace_barriers),
                        guidance=cue,
                        desktop_interrupted=bool(chk_res.get("escalation_required")),
                    )
                ),
                healthcare_data=chk_res,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # D. Conversational SafeBridge activity state update (no checkboxes)
        if session.latest_safebridge_activity_id and any(
            p in t for p in ("accept activity", "complete activity", "done with activity", "skip activity", "decline activity")
        ):
            new_state = "accepted"
            if "complete" in t or "done" in t:
                new_state = "completed"
            elif "skip" in t:
                new_state = "skipped"
            elif "decline" in t:
                new_state = "declined"
            act_res = self.healthcare_bridge["update_activity_state"](
                session.latest_safebridge_activity_id,
                new_state,
                patient_feedback=user_text[:200],
            )
            reply = f"Updated your SafeBridge activity to '{new_state}' with zero checkboxes needed."
            self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=language,
                intent="safebridge_activity_updated",
                risk_level="low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                session_timer=timer_info,
                healthcare_data=act_res,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # E. Simulated appointment booking
        if any(p in t for p in ("book appointment", "schedule appointment", "simulate appointment", "book nimhans", "book ihbas", "book sangath")):
            provider_id = context.get("provider_id")
            if not provider_id:
                if "nimhans" in t:
                    provider_id = "prov_govt_nimhans"
                elif "ihbas" in t:
                    provider_id = "prov_govt_ihbas"
                elif "sangath" in t:
                    provider_id = "prov_ngo_sangath"
                else:
                    found = self.healthcare_bridge["discover_providers"](language=language)
                    provs = found.get("providers") or self.healthcare_bridge["discover_providers"]().get("providers", [])
                    provider_id = provs[0]["provider_id"] if provs else "prov_govt_nimhans"

            trend = "worsening" if "worsening" in t else str(context.get("difficulty_trend") or "stable")
            appt = self.healthcare_bridge["book_appointment"](
                {
                    "session_id": session.session_id,
                    "patient_id": str(context.get("patient_id") or session.session_id),
                    "provider_id": provider_id,
                    "consultation_mode": str(context.get("consultation_mode") or "in_person"),
                    "symptoms_summary": str(context.get("symptoms_summary") or user_text[:200]),
                    "difficulty_trend": trend,
                    "budget_max_inr": context.get("budget_max_inr"),
                }
            )
            reply = (
                f"Created a simulated appointment with {appt['provider']['name']} "
                f"(confirmation {appt['confirmation_code']}, scheduled {appt['scheduled_date']}, "
                f"wait {appt['waiting_period_days']} days) and activated SafeBridge plan {appt['safebridge_plan_id']}."
            )
            self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=language,
                intent="appointment_simulated",
                risk_level="urgent" if appt.get("escalation_required") else "low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                session_timer=timer_info,
                healthcare_data=appt,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # F. Hospital / provider discovery
        if any(p in t for p in ("find hospital", "find clinic", "show hospitals", "show providers", "low cost clinic", "affordable hospital", "nearby clinic", "mental health clinic")):
            city = None
            for cname in ("bengaluru", "delhi", "pune", "mumbai", "hyderabad", "goa"):
                if cname in t:
                    city = "New Delhi" if cname == "delhi" else cname.title()
                    break
            max_fee = 100 if any(w in t for w in ("free", "low cost", "affordable", "cheap")) else None
            res = self.healthcare_bridge["discover_providers"](city=city, max_fee=max_fee)
            provs = res.get("providers", [])
            if provs:
                top_names = ", ".join(f"{p['name']} (INR {p['fee_inr']}, {p['next_available_days']}d wait)" for p in provs[:3])
                reply = f"I found {len(provs)} simulated care options: {top_names}. Would you like to simulate booking one?"
            else:
                reply = "No matching simulated providers were found for those filters, or you can call Tele-MANAS at 14416 anytime."
            self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=reply,
                language=language,
                intent="hospital_discovery",
                risk_level="low",
                next_question="Would you like me to simulate booking one of these options?",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                session_timer=timer_info,
                healthcare_data=res,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # G. SafeBridge next waiting-period activity lookup
        if any(p in t for p in ("next safebridge", "safebridge activity", "waiting plan", "waiting activity")):
            wm = self.waiting_mentoring(
                WaitMentoringRequest(
                    session_id=session.session_id,
                    minutes_waiting=int(context.get("minutes_waiting", 5)),
                    user_text=user_text,
                    language=language,
                )
            )
            self.memory.append_turn(session.session_id, user_text=user_text, reply_text=wm.reply_text)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=wm.reply_text,
                voice_text=wm.voice_text,
                language=language,
                intent="safebridge_mentoring",
                risk_level="low",
                next_question=wm.next_question,
                disc_style=session.disc_style,
                bace_barriers=wm.bace_barriers,
                session_timer=timer_info,
                safebridge=wm.safebridge,
                healthcare_data=wm.healthcare_data,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        return None

    def waiting_mentoring(self, request: WaitMentoringRequest) -> WaitMentoringResponse:
        """Adaptive SafeBridge mentoring tailored to hospital waiting time, DB plan, and barriers."""
        session = self.memory.get_or_create(request.session_id)
        language = request.language or session.language
        if request.user_text:
            session.bace_barriers, tips = detect_bace_barriers(request.user_text, session.bace_barriers)
        else:
            tips = []

        if request.minutes_waiting <= 3:
            idx = 0
        elif request.minutes_waiting <= 10:
            idx = max(1, min(session.waiting_room_stage_index, 1))
        elif request.minutes_waiting <= 20:
            idx = 2
        elif request.minutes_waiting <= 35:
            idx = 3
        else:
            idx = 4

        stage_name, base_text, prep_prompts = _WAITING_STAGES[idx]
        session.waiting_room_stage_index = min(idx + 1, len(_WAITING_STAGES) - 1)

        if tips:
            base_text = f"{base_text} {tips[0]}"
        if request.appointment_label:
            base_text = f"[{request.appointment_label}] {base_text}"

        hc_next_data: dict[str, Any] | None = None
        if self.healthcare_bridge and "get_next_activity" in self.healthcare_bridge:
            try:
                hc_next_data = self.healthcare_bridge["get_next_activity"](session.session_id)
                next_act = hc_next_data.get("next_activity")
                if next_act:
                    session.latest_safebridge_activity_id = next_act.get("activity_id")
                conv_prompt = hc_next_data.get("conversation_prompt")
                if conv_prompt:
                    base_text = f"{base_text} SafeBridge today ({hc_next_data.get('days_remaining')}d left): {conv_prompt}"
            except Exception:
                hc_next_data = None

        return WaitMentoringResponse(
            session_id=session.session_id,
            stage=stage_name,  # type: ignore[arg-type]
            minutes_waiting=request.minutes_waiting,
            language=language,
            reply_text=base_text,
            voice_text=base_text,
            next_question=prep_prompts[0] if prep_prompts else None,
            bace_barriers=list(session.bace_barriers),
            doctor_prep_prompts=prep_prompts,
            safebridge=SafeBridgeReferralPayload(
                escalated=bool(hc_next_data and hc_next_data.get("escalation_required")),
                severity="urgent" if (hc_next_data and hc_next_data.get("escalation_required")) else "low",
                tele_manas_number=HELPLINE_TELE_MANAS,
                emergency_number=HELPLINE_EMERGENCY,
                healthcare_module_available=self.healthcare_referral_handler is not None or self.healthcare_bridge is not None,
                referral_status="waiting_mentoring_active",
                bace_barriers=list(session.bace_barriers),
                guidance=base_text,
            ),
            healthcare_data=hc_next_data,
            timestamp=_utc_iso(),
        )

    def refer_to_healthcare(self, request: ReferralRequest) -> ReferralResponse:
        """Connect with Tarun's healthcare module if mounted, or return Tele-MANAS 14416 guidance."""
        session = self.memory.get_or_create(request.session_id)
        language = request.language or session.language
        hc_available = self.healthcare_referral_handler is not None

        sanitized_summary = {
            "session_id": session.session_id,
            "language": language,
            "bace_barriers": list(session.bace_barriers),
            "reason": request.reason,
            "screening_completed": bool(session.screening and session.screening.completed),
            "screening_summary": (
                {
                    "instrument": session.screening.instrument,
                    "total_score": session.screening.total_score,
                    "severity_band": session.screening.severity_band,
                    "note": session.screening.non_diagnostic_note,
                }
                if request.consent_to_share_summary and session.screening and session.screening.completed
                else None
            ),
        }

        hc_response: dict[str, Any] | None = None
        if hc_available and self.healthcare_referral_handler is not None:
            hc_response = self.healthcare_referral_handler(sanitized_summary)
            status = "referred_to_healthcare_module"
            guidance = (
                "I've shared your consented non-diagnostic summary with the healthcare service to assist your referral. "
                f"You can also reach Tele-MANAS anytime at {HELPLINE_TELE_MANAS}."
            )
        else:
            status = "healthcare_module_unavailable_standby"
            guidance = (
                f"Healthcare referral module is not yet mounted, so no external record was sent. "
                f"For immediate human counseling, call Tele-MANAS at {HELPLINE_TELE_MANAS} (or emergency {HELPLINE_EMERGENCY})."
            )

        return ReferralResponse(
            session_id=session.session_id,
            healthcare_module_available=hc_available,
            referral_status=status,
            bace_barriers=list(session.bace_barriers),
            summary_shared=bool(hc_available and request.consent_to_share_summary),
            guidance=guidance,
            voice_text=guidance,
            healthcare_response=hc_response,
            timestamp=_utc_iso(),
        )
