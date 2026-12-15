"""Central AI orchestrator linking Gemini, adaptive mentoring, multi-intent, voice permissions, and healthcare."""

from __future__ import annotations

import re
import time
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
from ai_engine.action_registry import ActionExecutionOutcome, WebsiteActionRegistry
from ai_engine.gemini_client import GeminiClient
from ai_engine.intent_router import IntentPlan, extract_structured_intent, has_contrast_topic_switch
from ai_engine.memory import AnonymousSession, AnonymousSessionMemory
from ai_engine.personalization import (
    LOCALIZED_MESSAGES,
    adapt_communication_style,
    classify_permission_utterance,
    detect_bace_barriers,
    detect_language,
    extract_emotional_and_stressor_signals,
    select_personalized_activity,
)
from ai_engine.safety import (
    contains_sensitive_patient_info,
    detect_explicit_crisis,
    requests_diagnosis_or_medication,
)
from ai_engine.schemas import (
    CloudConsentResponse,
    DesktopTaskSummary,
    LanguageCode,
    PendingConfirmationSummary,
    ReferralRequest,
    ReferralResponse,
    RespondRequest,
    RespondResponse,
    SafeBridgeReferralPayload,
    TtsRequest,
    TtsResponse,
    WaitMentoringRequest,
    WaitMentoringResponse,
    WebsiteUiAction,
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

_WAITING_STAGES: tuple[tuple[str, str, list[str]], ...] = (
    (
        "arrival_check_in",
        "Welcome. You've already done the hardest part by showing up today. How are you feeling while waiting?",
        ["What is the #1 thing you want your doctor to know today?"],
    ),
    (
        "calming_breath",
        "Waiting rooms can feel tense. Let's take two slow breaths together: in for 4 seconds, out for 6 seconds.",
        ["Would it help to clear distracting tabs or save a short note while you wait?"],
    ),
    (
        "barrier_support",
        "If anything feels confusing or intimidating about the visit, you can speak in your own language and ask questions anytime.",
        ["Is there anything making this visit feel stressful—like cost, privacy, or uncertainty?"],
    ),
    (
        "doctor_prep",
        "Let's keep 2 simple points ready: how your sleep and stress felt this week, and what support helps most.",
        ["Would you like me to save a brief prep note for your session?"],
    ),
    (
        "handoff_ready",
        "You're ready whenever you're called. Take your time, share your top two points, and ask for clarification anytime.",
        ["Ready to preview your 1-page clinical summary together?"],
    ),
)

_HEALTHCARE_TRIGGER_RE = re.compile(
    r"(?:\b(?:find\s+(?:a\s+|an\s+|affordable\s+)?(?:hospital|clinic)|show\s+(?:hospitals|providers)|low[- ]cost\s+clinic|affordable\s+(?:hospital|clinic)|nearby\s+clinic|mental\s+health\s+clinic|book\s+appointment|schedule\s+appointment|simulate\s+appointment|book\s+(?:nimhans|ihbas|sangath)|daily\s+check-?in|record\s+check-?in|log\s+check-?in|handoff|doctor\s+summary|next\s+safebridge|safebridge\s+activity|waiting\s+plan)\b|hospital\s+dikhao)",
    re.I,
)
_ACADEMIC_RE = re.compile(
    r"(?:\b(?:assignment|homework|exam|exams|study|syllabus|thesis|lab|deadline|backlog|class|classes|notes|schedule)\b|पढ़ाई|परीक्षा|పరీక్ష|ಪರೀಕ್ಷೆ|தேர்வு)",
    re.I,
)
_FOLLOWUP_RE = re.compile(
    r"^(?:what about|how about|and (?:tonight|tomorrow|sleep|exams?|that)?|another (?:one|tip|idea)|something else|more tips?|why\??|didn't help|already tried|tell me more|continue\??|next\??)\b",
    re.I,
)
_URL_CLEAN_RE = re.compile(r"/api/[^\s]+")
_BRACKET_TAG_RE = re.compile(r"\[[^\]]+\]\s*")

_CLARIFICATION_PROMPTS: dict[str, str] = {
    "desktop_app": "Which app would you like me to open—Calculator, Notepad, File Explorer, Chrome, or VS Code?",
    "timer_action": "Would you like me to start a 5-minute break, pause the timer, resume, or cancel it?",
    "general_action": "Just to make sure I help the right way—do you want support talking through stress, organizing a task on your desktop, or finding care options?",
}


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _to_voice_friendly(text: str) -> str:
    """Format spoken voice output smoothly without raw API URLs, brackets, or clutter."""
    cleaned = _BRACKET_TAG_RE.sub("", text)
    cleaned = _URL_CLEAN_RE.sub("the download button on screen", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _extract_desktop_intent(user_text: str) -> tuple[str, str | None, dict[str, Any], str] | None:
    """Detect natural-language desktop automation requests across all 18 safe actions."""
    t = user_text.lower()

    if any(k in t for k in ("restore calm", "bring back windows", "restore minimized windows", "restore my windows")):
        return "calm_restore", None, {}, "Restore windows minimized during Calm Workspace"

    if any(k in t for k in ("calm workspace", "calm my workspace", "minimize distractions", "distracting apps", "clear distractions", "too many tabs", "distracting tabs")):
        return "calm_minimize", None, {}, "Minimize distracting windows while preserving unsaved work"

    if any(k in t for k in ("revert wind down", "revert night", "restore brightness")):
        return "revert_night_winddown", None, {}, "Restore previous brightness and windows"

    if any(k in t for k in ("night wind down", "wind down", "dim screen", "lower brightness", "bedtime mode")):
        return "night_winddown", None, {"target_brightness": 30, "minimize_distractions": True}, "Apply reversible Night Wind-Down"

    if any(k in t for k in ("offload", "15-minute", "15 minute", "break down my work", "overwhelmed with tasks", "overwhelmed with study")) or (
        "assignment" in t and any(v in t for v in ("break", "chunk", "plan", "organize", "help", "overwhelmed"))
    ):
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

    if "open " in t or t in ("calculator", "calc", "notepad", "explorer", "chrome", "vscode", "vs code"):
        for app_key, aliases in (
            ("calculator", ("calculator", "calc")),
            ("notepad", ("notepad",)),
            ("explorer", ("file explorer", "explorer")),
            ("chrome", ("chrome", "browser")),
            ("vscode", ("vs code", "vscode")),
        ):
            if any(a in t for a in aliases):
                return "open_app", app_key, {}, f"Open {app_key}"

        url_match = re.search(
            r"(https?://[^\s]+|\b(?:khanacademy\.org|wikipedia\.org|988lifeline\.org|nimhans\.ac\.in|who\.int|docs\.python\.org)\b[^\s]*)",
            user_text,
            re.I,
        )
        if url_match:
            url = url_match.group(1)
            return "open_website", url, {}, f"Open approved website {url}"

    return None


def _detect_ambiguous_request(user_text: str, desktop_match: Any, has_healthcare: bool) -> str | None:
    """Identify underspecified requests that need clarification instead of guessing."""
    t = user_text.strip().lower()
    if desktop_match is not None or has_healthcare:
        return None
    if re.fullmatch(r"(?:open|launch|start)\s*(?:it|this|that|app|an app|something|please)?\.?", t):
        return "desktop_app"
    if re.search(r"\b(?:change|adjust|do something with)\s+(?:the\s+)?(?:timer|break)\b", t):
        return "timer_action"
    if re.fullmatch(r"(?:do that|fix it|help with that|handle this|do something)\.?", t):
        return "general_action"
    return None


class AURAOrchestrator:
    """Coordinates Gemini, adaptive screenings, personalization, multi-intent desktop/healthcare, and SafeBridge."""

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
        self.action_registry = WebsiteActionRegistry(healthcare_bridge=healthcare_bridge)

    def bind_desktop(self, engine: Any, task_manager: Any) -> None:
        self.desktop_engine = engine
        self.task_manager = task_manager

    def bind_healthcare_referral(self, handler: Callable[[dict[str, Any]], dict[str, Any]] | None) -> None:
        self.healthcare_referral_handler = handler

    def bind_healthcare_bridge(self, bridge: dict[str, Any] | None) -> None:
        self.healthcare_bridge = bridge
        self.action_registry.healthcare_bridge = bridge

    def set_cloud_consent(self, session_id: str, cloud_ai_consent: bool) -> CloudConsentResponse:
        """Record or revoke explicit informed patient consent for cloud AI calls."""
        session = self.memory.get_or_create(session_id)
        now = _utc_iso()
        session.cloud_ai_consent = cloud_ai_consent
        session.cloud_consent_recorded_at = now
        msg = (
            "Informed consent recorded. Consented AI turns can use Gemini (primary) with OpenAI fallback; credentials and desktop files remain blocked."
            if cloud_ai_consent
            else "Cloud AI consent revoked. All sensitive patient context stays strictly offline on this device."
        )
        return CloudConsentResponse(
            session_id=session.session_id,
            cloud_ai_consent=session.cloud_ai_consent,
            recorded_at=now,
            message=msg,
        )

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

    def _cancel_pending_desktop_task(self, session: AnonymousSession, reason: str) -> None:
        """Suspend or cancel an unrelated pending desktop proposal when the user changes topic."""
        task_id = session.pending_desktop_task_id
        session.pending_desktop_task_id = None
        session.pending_approval_token = None
        if not task_id or self.task_manager is None:
            return
        try:
            from desktop_agent.schemas import TaskRespondRequest

            self.task_manager.respond_to_task(
                task_id,
                TaskRespondRequest(decision="cancel", utterance=reason[:200]),
            )
        except Exception:
            pass

    def _maybe_handle_pending_desktop_reply(
        self,
        session: AnonymousSession,
        user_text: str,
        language: LanguageCode,
    ) -> RespondResponse | None:
        """Strictly validate conversational yes/no/pause/resume while yielding cleanly on topic switches."""
        if not session.pending_desktop_task_id or self.task_manager is None:
            return None

        # Language switch correction ("no, speak telugu") or explicit replacement command takes precedence.
        lowered = user_text.lower()
        if re.search(r"\b(?:no|actually)\s*,?\s*(?:speak|in|switch to)\s+(?:english|hindi|telugu|kannada|tamil)\b", lowered):
            return None

        # Check topic switches (e.g., "Okay, but I need to book a government hospital appointment")
        # BEFORE classifying words like "okay" as desktop approval!
        topic_plan = extract_structured_intent(
            user_text,
            language=language,
            discovered_provider_ids=session.discovered_provider_ids,
            pending_confirmation=session.pending_confirmation,
        )
        new_desktop_cmd = _extract_desktop_intent(user_text)
        has_topic_switch = (
            topic_plan.is_topic_switch
            or topic_plan.website_action is not None
            or (has_contrast_topic_switch(user_text) and new_desktop_cmd is not None)
            or (has_contrast_topic_switch(user_text) and len(lowered.split()) >= 5)
        )
        if has_topic_switch or (re.search(r"\b(?:no|instead|actually)\b", lowered) and new_desktop_cmd is not None):
            self._cancel_pending_desktop_task(
                session,
                reason="Topic switched to patient request while desktop approval was pending.",
            )
            return None

        decision = classify_permission_utterance(user_text)
        if decision == "unrelated":
            return None

        try:
            task = self.task_manager.get_task(session.pending_desktop_task_id)
            if task.state.value not in ("proposed", "approved", "running", "paused"):
                session.pending_desktop_task_id = None
                session.pending_approval_token = None
                return None

            if decision == "ambiguous":
                clarify = (
                    f"Just to be completely certain before acting on your screen: "
                    f"should I go ahead with '{task.human_summary}', or cancel it?"
                )
                self.memory.append_turn(session.session_id, user_text=user_text, reply_text=clarify)
                return RespondResponse(
                    session_id=session.session_id,
                    reply_text=clarify,
                    voice_text=_to_voice_friendly(clarify),
                    language=language,
                    intent="permission_clarification_needed",
                    detected_intents=["desktop_request", "clarification_needed"],
                    clarification_needed=True,
                    risk_level="low",
                    disc_style=session.disc_style,
                    bace_barriers=list(session.bace_barriers),
                    emotional_concerns=list(session.emotional_concerns),
                    practical_stressors=list(session.practical_stressors),
                    desktop_task=DesktopTaskSummary(
                        task_id=task.task_id,
                        proposal_id=task.proposal_id,
                        approval_id=task.approval_id,
                        approval_token=task.approval_token,
                        state=task.state.value,
                        requires_approval=True,
                        human_summary=task.human_summary,
                        voice_prompt=clarify,
                    ),
                    model=self.gemini.model,
                    timestamp=_utc_iso(),
                )

            from desktop_agent.schemas import TaskRespondRequest

            mapped_decision = {
                "approve": "approve",
                "reject": "decline",
                "pause": "pause",
                "resume": "resume",
            }[decision]
            updated = self.task_manager.respond_to_task(
                session.pending_desktop_task_id,
                TaskRespondRequest(
                    decision=mapped_decision,  # type: ignore[arg-type]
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
            voice_text=_to_voice_friendly(reply),
            language=language,
            intent=f"desktop_task_{updated.state.value}",
            detected_intents=["desktop_request"],
            risk_level="low",
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            emotional_concerns=list(session.emotional_concerns),
            practical_stressors=list(session.practical_stressors),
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

    def _resolve_pending_clarification(
        self,
        session: AnonymousSession,
        user_text: str,
    ) -> str:
        """Merge user's short follow-up answer with a pending clarification prompt cleanly."""
        pending = session.clarification_pending
        if not pending:
            return user_text
        session.clarification_pending = None
        kind = pending.get("kind")
        lowered = user_text.strip().lower()
        if kind == "desktop_app" and any(k in lowered for k in ("calculator", "calc", "notepad", "explorer", "chrome", "vscode", "vs code")):
            return f"open {lowered}"
        if kind == "timer_action":
            if any(k in lowered for k in ("start", "break", "5")):
                return "start a 5 minute break"
            if any(k in lowered for k in ("pause", "resume", "cancel", "stop")):
                word = next(w for w in ("pause", "resume", "cancel", "stop") if w in lowered)
                return f"{word} timer"
        return user_text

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

        if status.awaiting_patient_response:
            resumed = sm.respond(action="resume_conversation", response_text=user_text)
            return resumed.model_dump(), None

        timer_action: str | None = None
        if re.search(r"\b(?:start|take|begin)\s+(?:a\s+)?(?:\d+[ -]?min(?:ute)?\s+)?break\b|\b5[- ]?minute\s+break\b|\bromba\s+.*5\s+minute\s+break\b", lowered):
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
                voice_text=_to_voice_friendly(msg),
                language=language,
                intent=f"session_timer_{timer_action}",
                detected_intents=["timer_control"],
                risk_level="low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
                session_timer=updated.model_dump(),
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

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
        """Process one natural, multilingual, context-aware conversation turn."""
        t_start = time.perf_counter()
        session = self.memory.get_or_create(request.session_id)
        resolved_text = self._resolve_pending_clarification(session, request.user_text)

        if request.cloud_consent is not None:
            session.cloud_ai_consent = request.cloud_consent
            session.cloud_consent_recorded_at = _utc_iso()

        # Conversational informed consent grant/revocation (strict ambiguity rejection).
        lower_resolved = resolved_text.lower()
        if any(p in lower_resolved for p in ("consent to cloud ai", "allow cloud ai", "use cloud ai", "enable cloud ai")):
            perm = classify_permission_utterance(resolved_text.replace("cloud ai", ""))
            if "?" in resolved_text or perm == "ambiguous" or any(u in lower_resolved for u in ("maybe", "not sure", "should i")):
                clarify_c = "Cloud AI is always optional. Would you like to allow consented cloud AI, or keep everything strictly local on this device?"
                self.memory.append_turn(session.session_id, user_text=request.user_text, reply_text=clarify_c)
                return RespondResponse(
                    session_id=session.session_id,
                    reply_text=clarify_c,
                    voice_text=clarify_c,
                    language=session.language,
                    intent="consent_clarification_needed",
                    detected_intents=["clarification_needed"],
                    clarification_needed=True,
                    cloud_consent_granted=session.cloud_ai_consent,
                    cloud_consent_required=True,
                    model=self.gemini.model,
                    timestamp=_utc_iso(),
                )
            consent_res = self.set_cloud_consent(session.session_id, True)
            self.memory.append_turn(session.session_id, user_text=request.user_text, reply_text=consent_res.message)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=consent_res.message,
                voice_text=consent_res.message,
                language=session.language,
                intent="cloud_consent_granted",
                detected_intents=["privacy_consent"],
                cloud_consent_granted=True,
                provider_used="local_offline",
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )
        if any(p in lower_resolved for p in ("keep local only", "stay offline", "revoke cloud consent", "disable cloud ai", "no cloud")):
            consent_res = self.set_cloud_consent(session.session_id, False)
            self.memory.append_turn(session.session_id, user_text=request.user_text, reply_text=consent_res.message)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=consent_res.message,
                voice_text=consent_res.message,
                language=session.language,
                intent="cloud_consent_revoked",
                detected_intents=["privacy_consent"],
                cloud_consent_granted=False,
                provider_used="local_offline",
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        language = detect_language(
            resolved_text,
            request.language,
            prior_language=session.language,
        )
        session.language = language

        next_style, next_verbosity, style_note = adapt_communication_style(
            resolved_text,
            prior_style=session.disc_style,
            prior_verbosity=session.preferred_verbosity,
        )
        session.disc_style = next_style
        session.preferred_verbosity = next_verbosity
        if style_note and style_note not in session.style_feedback_notes:
            session.style_feedback_notes.append(style_note)

        session.bace_barriers, barrier_tips = detect_bace_barriers(resolved_text, session.bace_barriers)
        session.emotional_concerns, session.practical_stressors = extract_emotional_and_stressor_signals(
            resolved_text, session.emotional_concerns, session.practical_stressors
        )

        # 1. Explicit Crisis Escalation (never inferred solely from screening score totals)
        if detect_explicit_crisis(resolved_text):
            return self._trigger_crisis_response(session, resolved_text, language)

        # 2. Anti-diagnosis / anti-prescribing guardrail
        if requests_diagnosis_or_medication(resolved_text):
            reply = LOCALIZED_MESSAGES["non_diagnostic_boundary"][language]
            self.memory.append_turn(session.session_id, user_text=request.user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=_to_voice_friendly(reply),
                language=language,
                intent="clinical_boundary",
                detected_intents=["clinical_boundary"],
                risk_level="low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
                latency_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # 3. Conversational yes/no/pause/resume approval for open desktop tasks (with strict ambiguity guard)
        pending_reply = self._maybe_handle_pending_desktop_reply(session, resolved_text, language)
        if pending_reply is not None:
            pending_reply.latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            return pending_reply

        # 4. Intelligent session tracking & 5-min break timer controls
        timer_info, timer_reply = self._handle_timer_controls(session, resolved_text, request.context, language)
        if timer_reply is not None:
            timer_reply.latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            return timer_reply

        # 5. Compute structured intents and handle explicit screening / passive frequency replies cleanly.
        intent_plan = extract_structured_intent(
            resolved_text,
            language=language,
            context=request.context,
            discovered_provider_ids=session.discovered_provider_ids,
            pending_confirmation=session.pending_confirmation,
        )
        desktop_match = _extract_desktop_intent(resolved_text)
        has_healthcare_intent = bool(
            intent_plan.is_healthcare
            or isinstance(request.context.get("checkin"), dict)
            or request.context.get("patient_approved_handoff") is True
            or _HEALTHCARE_TRIGGER_RE.search(resolved_text)
            or (
                session.latest_safebridge_activity_id
                and any(p in resolved_text.lower() for p in ("accept activity", "complete activity", "done with activity", "skip activity", "decline activity"))
            )
        )
        has_academic_intent = bool(_ACADEMIC_RE.search(resolved_text))
        detected_intents = self._collect_detected_intents(
            resolved_text=resolved_text,
            desktop_match=desktop_match,
            has_healthcare=has_healthcare_intent,
            has_academic=has_academic_intent,
        )

        # Screening start or passive 0-3 answer (only when not issuing a healthcare/desktop/nav command).
        if intent_plan.website_action == "start_screening":
            resolved_for_screen = f"start {intent_plan.screening_instrument or 'phq9'}"
            screening_resp = self._maybe_handle_screening_turn(
                session,
                resolved_for_screen,
                request.user_text,
                language,
                timer_info,
                allow_passive_answer=False,
            )
            if screening_resp is not None:
                from ai_engine.schemas import WebsiteUiAction

                screening_resp.navigation_target = "talk"
                screening_resp.ui_actions = [
                    WebsiteUiAction(
                        action="start_screening",
                        target_page="talk",
                        params={"instrument": intent_plan.screening_instrument or "phq9"},
                        status="executed",
                        message="Started conversational self-reflection check-in.",
                    )
                ]
                screening_resp.latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                return screening_resp

        screening_resp = self._maybe_handle_screening_turn(
            session,
            resolved_text,
            request.user_text,
            language,
            timer_info,
            allow_passive_answer=not (has_healthcare_intent or desktop_match is not None or intent_plan.website_action is not None),
        )
        if screening_resp is not None:
            screening_resp.latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            return screening_resp

        # 6. Multi-intent / Structured Website Action / Healthcare / SafeBridge / Desktop routing

        # Handle combined Desktop + Healthcare request in one sentence seamlessly!
        if desktop_match is not None and has_healthcare_intent and self.healthcare_bridge:
            combo = self._handle_multi_intent_desktop_and_healthcare(
                session=session,
                user_text=resolved_text,
                context=request.context,
                language=language,
                timer_info=timer_info,
                desktop_match=desktop_match,
                detected_intents=detected_intents,
            )
            if combo is not None:
                combo.latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                return combo

        # Direct non-healthcare website navigation, Quick Cloak, and Wellbeing Resources work even if healthcare module is standalone
        if intent_plan.website_action in ("activate_quick_cloak", "navigate_page", "open_wellbeing_resource"):
            nav_outcome = self.action_registry.execute(
                plan=intent_plan,
                session=session,
                user_text=resolved_text,
                context=request.context,
                language=language,
            )
            if nav_outcome is not None:
                nav_resp = self._outcome_to_response(
                    outcome=nav_outcome,
                    session=session,
                    raw_user_text=request.user_text,
                    language=language,
                    timer_info=timer_info,
                    detected_intents=detected_intents,
                )
                nav_resp.latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                return nav_resp

        # Pure or primary Healthcare conversation flow (delegates discovery, booking, management, SafeBridge, handoff, check-ins)
        hc_reply = self._maybe_handle_healthcare_conversation(
            session,
            resolved_text,
            request.context,
            language,
            timer_info,
            detected_intents=detected_intents,
            intent_plan=intent_plan,
        )
        if hc_reply is not None:
            hc_reply.latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            return hc_reply

        # Ambiguity clarification before taking guesses on underspecified commands
        ambiguity_kind = _detect_ambiguous_request(resolved_text, desktop_match, has_healthcare_intent)
        if ambiguity_kind is not None:
            session.clarification_pending = {"kind": ambiguity_kind}
            clarify_q = _CLARIFICATION_PROMPTS[ambiguity_kind]
            self.memory.append_turn(session.session_id, user_text=request.user_text, reply_text=clarify_q)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=clarify_q,
                voice_text=clarify_q,
                language=language,
                intent="clarification_needed",
                detected_intents=["clarification_needed"],
                clarification_needed=True,
                next_question=clarify_q,
                risk_level="low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
                session_timer=timer_info,
                latency_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # SafeBridge waiting-room shortcut
        if request.context.get("waiting_room_mode") or any(
            k in resolved_text.lower() for k in ("waiting room", "hospital wait", "waiting for the doctor", "waiting to see")
        ):
            wm = self.waiting_mentoring(
                WaitMentoringRequest(
                    session_id=session.session_id,
                    minutes_waiting=int(request.context.get("minutes_waiting", 5)),
                    user_text=resolved_text,
                    language=language,
                )
            )
            self.memory.append_turn(session.session_id, user_text=request.user_text, reply_text=wm.reply_text)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=wm.reply_text,
                voice_text=wm.voice_text,
                language=language,
                intent="waiting_mentoring",
                detected_intents=detected_intents or ["healthcare_request"],
                risk_level="low",
                next_question=wm.next_question,
                disc_style=session.disc_style,
                bace_barriers=wm.bace_barriers,
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
                safebridge=wm.safebridge,
                healthcare_data=wm.healthcare_data,
                latency_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # Desktop proposal if explicitly matched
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

        # Informed Consent Gate before transmitting sensitive patient health context to cloud providers
        recent_summary = session.active_topic or (session.messages[-1]["text"][:100] if session.messages else None)
        is_sensitive_phi, sensitive_reasons = contains_sensitive_patient_info(
            resolved_text,
            request.context,
            has_recorded_clinical_data=bool(session.screening or session.intake_answers),
        )

        cloud_consent_required = False
        gemini_turn = None
        interaction_id: str | None = None
        gemini_used = False
        openai_used = False
        provider_used = "local_offline"
        model_used = self.gemini.model
        fallback_reason: str | None = None
        provider_latency: float | None = None

        if is_sensitive_phi and not session.cloud_ai_consent:
            cloud_consent_required = True
            provider_used = "local_offline_consent_required"
            fallback_reason = f"informed_consent_required:{','.join(sensitive_reasons)}"
        else:
            outcome = self.gemini.generate_turn_with_fallback(
                user_text=resolved_text,
                language=language,
                disc_style=session.disc_style,
                bace_barriers=session.bace_barriers,
                available_desktop_actions=list(ALL_18_DESKTOP_ACTIONS),
                context=request.context,
                previous_interaction_id=session.previous_interaction_id,
                emotional_concerns=session.emotional_concerns,
                practical_stressors=session.practical_stressors,
                verbosity=session.preferred_verbosity,
                recent_summary=recent_summary,
                history_messages=session.messages,
                allow_sensitive_patient_fields=session.cloud_ai_consent,
            )
            gemini_turn = outcome.turn
            interaction_id = outcome.interaction_id
            gemini_used = outcome.gemini_used
            openai_used = outcome.openai_used
            provider_used = outcome.provider_used
            model_used = outcome.model_used
            fallback_reason = outcome.fallback_reason
            provider_latency = outcome.latency_ms

        if (
            gemini_turn is not None
            and desktop_summary is None
            and gemini_turn.recommended_desktop_action in ALL_18_DESKTOP_ACTIONS
        ):
            ai_target = gemini_turn.recommended_target
            if (
                gemini_turn.recommended_desktop_action in ("cognitive_offload", "inspect_folder")
                and ai_target
                and ai_target.strip().lower() not in ("documents", "desktop", "downloads")
                and ("\\" not in ai_target and "/" not in ai_target)
            ):
                ai_target = "documents"
            cand_summary, cand_actions = self._propose_desktop_action(
                session=session,
                action_type=gemini_turn.recommended_desktop_action,
                target=ai_target,
                params={},
                goal=f"AI suggested {gemini_turn.recommended_desktop_action}",
            )
            if cand_summary.state != "blocked":
                desktop_summary = cand_summary
                suggested_actions = cand_actions

        personalized_act: str | None = None
        if gemini_turn is not None:
            reply = gemini_turn.reply_text
            intent = gemini_turn.intent
            follow_up = gemini_turn.follow_up_question
        else:
            reply, intent, follow_up, personalized_act = self._local_empathetic_reply(
                session=session,
                user_text=resolved_text,
                language=language,
                barrier_tips=barrier_tips,
                desktop_summary=desktop_summary,
                style_note=style_note,
                context=request.context,
            )
            if cloud_consent_required:
                reply = (
                    "Keeping your sensitive health details strictly private on this device (say 'allow cloud AI' if you ever want cloud guidance). "
                    + reply
                )

        # Break recommendation after 30-45 minutes active duration
        break_suggested = bool(
            (timer_info and timer_info.get("break_recommended"))
            or float(request.context.get("active_minutes", 0)) >= MIN_BREAK_RECOMMEND_MINUTES
        )
        if break_suggested and "break" not in reply.lower():
            break_note = "You've been focusing for over 30 minutes—would you like to start a calm 5-minute break timer?"
            reply = f"{reply} {break_note}"
            if not follow_up:
                follow_up = break_note

        if desktop_summary is not None and desktop_summary.voice_prompt and desktop_summary.voice_prompt not in reply:
            reply = f"{reply} {desktop_summary.voice_prompt}"

        navigation_target = None
        ui_actions_out: list[Any] = []
        action_results_out: list[dict[str, Any]] = []
        pending_conf_out = None
        healthcare_data_out = None

        if gemini_turn is not None:
            ai_plan = extract_structured_intent(
                resolved_text,
                language=language,
                context=request.context,
                discovered_provider_ids=session.discovered_provider_ids,
                pending_confirmation=session.pending_confirmation,
                ai_turn=gemini_turn,
            )
            if ai_plan.website_action or ai_plan.navigation_target:
                ai_outcome = self.action_registry.execute(
                    plan=ai_plan,
                    session=session,
                    user_text=resolved_text,
                    context=request.context,
                    language=language,
                )
                if ai_outcome is not None:
                    navigation_target = ai_outcome.navigation_target
                    ui_actions_out = ai_outcome.ui_actions
                    action_results_out = ai_outcome.action_results
                    pending_conf_out = ai_outcome.pending_confirmation
                    healthcare_data_out = ai_outcome.healthcare_data
                    if ai_outcome.failed or ai_outcome.healthcare_data is not None:
                        reply = ai_outcome.reply_text

        session.last_user_intent = intent
        self._update_active_topic(session, resolved_text, intent)
        self.memory.append_turn(
            session.session_id,
            user_text=request.user_text,
            reply_text=reply,
            interaction_id=interaction_id,
        )

        total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        return RespondResponse(
            session_id=session.session_id,
            reply_text=reply,
            voice_text=_to_voice_friendly(reply),
            language=language,
            intent=intent,
            detected_intents=detected_intents or [intent],
            risk_level="low",
            suggested_actions=suggested_actions,
            next_question=follow_up,
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            emotional_concerns=list(session.emotional_concerns),
            practical_stressors=list(session.practical_stressors),
            personalized_activity=personalized_act,
            screening=session.screening,
            desktop_task=desktop_summary,
            session_timer=timer_info,
            healthcare_data=healthcare_data_out,
            navigation_target=navigation_target,
            ui_actions=ui_actions_out,
            action_results=action_results_out,
            pending_confirmation=pending_conf_out,
            gemini_used=gemini_used,
            openai_used=openai_used,
            provider_used=provider_used,
            cloud_consent_granted=session.cloud_ai_consent,
            cloud_consent_required=cloud_consent_required,
            fallback_reason=fallback_reason,
            latency_ms=provider_latency if provider_latency is not None else total_ms,
            model=model_used,
            timestamp=_utc_iso(),
        )

    def _collect_detected_intents(
        self,
        *,
        resolved_text: str,
        desktop_match: Any,
        has_healthcare: bool,
        has_academic: bool,
    ) -> list[str]:
        intents: list[str] = []
        if any(tag in ("anxiety_worry", "overwhelm", "low_mood_sadness", "exhaustion_fatigue", "sleep_distress") for tag in extract_emotional_and_stressor_signals(resolved_text)[0]):
            intents.append("emotional_support")
        if has_academic:
            intents.append("academic_assistance")
        if desktop_match is not None:
            intents.append("desktop_request")
        if has_healthcare:
            intents.append("healthcare_request")
        if not intents:
            intents.append("general_conversation")
        return intents

    def _update_active_topic(self, session: AnonymousSession, user_text: str, intent: str) -> None:
        lowered = user_text.lower()
        if any(w in lowered for w in ("sleep", "insomnia", "night", "नींद", "నిద్ర", "ನಿದ್ರೆ", "தூக்கம்")):
            session.active_topic = "sleep"
        elif _ACADEMIC_RE.search(lowered):
            session.active_topic = "academics"
        elif any(w in lowered for w in ("hospital", "clinic", "appointment", "nimhans", "ihbas")):
            session.active_topic = "healthcare"
        elif intent == "stress_guidance" or "overwhelm" in session.emotional_concerns:
            session.active_topic = "stress"

    def _maybe_handle_screening_turn(
        self,
        session: AnonymousSession,
        resolved_text: str,
        raw_user_text: str,
        language: LanguageCode,
        timer_info: dict[str, Any] | None,
        *,
        allow_passive_answer: bool = True,
    ) -> RespondResponse | None:
        lowered = resolved_text.lower()
        for phrase_group, inst in (
            (("start phq", "phq-9", "phq9"), "phq9"),
            (("start gad", "gad-7", "gad7"), "gad7"),
        ):
            if any(k in lowered for k in phrase_group):
                session.screening = start_screening_state(inst)  # type: ignore[arg-type]
                prompt = format_screening_prompt(session.screening, language)
                reply = f"Of course—this optional check-in is only for self-reflection, not a diagnosis. {prompt}"
                self.memory.append_turn(session.session_id, user_text=raw_user_text, reply_text=reply)
                return RespondResponse(
                    session_id=session.session_id,
                    reply_text=reply,
                    voice_text=_to_voice_friendly(reply),
                    language=language,
                    intent=f"screening_{inst}",
                    detected_intents=["emotional_support"],
                    risk_level="low",
                    next_question=session.screening.current_question,
                    disc_style=session.disc_style,
                    bace_barriers=list(session.bace_barriers),
                    emotional_concerns=list(session.emotional_concerns),
                    practical_stressors=list(session.practical_stressors),
                    screening=session.screening,
                    session_timer=timer_info,
                    model=self.gemini.model,
                    timestamp=_utc_iso(),
                )

        if allow_passive_answer and session.screening and session.screening.active:
            score_val = parse_screening_answer(resolved_text)
            if score_val is not None:
                return self._advance_screening(session, score_val, raw_user_text, language, timer_info)
        return None

    def _outcome_to_response(
        self,
        *,
        outcome: ActionExecutionOutcome,
        session: AnonymousSession,
        raw_user_text: str,
        language: LanguageCode,
        timer_info: dict[str, Any] | None,
        detected_intents: list[str] | None = None,
        skip_memory_append: bool = False,
    ) -> RespondResponse:
        """Convert a verified WebsiteActionRegistry outcome into a standard RespondResponse."""
        self._update_active_topic(session, raw_user_text, outcome.intent_label)
        if not skip_memory_append:
            self.memory.append_turn(session.session_id, user_text=raw_user_text, reply_text=outcome.reply_text)

        sb_payload = None
        if outcome.navigation_target == "safebridge" or outcome.intent_label in (
            "appointment_simulated",
            "safebridge_plan_loaded",
            "appointment_rescheduled",
        ):
            sb_data = outcome.healthcare_data or {}
            has_plan = bool(sb_data.get("has_plan") or sb_data.get("safebridge_plan_id"))
            sb_payload = SafeBridgeReferralPayload(
                escalated=outcome.risk_level in ("urgent", "crisis"),
                severity="urgent" if outcome.risk_level == "urgent" else "low",
                tele_manas_number=HELPLINE_TELE_MANAS,
                emergency_number=HELPLINE_EMERGENCY,
                healthcare_module_available=self.healthcare_bridge is not None,
                referral_status="safebridge_active" if has_plan else "standby",
                bace_barriers=list(session.bace_barriers),
                guidance=outcome.reply_text[:280],
            )

        intents = list(detected_intents or [])
        if "healthcare_request" not in intents and outcome.navigation_target in ("care", "safebridge", "handoff"):
            intents.append("healthcare_request")
        if outcome.navigation_target == "cloak" and "privacy_cloak" not in intents:
            intents.append("privacy_cloak")

        return RespondResponse(
            session_id=session.session_id,
            reply_text=outcome.reply_text,
            voice_text=_to_voice_friendly(outcome.reply_text),
            language=language,
            intent=outcome.intent_label,
            detected_intents=intents or [outcome.intent_label],
            risk_level=outcome.risk_level,  # type: ignore[arg-type]
            next_question=outcome.next_question,
            clarification_needed=outcome.clarification_needed,
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            emotional_concerns=list(session.emotional_concerns),
            practical_stressors=list(session.practical_stressors),
            session_timer=timer_info,
            safebridge=sb_payload,
            healthcare_data=outcome.healthcare_data,
            navigation_target=outcome.navigation_target,
            ui_actions=outcome.ui_actions,
            action_results=outcome.action_results,
            pending_confirmation=outcome.pending_confirmation,
            model=self.gemini.model,
            timestamp=_utc_iso(),
        )

    def _handle_multi_intent_desktop_and_healthcare(
        self,
        *,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
        timer_info: dict[str, Any] | None,
        desktop_match: tuple[str, str | None, dict[str, Any], str],
        detected_intents: list[str],
    ) -> RespondResponse | None:
        """Fulfill a sentence combining e.g. emotional stress + desktop workspace + clinic search."""
        a_type, a_target, a_params, a_goal = desktop_match
        desktop_summary, suggested_actions = self._propose_desktop_action(
            session=session,
            action_type=a_type,
            target=a_target,
            params=a_params,
            goal=a_goal,
        )

        hc_resp = self._maybe_handle_healthcare_conversation(
            session,
            user_text,
            context,
            language,
            timer_info,
            detected_intents=detected_intents,
            skip_memory_append=True,
        )
        if hc_resp is None:
            return None

        parts = []
        if "emotional_support" in detected_intents:
            parts.append("I hear how much you're balancing right now.")
        parts.append(hc_resp.reply_text)
        if desktop_summary.voice_prompt:
            parts.append(desktop_summary.voice_prompt)

        merged_reply = " ".join(parts)
        self.memory.append_turn(session.session_id, user_text=user_text, reply_text=merged_reply)
        hc_resp.reply_text = merged_reply
        hc_resp.voice_text = _to_voice_friendly(merged_reply)
        hc_resp.intent = "multi_intent"
        hc_resp.detected_intents = detected_intents
        hc_resp.desktop_task = desktop_summary
        hc_resp.suggested_actions = suggested_actions
        return hc_resp

    def _trigger_crisis_response(
        self,
        session: AnonymousSession,
        user_text: str,
        language: LanguageCode,
    ) -> RespondResponse:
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
            voice_text=_to_voice_friendly(msg),
            language=language,
            intent="crisis_support",
            detected_intents=["crisis_support"],
            risk_level="crisis",
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            emotional_concerns=list(session.emotional_concerns),
            practical_stressors=list(session.practical_stressors),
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
        assert session.screening is not None
        updated, item9_endorsed = advance_screening_state(session.screening, score_val)
        session.screening = updated

        if item9_endorsed:
            return self._trigger_crisis_response(session, raw_text, language)

        if updated.completed:
            reply = (
                f"Thank you for finishing that {updated.instrument.upper()} reflection. "
                f"Your total is {updated.total_score}/{updated.max_score} ({updated.severity_band} range). "
                f"{NON_CLINICAL_BOUNDARY} Would you like a fresh calming idea or help finding care?"
            )
            next_q = "Would you like a fresh calming idea or help finding care?"
        else:
            prompt = format_screening_prompt(updated, language)
            reply = f"Got it, thank you. {prompt}"
            next_q = updated.current_question

        self.memory.append_turn(session.session_id, user_text=raw_text, reply_text=reply)
        return RespondResponse(
            session_id=session.session_id,
            reply_text=reply,
            voice_text=_to_voice_friendly(reply),
            language=language,
            intent=f"screening_{updated.instrument}",
            detected_intents=["emotional_support"],
            risk_level="low",
            next_question=next_q,
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            emotional_concerns=list(session.emotional_concerns),
            practical_stressors=list(session.practical_stressors),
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
        style_note: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> tuple[str, str, str | None, str | None]:
        """Generate natural, context-aware, non-repetitive empathetic voice-friendly replies."""
        lowered = user_text.lower()
        parts: list[str] = []
        is_followup = bool(_FOLLOWUP_RE.search(lowered)) or len(user_text.split()) <= 4

        # Check explicit preference/language correction first
        if re.search(r"\b(?:speak|switch to|reply in|use)\s+(?:english|hindi|telugu|kannada|tamil)\b", lowered) or re.search(
            r"\b(?:telugu lo|hindi mein|kannada dalli|tamil la)\b", lowered
        ):
            lang_ack = LOCALIZED_MESSAGES["empathy_default"][language]
            return lang_ack, "language_adapted", None, None

        if style_note and any(w in lowered for w in ("too long", "shorter", "be brief", "slow down", "stop asking", "more detail")):
            parts.append("Got it—I'll adjust my pace right away.")

        # Resolve incomplete follow-ups smoothly from active session topic without repeating canned lines!
        is_sleep = any(w in lowered for w in ("sleep", "insomnia", "can't sleep", "night", "tonight", "नींद", "నిద్ర", "ನಿದ್ರೆ", "தூக்கம்")) or (
            is_followup and session.active_topic == "sleep"
        )
        is_stress = any(w in lowered for w in ("stress", "anxious", "overwhelm", "panic", "worried", "exams", "study", "तनाव", "ಒತ್ತಡ", "ఒత్తిడి", "மன அழுத்தம்")) or (
            is_followup and session.active_topic in ("stress", "academics")
        )

        want_new_activity = (
            is_sleep
            or is_stress
            or any(w in lowered for w in ("another", "different", "else", "tip", "activity", "idea", "already tried", "didn't help"))
        )

        act_text: str | None = None
        if want_new_activity:
            act_id, act_text = select_personalized_activity(
                concerns=session.emotional_concerns,
                stressors=session.practical_stressors,
                barriers=session.bace_barriers,
                sleep_hours=float((context or {}).get("sleep_hours")) if (context or {}).get("sleep_hours") is not None else None,
                mood_score=int((context or {}).get("mood_score")) if (context or {}).get("mood_score") is not None else None,
                already_recommended=session.recommended_activities,
                language=language,
            )
            session.recommended_activities.append(act_id)

        if is_sleep:
            intent = "sleep_guidance"
            parts.append(act_text or LOCALIZED_MESSAGES["sleep_guidance"][language])
        elif is_stress:
            intent = "stress_guidance"
            if session.turn_count == 0 or not is_followup:
                parts.append(LOCALIZED_MESSAGES["stress_guidance"][language])
                if act_text and act_text not in parts[0] and session.preferred_verbosity != "concise":
                    parts.append(act_text)
            else:
                parts.append(act_text or LOCALIZED_MESSAGES["stress_guidance"][language])
        elif desktop_summary is not None:
            intent = "desktop_assistance"
            parts.append(LOCALIZED_MESSAGES["empathy_default"][language])
        elif act_text:
            intent = "personalized_mentoring"
            parts.append(f"Let's try a different calm step: {act_text}")
        else:
            intent = "mentoring_support"
            parts.append(LOCALIZED_MESSAGES["empathy_default"][language])

        if barrier_tips and (session.turn_count == 0 or len(parts) == 1):
            parts.append(barrier_tips[0])

        # Record intake step concisely, skipping already-covered topics & stopping if asked.
        follow_up: str | None = None
        stop_asking = any("stop asking" in n.lower() or "fewer follow-up" in n.lower() for n in session.style_feedback_notes)
        if desktop_summary is None and not is_followup and not stop_asking and session.intake_step_index < len(INTAKE_STEPS):
            step_key, _ = INTAKE_STEPS[session.intake_step_index]
            if session.turn_count > 0:
                session.intake_answers[step_key] = user_text[:300]
                session.intake_step_index += 1
            while session.intake_step_index < len(INTAKE_STEPS):
                next_key, _ = INTAKE_STEPS[session.intake_step_index]
                already_shared = (
                    (next_key == "sleep_stress" and "sleep_distress" in session.emotional_concerns)
                    or (next_key == "barriers" and bool(session.bace_barriers))
                )
                if not already_shared:
                    break
                session.intake_step_index += 1
            if session.intake_step_index < len(INTAKE_STEPS):
                next_key, next_prompts = INTAKE_STEPS[session.intake_step_index]
                candidate_q = next_prompts.get(language, next_prompts["en"])
                if next_key not in session.asked_followups and candidate_q not in session.asked_followups:
                    session.asked_followups.append(next_key)
                    session.asked_followups.append(candidate_q)
                    follow_up = candidate_q
                    parts.append(candidate_q if session.disc_style == "D" else f"When you're ready: {candidate_q}")

        return " ".join(parts), intent, follow_up, act_text

    def start_screening(self, session_id: str | None, instrument: str, language: LanguageCode) -> RespondResponse:
        session = self.memory.get_or_create(session_id)
        session.language = language
        session.screening = start_screening_state("gad7" if instrument == "gad7" else "phq9")
        prompt = format_screening_prompt(session.screening, language)
        reply = f"Let's go slowly—one question at a time. {NON_CLINICAL_BOUNDARY} {prompt}"
        return RespondResponse(
            session_id=session.session_id,
            reply_text=reply,
            voice_text=_to_voice_friendly(reply),
            language=language,
            intent=f"screening_{session.screening.instrument}",
            risk_level="low",
            next_question=session.screening.current_question,
            disc_style=session.disc_style,
            bace_barriers=list(session.bace_barriers),
            emotional_concerns=list(session.emotional_concerns),
            practical_stressors=list(session.practical_stressors),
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
            reply = f"I didn't quite catch a 0 to 3 reply. {prompt}"
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=_to_voice_friendly(reply),
                language=lang,
                intent=f"screening_{session.screening.instrument}",
                risk_level="low",
                next_question=session.screening.current_question,
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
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
        *,
        detected_intents: list[str] | None = None,
        skip_memory_append: bool = False,
        intent_plan: IntentPlan | None = None,
    ) -> RespondResponse | None:
        """Route hospital discovery, booking, management, SafeBridge, check-ins, and handoff PDF."""
        t = user_text.lower()
        plan = intent_plan or extract_structured_intent(
            user_text,
            language=language,
            context=context,
            discovered_provider_ids=session.discovered_provider_ids,
            pending_confirmation=session.pending_confirmation,
        )

        # If bridge is completely absent, allow honest failure on explicit healthcare actions
        # while returning None for conversational check-ins/handoffs handled elsewhere.
        if not self.healthcare_bridge:
            if plan.website_action in (
                "discover_providers",
                "prepare_appointment",
                "confirm_appointment",
                "list_appointments",
                "cancel_appointment",
                "reschedule_appointment",
                "get_safebridge_plan",
                "prepare_clinical_handoff",
            ):
                outcome = self.action_registry.execute(
                    plan=plan,
                    session=session,
                    user_text=user_text,
                    context=context,
                    language=language,
                )
                if outcome is not None:
                    return self._outcome_to_response(
                        outcome=outcome,
                        session=session,
                        raw_user_text=user_text,
                        language=language,
                        timer_info=timer_info,
                        detected_intents=detected_intents,
                        skip_memory_append=skip_memory_append,
                    )
            return None

        # A. Explicit patient approval for clinical handoff PDF (strict ambiguity check!)
        if any(p in t for p in ("approve handoff", "approve clinical handoff", "generate handoff pdf", "export handoff pdf", "yes generate handoff")) or context.get("patient_approved_handoff") is True:
            if context.get("patient_approved_handoff") is not True:
                perm = classify_permission_utterance(user_text)
                if perm == "ambiguous" or ("approve" in t and "?" in t):
                    clarify = "Exporting a clinical summary only happens with clear approval. Would you like me to generate the 1-page clinical handoff PDF now, or wait?"
                    self.memory.append_turn(session.session_id, user_text=user_text, reply_text=clarify)
                    return RespondResponse(
                        session_id=session.session_id,
                        reply_text=clarify,
                        voice_text=clarify,
                        language=language,
                        intent="permission_clarification_needed",
                        detected_intents=detected_intents or ["healthcare_request", "clarification_needed"],
                        clarification_needed=True,
                        navigation_target="handoff",
                        risk_level="low",
                        disc_style=session.disc_style,
                        bace_barriers=list(session.bace_barriers),
                        emotional_concerns=list(session.emotional_concerns),
                        practical_stressors=list(session.practical_stressors),
                        session_timer=timer_info,
                        model=self.gemini.model,
                        timestamp=_utc_iso(),
                    )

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

            try:
                handoff = self.healthcare_bridge["create_clinical_handoff"](payload)
            except Exception as exc:
                err_reply = f"I could not generate the clinical handoff PDF right now because the healthcare API returned an error ({exc})."
                if not skip_memory_append:
                    self.memory.append_turn(session.session_id, user_text=user_text, reply_text=err_reply)
                return RespondResponse(
                    session_id=session.session_id,
                    reply_text=err_reply,
                    voice_text=_to_voice_friendly(err_reply),
                    language=language,
                    intent="clinical_handoff_failed",
                    detected_intents=detected_intents or ["healthcare_request"],
                    navigation_target="handoff",
                    ui_actions=[
                        WebsiteUiAction(action="prepare_clinical_handoff", target_page="handoff", status="failed", message=str(exc))
                    ],
                    action_results=[{"action": "create_clinical_handoff", "ok": False, "error": str(exc)}],
                    risk_level="low",
                    disc_style=session.disc_style,
                    bace_barriers=list(session.bace_barriers),
                    emotional_concerns=list(session.emotional_concerns),
                    practical_stressors=list(session.practical_stressors),
                    session_timer=timer_info,
                    model=self.gemini.model,
                    timestamp=_utc_iso(),
                )

            session.pending_handoff_draft_id = None
            reply = (
                f"Your one-page clinical handoff PDF ({handoff['pdf_filename']}) is ready with your approval. "
                f"You can download it at {handoff['download_url']}."
            )
            if not skip_memory_append:
                self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=_to_voice_friendly(reply),
                language=language,
                intent="clinical_handoff_pdf",
                detected_intents=detected_intents or ["healthcare_request"],
                navigation_target="handoff",
                ui_actions=[
                    WebsiteUiAction(
                        action="prepare_clinical_handoff",
                        target_page="handoff",
                        status="executed",
                        message="Clinical handoff PDF generated with explicit consent.",
                        data=handoff,
                    )
                ],
                action_results=[{"action": "create_clinical_handoff", "ok": True, "handoff_id": handoff.get("handoff_id")}],
                risk_level="low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
                session_timer=timer_info,
                healthcare_data=handoff,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # B. Handoff preview
        if any(p in t for p in ("handoff preview", "prepare handoff", "prepare clinical handoff", "doctor summary preview")):
            try:
                preview = self.healthcare_bridge["create_handoff_preview"](
                    {
                        "session_id": session.session_id,
                        "patient_id": str(context.get("patient_id") or session.session_id),
                        "patient_alias": str(context.get("patient_alias") or "Patient (Local Session)"),
                        "notes": "Draft created in conversation; awaiting patient approval.",
                    }
                )
            except Exception as exc:
                err_reply = f"I could not prepare the clinical handoff preview right now ({exc})."
                if not skip_memory_append:
                    self.memory.append_turn(session.session_id, user_text=user_text, reply_text=err_reply)
                return RespondResponse(
                    session_id=session.session_id,
                    reply_text=err_reply,
                    voice_text=_to_voice_friendly(err_reply),
                    language=language,
                    intent="clinical_handoff_preview_failed",
                    detected_intents=detected_intents or ["healthcare_request"],
                    navigation_target="handoff",
                    action_results=[{"action": "prepare_clinical_handoff", "ok": False, "error": str(exc)}],
                    risk_level="low",
                    disc_style=session.disc_style,
                    bace_barriers=list(session.bace_barriers),
                    emotional_concerns=list(session.emotional_concerns),
                    practical_stressors=list(session.practical_stressors),
                    session_timer=timer_info,
                    model=self.gemini.model,
                    timestamp=_utc_iso(),
                )
            session.pending_handoff_draft_id = preview["draft_id"]
            reply = (
                f"I've prepared an editable clinical handoff preview ({preview['draft_id']}) with your check-ins and visit status. "
                "Nothing is exported until you say 'approve handoff' to generate the 1-page PDF."
            )
            if not skip_memory_append:
                self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=_to_voice_friendly(reply),
                language=language,
                intent="clinical_handoff_preview",
                detected_intents=detected_intents or ["healthcare_request"],
                navigation_target="handoff",
                ui_actions=[
                    WebsiteUiAction(
                        action="prepare_clinical_handoff",
                        target_page="handoff",
                        params={"draft_id": preview["draft_id"]},
                        status="executed",
                        message="Prepared clinical handoff preview.",
                        data=preview,
                    )
                ],
                action_results=[{"action": "prepare_clinical_handoff", "ok": True, "draft_id": preview["draft_id"]}],
                risk_level="low",
                next_question="Would you like to approve this handoff and generate the 1-page PDF?",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
                session_timer=timer_info,
                healthcare_data=preview,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # C. Daily wellbeing check-in
        if isinstance(context.get("checkin"), dict) or any(p in t for p in ("daily check-in", "daily checkin", "log check-in", "record check-in")):
            chk_ctx = dict(context.get("checkin") or {})
            mood_m = re.search(r"\bmood\s*[:=]?\s*(\d{1,2})\b", t)
            sleep_m = re.search(r"\bsleep\s*[:=]?\s*(\d+(?:\.\d+)?)\b", t)
            diff_m = re.search(r"\bdifficulty\s*[:=]?\s*(\d{1,2})\b", t)
            trend = "worsening" if "worsening" in t else ("improving" if "improving" in t else str(chk_ctx.get("difficulty_trend") or "stable"))
            mood_val = int(chk_ctx.get("mood_score") or (mood_m.group(1) if mood_m else 5))
            sleep_val = float(chk_ctx.get("sleep_hours") or (sleep_m.group(1) if sleep_m else 6.0))
            checkin_payload = {
                "session_id": session.session_id,
                "patient_id": str(chk_ctx.get("patient_id") or context.get("patient_id") or session.session_id),
                "mood_score": mood_val,
                "sleep_hours": sleep_val,
                "sleep_quality": int(chk_ctx.get("sleep_quality") or 3),
                "functional_difficulty": int(chk_ctx.get("functional_difficulty") or (diff_m.group(1) if diff_m else 5)),
                "difficulty_trend": trend,
                "symptom_notes": str(chk_ctx.get("symptom_notes") or user_text[:250]),
                "conversational_summary": user_text[:250],
                "language": language,
            }
            try:
                chk_res = self.healthcare_bridge["record_checkin"](checkin_payload)
            except Exception as exc:
                err_reply = f"I could not save your daily check-in right now ({exc})."
                if not skip_memory_append:
                    self.memory.append_turn(session.session_id, user_text=user_text, reply_text=err_reply)
                return RespondResponse(
                    session_id=session.session_id,
                    reply_text=err_reply,
                    voice_text=_to_voice_friendly(err_reply),
                    language=language,
                    intent="healthcare_checkin_failed",
                    detected_intents=detected_intents or ["healthcare_request"],
                    ui_actions=[
                        WebsiteUiAction(action="record_daily_checkin", target_page="safebridge", status="failed", message=str(exc))
                    ],
                    action_results=[{"action": "record_daily_checkin", "ok": False, "error": str(exc)}],
                    risk_level="low",
                    disc_style=session.disc_style,
                    bace_barriers=list(session.bace_barriers),
                    emotional_concerns=list(session.emotional_concerns),
                    practical_stressors=list(session.practical_stressors),
                    session_timer=timer_info,
                    model=self.gemini.model,
                    timestamp=_utc_iso(),
                )
            cue = chk_res["progress_tracking"]["conversational_followup_cue"]
            act_id, act_tip = select_personalized_activity(
                concerns=session.emotional_concerns,
                stressors=session.practical_stressors,
                barriers=session.bace_barriers,
                mood_score=mood_val,
                sleep_hours=sleep_val,
                already_recommended=session.recommended_activities,
                language=language,
            )
            session.recommended_activities.append(act_id)
            reply = f"Recorded your check-in ({chk_res['progress_tracking']['total_checkins']} total). {cue} For today: {act_tip}"
            risk = "urgent" if chk_res.get("escalation_required") else "low"
            if not skip_memory_append:
                self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=_to_voice_friendly(reply),
                language=language,
                intent="healthcare_checkin",
                detected_intents=detected_intents or ["healthcare_request"],
                navigation_target="safebridge",
                ui_actions=[
                    WebsiteUiAction(
                        action="record_daily_checkin",
                        target_page="safebridge",
                        status="executed",
                        message="Daily check-in recorded.",
                        data=chk_res,
                    )
                ],
                action_results=[{"action": "record_daily_checkin", "ok": True, "checkin_id": chk_res.get("checkin_id")}],
                risk_level=risk,  # type: ignore[arg-type]
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
                personalized_activity=act_tip,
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

        # D. Conversational SafeBridge activity state update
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
            if not skip_memory_append:
                self.memory.append_turn(session.session_id, user_text=user_text, reply_text=reply)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=reply,
                voice_text=_to_voice_friendly(reply),
                language=language,
                intent="safebridge_activity_updated",
                detected_intents=detected_intents or ["healthcare_request"],
                navigation_target="safebridge",
                risk_level="low",
                disc_style=session.disc_style,
                bace_barriers=list(session.bace_barriers),
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
                session_timer=timer_info,
                healthcare_data=act_res,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        # E. Structured Agentic Care & Navigation Registry Execution
        if plan.website_action in (
            "discover_providers",
            "prepare_appointment",
            "confirm_appointment",
            "list_appointments",
            "cancel_appointment",
            "reschedule_appointment",
            "get_safebridge_plan",
            "prepare_clinical_handoff",
        ):
            outcome = self.action_registry.execute(
                plan=plan,
                session=session,
                user_text=user_text,
                context=context,
                language=language,
            )
            if outcome is not None:
                return self._outcome_to_response(
                    outcome=outcome,
                    session=session,
                    raw_user_text=user_text,
                    language=language,
                    timer_info=timer_info,
                    detected_intents=detected_intents,
                    skip_memory_append=skip_memory_append,
                )

        # F. SafeBridge waiting-room mentoring lookup fallback when phrasing asks directly
        if any(p in t for p in ("next safebridge", "safebridge activity", "waiting plan", "waiting activity")):
            wm = self.waiting_mentoring(
                WaitMentoringRequest(
                    session_id=session.session_id,
                    minutes_waiting=int(context.get("minutes_waiting", 5)),
                    user_text=user_text,
                    language=language,
                )
            )
            if not skip_memory_append:
                self.memory.append_turn(session.session_id, user_text=user_text, reply_text=wm.reply_text)
            return RespondResponse(
                session_id=session.session_id,
                reply_text=wm.reply_text,
                voice_text=wm.voice_text,
                language=language,
                intent="safebridge_mentoring",
                detected_intents=detected_intents or ["healthcare_request"],
                navigation_target="safebridge",
                risk_level="low",
                next_question=wm.next_question,
                disc_style=session.disc_style,
                bace_barriers=wm.bace_barriers,
                emotional_concerns=list(session.emotional_concerns),
                practical_stressors=list(session.practical_stressors),
                session_timer=timer_info,
                safebridge=wm.safebridge,
                healthcare_data=wm.healthcare_data,
                model=self.gemini.model,
                timestamp=_utc_iso(),
            )

        return None

    def waiting_mentoring(self, request: WaitMentoringRequest) -> WaitMentoringResponse:
        """Adaptive SafeBridge mentoring tailored to hospital wait, mood/sleep history, and barriers."""
        session = self.memory.get_or_create(request.session_id)
        language = request.language or session.language
        if request.user_text:
            session.bace_barriers, tips = detect_bace_barriers(request.user_text, session.bace_barriers)
            session.emotional_concerns, session.practical_stressors = extract_emotional_and_stressor_signals(
                request.user_text, session.emotional_concerns, session.practical_stressors
            )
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

        stage_name, stage_text, prep_prompts = _WAITING_STAGES[idx]
        session.waiting_room_stage_index = min(idx + 1, len(_WAITING_STAGES) - 1)

        hc_next_data: dict[str, Any] | None = None
        days_rem: int | None = None
        if self.healthcare_bridge and "get_next_activity" in self.healthcare_bridge:
            try:
                hc_next_data = self.healthcare_bridge["get_next_activity"](session.session_id)
                next_act = hc_next_data.get("next_activity")
                if next_act:
                    session.latest_safebridge_activity_id = next_act.get("activity_id")
                days_rem = hc_next_data.get("days_remaining")
            except Exception:
                hc_next_data = None

        act_id, personalized_tip = select_personalized_activity(
            concerns=session.emotional_concerns,
            stressors=session.practical_stressors,
            barriers=session.bace_barriers,
            waiting_days=days_rem,
            already_recommended=session.recommended_activities,
            language=language,
        )
        session.recommended_activities.append(act_id)

        parts = [stage_text]
        if tips:
            parts.append(tips[0])
        if personalized_tip not in stage_text:
            parts.append(personalized_tip)
        if request.appointment_label:
            parts.insert(0, f"[{request.appointment_label}]")
        if hc_next_data and hc_next_data.get("conversation_prompt"):
            parts.append(f"SafeBridge today ({days_rem}d left): {hc_next_data['conversation_prompt']}")

        base_text = " ".join(parts)
        return WaitMentoringResponse(
            session_id=session.session_id,
            stage=stage_name,  # type: ignore[arg-type]
            minutes_waiting=request.minutes_waiting,
            language=language,
            reply_text=base_text,
            voice_text=_to_voice_friendly(base_text),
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
        """Connect with healthcare module with explicit consent, or provide Tele-MANAS 14416."""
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
            voice_text=_to_voice_friendly(guidance),
            healthcare_response=hc_response,
            timestamp=_utc_iso(),
        )

    def synthesize_speech(self, request: TtsRequest) -> TtsResponse:
        """Synthesize regional speech via Gemini TTS strictly after explicit cloud AI/speech consent."""
        session = self.memory.get_or_create(request.session_id)
        consent_granted = bool(
            (request.cloud_consent is True) or (session.cloud_ai_consent and request.cloud_consent is not False)
        )
        if not consent_granted:
            return TtsResponse(
                available=False,
                session_id=session.session_id,
                language=request.language,
                provider="local_only",
                consent_required=True,
                consent_granted=False,
                reason="informed_consent_required",
                latency_ms=0.0,
                timestamp=_utc_iso(),
            )

        if request.cloud_consent is True and not session.cloud_ai_consent:
            session.cloud_ai_consent = True
            session.cloud_consent_recorded_at = _utc_iso()

        tts_result = self.gemini.synthesize_speech(
            text=request.text,
            language=request.language,
            voice=request.voice,
            style=request.style,
        )
        return TtsResponse(
            available=tts_result.available,
            session_id=session.session_id,
            language=request.language,
            provider="gemini_tts" if tts_result.available else "local_only",
            model=tts_result.model_used,
            mime_type=tts_result.mime_type,
            audio_base64=tts_result.audio_base64,
            consent_required=False,
            consent_granted=True,
            reason=tts_result.reason,
            latency_ms=tts_result.latency_ms,
            timestamp=_utc_iso(),
        )
