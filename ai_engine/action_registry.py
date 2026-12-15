"""Restricted internal website & healthcare action registry with verified execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ai_engine.intent_router import ALLOWED_WEBSITE_ACTIONS, IntentPlan, validate_page_id
from ai_engine.memory import AnonymousSession
from ai_engine.schemas import (
    AllowedPageId,
    LanguageCode,
    PendingConfirmationSummary,
    WebsiteUiAction,
)


_LOCALIZED_NAV_REPLIES: dict[str, dict[LanguageCode, str]] = {
    "home": {
        "en": "Opening Home so you can review AURA's overview, barriers addressed, and support options.",
        "hi": "मैं होम पेज खोल रही हूँ ताकि आप AURA के सभी विकल्प देख सकें।",
        "te": "హోమ్ పేజీని తెరుస్తున్నాను, అక్కడ మీరు AURA సహాయ ఎంపికలను చూడవచ్చు.",
        "kn": "ಹೋಮ್ ಪುಟವನ್ನು ತೆರೆಯುತ್ತಿದ್ದೇನೆ.",
        "ta": "முகப்புப் பக்கத்தைத் திறக்கிறேன்.",
    },
    "care": {
        "en": "Opening Care & Booking now.",
        "hi": "केयर और बुकिंग पेज खोल रही हूँ।",
        "te": "కేర్ మరియు బుకింగ్ పేజీని తెరుస్తున్నాను.",
        "kn": "ಕೇರ್ ಮತ್ತು ಬುಕಿಂಗ್ ಪುಟವನ್ನು ತೆರೆಯುತ್ತಿದ್ದೇನೆ.",
        "ta": "பராமரிப்பு மற்றும் முன்பதிவு பக்கத்தைத் திறக்கிறேன்.",
    },
    "safebridge": {
        "en": "Opening SafeBridge waiting-period support now.",
        "hi": "सेफब्रिज वेटिंग-पीरियड सपोर्ट खोल रही हूँ।",
        "te": "సేఫ్‌బ్రిడ్జ్ వెయిటింగ్ సపోర్ట్ పేజీని తెరుస్తున్నాను.",
        "kn": "ಸೇಫ್‌ಬிரிಡ್ಜ್ ಪುಟವನ್ನು ತೆರೆಯುತ್ತಿದ್ದೇನೆ.",
        "ta": "சேஃப்பிரிட்ஜ் பக்கத்தைத் திறக்கிறேன்.",
    },
    "handoff": {
        "en": "Opening Clinical Handoff so you can inspect or approve your summary.",
        "hi": "क्लिनिकल हैंडऑफ पेज खोल रही हूँ ताकि आप अपना सारांश देख या स्वीकृत कर सकें।",
        "te": "క్లినికల్ హ్యాండ్‌ఆఫ్ పేజీని తెరుస్తున్నాను.",
        "kn": "ಕ್ಲಿನಿಕಲ್ ಹ್ಯಾಂಡ್‌ಆಫ್ ಪುಟವನ್ನು ತೆರೆಯುತ್ತಿದ್ದೇನೆ.",
        "ta": "கிளினிக்கல் ஹேண்ட்ஆஃப் பக்கத்தைத் திறக்கிறேன்.",
    },
    "resources": {
        "en": "Opening Mental Wellbeing Resources with breathing, sleep, and helpline guides.",
        "hi": "मानसिक स्वास्थ्य संसाधन पेज खोल रही हूँ।",
        "te": "మెంటల్ వెల్‌బీయింగ్ రిసోర్సెస్ పేజీని తెరుస్తున్నాను.",
        "kn": "ಮಾನಸಿಕ ಆರೋಗ್ಯ ಸಂಪನ್ಮೂಲ ಪುಟವನ್ನು ತೆರೆಯುತ್ತಿದ್ದೇನೆ.",
        "ta": "மனநல வளங்கள் பக்கத்தைத் திறக்கிறேன்.",
    },
    "desktop": {
        "en": "Opening Desktop Companion.",
        "hi": "डेस्कटॉप साथी पेज खोल रही हूँ।",
        "te": "డెస్క్‌టాప్ కంపానియన్ పేజీని తెరుస్తున్నాను.",
        "kn": "ಡೆಸ್ಕ್‌ಟಾಪ್ ಕಂಪ್ಯಾನಿಯನ್ ಪುಟವನ್ನು ತೆರೆಯುತ್ತಿದ್ದೇನೆ.",
        "ta": "டெஸ்க்டாப் துணைப் பக்கத்தைத் திறக்கிறேன்.",
    },
    "settings": {
        "en": "Opening Settings & Privacy so you can control consent and speech options.",
        "hi": "सेटिंग्स और गोपनीयता पेज खोल रही हूँ।",
        "te": "సెట్టింగ్స్ మరియు ప్రైవసీ పేజీని తెరుస్తున్నాను.",
        "kn": "ಸೆಟ್ಟಿಂಗ್‌ಗಳು ಮತ್ತು ಗೌಪ್ಯತೆ ಪುಟವನ್ನು ತೆರೆಯುತ್ತಿದ್ದೇನೆ.",
        "ta": "அமைப்புகள் மற்றும் தனியுரிமைப் பக்கத்தைத் திறக்கிறேன்.",
    },
    "talk": {
        "en": "Bringing you to Talk to AURA.",
        "hi": "ओरा से बातचीत पेज पर ले जा रही हूँ।",
        "te": "ఆరాతో మాట్లాడే పేజీకి తీసుకువెళ్తున్నాను.",
        "kn": "ಆರಾ ಜೊತೆ ಮಾತನಾಡುವ ಪುಟಕ್ಕೆ ಕರೆದೊಯ್ಯುತ್ತಿದ್ದೇನೆ.",
        "ta": "ஆரா உடன் பேசும் பக்கத்திற்குச் செல்கிறேன்.",
    },
    "cloak": {
        "en": "Quick Cloak activated. Switching immediately to the Semester Study Planner view.",
        "hi": "क्विक क्लोक सक्रिय है। तुरंत सेमेस्टर स्टडी प्लानर पर स्विच कर रही हूँ।",
        "te": "క్విక్ క్లోక్ ప్రారంభమైంది. వెంటనే సెమి스터 స్టడీ ప్లానర్‌కు మారుస్తున్నాను.",
        "kn": "ಕ್ವಿಕ್ ಕ್ಲೋಕ್ ಸಕ್ರಿಯಗೊಂಡಿದೆ. ಸ್ಟಡಿ ಪ್ಲಾನರ್‌ಗೆ ಬದಲಾಯಿಸುತ್ತಿದ್ದೇನೆ.",
        "ta": "குயிக் குளோக் இயக்கப்பட்டது. ஸ்டடி பிளானருக்கு மாற்றுகிறேன்.",
    },
}


@dataclass
class ActionExecutionOutcome:
    """Verified outcome returned from running an internal allowlisted website/care action."""

    intent_label: str
    reply_text: str
    navigation_target: AllowedPageId | None = None
    ui_actions: list[WebsiteUiAction] = field(default_factory=list)
    action_results: list[dict[str, Any]] = field(default_factory=list)
    pending_confirmation: PendingConfirmationSummary | None = None
    healthcare_data: dict[str, Any] | None = None
    next_question: str | None = None
    risk_level: str = "low"
    clarification_needed: bool = False
    failed: bool = False


class WebsiteActionRegistry:
    """Strict internal registry mapping validated intents to real API/bridge operations."""

    def __init__(self, healthcare_bridge: dict[str, Any] | None = None) -> None:
        self.healthcare_bridge = healthcare_bridge

    def is_allowed(self, action_name: str | None) -> bool:
        return bool(action_name and action_name in ALLOWED_WEBSITE_ACTIONS)

    def execute(
        self,
        *,
        plan: IntentPlan,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> ActionExecutionOutcome | None:
        """Dispatch only strictly allowlisted actions and verify actual outcomes."""
        action = plan.website_action
        if not self.is_allowed(action):
            return None

        if action == "activate_quick_cloak":
            return self._act_quick_cloak(session, language)

        if action == "navigate_page":
            return self._act_navigate_page(plan.navigation_target, session, language)

        if action == "open_wellbeing_resource":
            return self._act_open_resource(plan.resource_topic or "general", session, language)

        if action in (
            "discover_providers",
            "prepare_appointment",
            "confirm_appointment",
            "list_appointments",
            "cancel_appointment",
            "reschedule_appointment",
            "get_safebridge_plan",
            "prepare_clinical_handoff",
        ):
            if not self.healthcare_bridge:
                return ActionExecutionOutcome(
                    intent_label="healthcare_unavailable",
                    reply_text=(
                        "I cannot complete this healthcare action right now because the healthcare service is currently unavailable. "
                        "You can reach Tele-MANAS free at 14416 anytime."
                    ),
                    navigation_target=plan.navigation_target,
                    ui_actions=[
                        WebsiteUiAction(
                            action=action,  # type: ignore[arg-type]
                            target_page=plan.navigation_target,
                            status="failed",
                            message="Healthcare module bridge unavailable.",
                        )
                    ],
                    action_results=[{"action": action, "ok": False, "error": "healthcare_module_unavailable"}],
                    failed=True,
                )

        handlers = {
            "discover_providers": self._act_discover_providers,
            "prepare_appointment": self._act_prepare_appointment,
            "confirm_appointment": self._act_confirm_appointment,
            "list_appointments": self._act_list_appointments,
            "cancel_appointment": self._act_cancel_appointment,
            "reschedule_appointment": self._act_reschedule_appointment,
            "get_safebridge_plan": self._act_get_safebridge_plan,
            "prepare_clinical_handoff": self._act_prepare_handoff,
        }
        handler = handlers.get(action or "")
        if handler is None:
            return None
        return handler(plan=plan, session=session, user_text=user_text, context=context, language=language)

    def _act_quick_cloak(self, session: AnonymousSession, language: LanguageCode) -> ActionExecutionOutcome:
        session.active_page = "cloak"
        session.pending_confirmation = None
        reply = _LOCALIZED_NAV_REPLIES["cloak"].get(language, _LOCALIZED_NAV_REPLIES["cloak"]["en"])
        ui_act = WebsiteUiAction(
            action="activate_quick_cloak",
            target_page="cloak",
            status="executed",
            message="Quick Cloak study planner activated.",
            data={"cloaked": True},
        )
        return ActionExecutionOutcome(
            intent_label="quick_cloak_activated",
            reply_text=reply,
            navigation_target="cloak",
            ui_actions=[ui_act],
            action_results=[{"action": "activate_quick_cloak", "ok": True, "target_page": "cloak"}],
        )

    def _act_navigate_page(
        self, target: AllowedPageId | None, session: AnonymousSession, language: LanguageCode
    ) -> ActionExecutionOutcome:
        valid = validate_page_id(target)
        if not valid:
            return ActionExecutionOutcome(
                intent_label="navigation_failed",
                reply_text="I'm not sure which page you meant. You can ask for Home, Care & Booking, SafeBridge, Resources, Desktop Companion, Clinical Handoff, or Settings.",
                failed=True,
                clarification_needed=True,
            )
        session.active_page = valid
        reply = _LOCALIZED_NAV_REPLIES[valid].get(language, _LOCALIZED_NAV_REPLIES[valid]["en"])
        ui_act = WebsiteUiAction(
            action="navigate_page",
            target_page=valid,
            params={"page": valid},
            status="executed",
            message=f"Navigated to {valid}.",
        )
        return ActionExecutionOutcome(
            intent_label=f"navigate_{valid}",
            reply_text=reply,
            navigation_target=valid,
            ui_actions=[ui_act],
            action_results=[{"action": "navigate_page", "ok": True, "target_page": valid}],
        )

    def _act_open_resource(
        self, topic: str, session: AnonymousSession, language: LanguageCode
    ) -> ActionExecutionOutcome:
        session.active_page = "resources"
        topic_notes = {
            "sleep": "Look for the evening wind-down and sleep hygiene section ready on screen.",
            "breathing": "You can follow the paced 4-4-6 breathing guide right away.",
            "academic": "Explore practical study-load grounding tips and academic support steps.",
            "general": _LOCALIZED_NAV_REPLIES["resources"].get(language, _LOCALIZED_NAV_REPLIES["resources"]["en"]),
        }
        reply = (
            topic_notes["general"]
            if topic == "general"
            else f"{_LOCALIZED_NAV_REPLIES['resources'].get(language, 'Opening Mental Wellbeing Resources.')} {topic_notes.get(topic, '')}".strip()
        )
        ui_act = WebsiteUiAction(
            action="open_wellbeing_resource",
            target_page="resources",
            params={"topic": topic},
            status="executed",
            message=f"Opened resources focused on {topic}.",
        )
        return ActionExecutionOutcome(
            intent_label="wellbeing_resources",
            reply_text=reply,
            navigation_target="resources",
            ui_actions=[ui_act],
            action_results=[{"action": "open_wellbeing_resource", "ok": True, "topic": topic}],
        )

    def _query_providers_safe(self, plan: IntentPlan, language: LanguageCode) -> tuple[list[dict[str, Any]], dict[str, Any], bool]:
        assert self.healthcare_bridge is not None
        filters = {
            "category": plan.category,
            "city": plan.city,
            "max_fee": plan.max_fee,
            "mode": plan.mode,
        }
        res = self.healthcare_bridge["discover_providers"](
            category=plan.category,
            city=plan.city,
            max_fee=plan.max_fee,
            mode=plan.mode,
        )
        providers = list(res.get("providers") or [])
        relaxed = False
        if not providers and any(v is not None for v in (plan.city, plan.max_fee, plan.mode)):
            res = self.healthcare_bridge["discover_providers"](category=plan.category)
            providers = list(res.get("providers") or [])
            relaxed = True
        return providers, filters, relaxed

    def _act_discover_providers(
        self,
        *,
        plan: IntentPlan,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> ActionExecutionOutcome:
        del user_text, context
        assert self.healthcare_bridge is not None
        try:
            providers, filters, relaxed = self._query_providers_safe(plan, language)
        except Exception as exc:
            return ActionExecutionOutcome(
                intent_label="hospital_discovery_failed",
                reply_text=f"I tried to look up hospitals right now, but the healthcare directory failed ({type(exc).__name__}). Nothing was booked. You can try again or call Tele-MANAS at 14416.",
                navigation_target="care",
                ui_actions=[
                    WebsiteUiAction(
                        action="discover_providers",
                        target_page="care",
                        status="failed",
                        message=str(exc),
                    )
                ],
                action_results=[{"action": "discover_providers", "ok": False, "error": str(exc)}],
                failed=True,
            )

        session.active_page = "care"
        session.last_provider_filters = {k: v for k, v in filters.items() if v is not None}
        session.discovered_provider_ids = [p["provider_id"] for p in providers]

        if not providers:
            reply = "No matching simulated providers matched your current filters. You can broaden your filter on Care & Booking or call Tele-MANAS 14416."
            next_q = None
        else:
            top = ", ".join(f"{p['name']} (INR {p['fee_inr']}, {p['next_available_days']}d wait)" for p in providers[:3])
            if language == "hi":
                reply = f"मैंने केयर और बुकिंग पेज पर {len(providers)} सिम्युलेटेड विकल्प खोजे हैं: {top}। कृपया बताएं आप किस अस्पताल को चुनना चाहेंगे?"
                next_q = "इनमें से कौन सा विकल्प चुनें?"
            elif language == "te":
                reply = f"కేర్ & బుకింగ్ పేజీలో {len(providers)} సిమ్యులేటెడ్ ఆసుపత్రులు చూపిస్తున్నాను: {top}. మీరు దేనిని ఎంచుకోవాలనుకుంటున్నారో చెప్పండి."
                next_q = "మీరు ఏ ఆసుపత్రిని ఎంచుకోవాలనుకుంటున్నారు?"
            else:
                prefix = "Opening Care & Booking with matching options"
                if relaxed:
                    prefix = "Opening Care & Booking — exact city/fee filters returned none, so I widened to matching care options"
                if plan.is_booking_request:
                    reply = f"{prefix}: {top}. Please tell me which provider you want to select so we can review and confirm before creating a simulated appointment."
                else:
                    reply = f"I found {len(providers)} simulated care options on Care & Booking: {top}. Would you like me to prepare one for booking?"
                next_q = "Which provider would you like to select?"

        data = {
            "count": len(providers),
            "filters_applied": session.last_provider_filters,
            "is_simulated": True,
            "providers": providers,
        }
        return ActionExecutionOutcome(
            intent_label="hospital_discovery",
            reply_text=reply,
            navigation_target="care",
            ui_actions=[
                WebsiteUiAction(
                    action="discover_providers",
                    target_page="care",
                    params=session.last_provider_filters,
                    status="executed",
                    message=f"Found {len(providers)} simulated providers.",
                    data=data,
                )
            ],
            action_results=[{"action": "discover_providers", "ok": True, "count": len(providers)}],
            healthcare_data=data,
            next_question=next_q,
        )

    def _resolve_provider_by_hint(self, provider_hint: str) -> dict[str, Any] | None:
        assert self.healthcare_bridge is not None
        all_res = self.healthcare_bridge["discover_providers"](accepting_only=True)
        for p in all_res.get("providers", []):
            if p["provider_id"] == provider_hint or provider_hint.lower() in p["name"].lower():
                return p
        return None

    def _act_prepare_appointment(
        self,
        *,
        plan: IntentPlan,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> ActionExecutionOutcome:
        assert self.healthcare_bridge is not None
        hint = plan.provider_hint or context.get("provider_id")
        if not hint:
            return self._act_discover_providers(
                plan=plan, session=session, user_text=user_text, context=context, language=language
            )

        try:
            provider = self._resolve_provider_by_hint(str(hint))
        except Exception as exc:
            return ActionExecutionOutcome(
                intent_label="prepare_appointment_failed",
                reply_text=f"Could not inspect provider details ({type(exc).__name__}). No appointment was created.",
                navigation_target="care",
                failed=True,
                action_results=[{"action": "prepare_appointment", "ok": False, "error": str(exc)}],
            )

        if provider is None:
            return self._act_discover_providers(
                plan=plan, session=session, user_text=user_text, context=context, language=language
            )

        mode = plan.mode or str(context.get("consultation_mode") or provider["consultation_modes"][0])
        if mode not in provider["consultation_modes"]:
            mode = provider["consultation_modes"][0]

        trend = "worsening" if "worsening" in user_text.lower() else str(context.get("difficulty_trend") or "stable")
        draft = {
            "kind": "confirm_appointment",
            "provider_id": provider["provider_id"],
            "provider_name": provider["name"],
            "city": provider["city"],
            "fee_inr": provider["fee_inr"],
            "next_available_days": provider["next_available_days"],
            "consultation_mode": mode,
            "preferred_date": plan.preferred_date,
            "difficulty_trend": trend,
            "symptoms_summary": str(context.get("symptoms_summary") or user_text[:200]),
            "budget_max_inr": context.get("budget_max_inr"),
        }
        session.pending_confirmation = draft
        session.selected_provider_id = provider["provider_id"]
        session.active_page = "care"

        confirm_prompt = f"Say 'confirm booking' to create this simulated appointment at {provider['name']}."
        reply = (
            f"Prepared your simulated appointment summary for {provider['name']} in {provider['city']} "
            f"(mode: {mode.replace('_', ' ')}, INR {provider['fee_inr']}, estimated wait {provider['next_available_days']} days). "
            "No booking is saved until you confirm. Would you like me to confirm this simulated appointment now?"
        )
        return ActionExecutionOutcome(
            intent_label="appointment_confirmation_needed",
            reply_text=reply,
            navigation_target="care",
            ui_actions=[
                WebsiteUiAction(
                    action="prepare_appointment",
                    target_page="care",
                    params={"provider_id": provider["provider_id"], "consultation_mode": mode},
                    status="awaiting_confirmation",
                    message=confirm_prompt,
                    data={"draft": draft, "provider": provider},
                )
            ],
            action_results=[{"action": "prepare_appointment", "ok": True, "provider_id": provider["provider_id"]}],
            pending_confirmation=PendingConfirmationSummary(
                kind="confirm_appointment",
                title=f"Confirm Simulated Booking: {provider['name']}",
                summary=f"{provider['city']} | {mode} | INR {provider['fee_inr']} | {provider['next_available_days']}d wait",
                confirm_prompt=confirm_prompt,
                target_id=provider["provider_id"],
                details=draft,
            ),
            healthcare_data={"draft": draft, "selected_provider": provider, "is_simulated": True},
            next_question=confirm_prompt,
        )

    def _act_confirm_appointment(
        self,
        *,
        plan: IntentPlan,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> ActionExecutionOutcome:
        assert self.healthcare_bridge is not None
        pending = session.pending_confirmation
        if pending and pending.get("kind") == "confirm_appointment" and not plan.is_explicit_confirm:
            # Handle explicit rejection or unclear reply to pending draft.
            if plan.needs_clarification:
                prompt = pending.get("confirm_prompt") or "Please confirm clearly if you want me to create this simulated appointment."
                return ActionExecutionOutcome(
                    intent_label="permission_clarification_needed",
                    reply_text=f"Just to be certain before saving anything: {prompt}",
                    navigation_target="care",
                    clarification_needed=True,
                    pending_confirmation=PendingConfirmationSummary(
                        kind="confirm_appointment",
                        title=f"Confirm Simulated Booking: {pending.get('provider_name', '')}",
                        summary="Awaiting explicit yes/confirm or cancel",
                        confirm_prompt=str(prompt),
                        target_id=pending.get("provider_id"),
                        details=pending,
                    ),
                )
            session.pending_confirmation = None
            return ActionExecutionOutcome(
                intent_label="appointment_booking_cancelled_draft",
                reply_text="Okay, I won't book that appointment. Let me know if you want to compare other clinics.",
                navigation_target="care",
                action_results=[{"action": "confirm_appointment", "ok": True, "cancelled_draft": True}],
            )

        draft = dict(pending or {}) if pending and pending.get("kind") == "confirm_appointment" else {}
        provider_id = draft.get("provider_id") or plan.provider_hint or context.get("provider_id")
        if not provider_id:
            return self._act_discover_providers(
                plan=plan, session=session, user_text=user_text, context=context, language=language
            )

        payload = {
            "session_id": session.session_id,
            "patient_id": str(context.get("patient_id") or session.session_id),
            "provider_id": provider_id,
            "consultation_mode": str(draft.get("consultation_mode") or plan.mode or context.get("consultation_mode") or "in_person"),
            "preferred_date": draft.get("preferred_date") or plan.preferred_date,
            "symptoms_summary": str(draft.get("symptoms_summary") or context.get("symptoms_summary") or user_text[:200]),
            "difficulty_trend": str(draft.get("difficulty_trend") or context.get("difficulty_trend") or "stable"),
            "budget_max_inr": draft.get("budget_max_inr") or context.get("budget_max_inr"),
            "language": language,
        }

        try:
            appt = self.healthcare_bridge["book_appointment"](payload)
            # Verify persistence from database before announcing success!
            if "get_appointment" in self.healthcare_bridge:
                verified = self.healthcare_bridge["get_appointment"](
                    appt["appointment_id"], session_id=session.session_id
                )
            else:
                verified = appt
            if "get_session_safebridge" in self.healthcare_bridge:
                sb_bundle = self.healthcare_bridge["get_session_safebridge"](session.session_id)
                if sb_bundle.get("next_activity") and sb_bundle["next_activity"].get("next_activity"):
                    session.latest_safebridge_activity_id = sb_bundle["next_activity"]["next_activity"].get("activity_id")
        except Exception as exc:
            return ActionExecutionOutcome(
                intent_label="appointment_booking_failed",
                reply_text=(
                    f"I attempted to book that simulated appointment, but the healthcare API returned an error ({type(exc).__name__}: {exc}). "
                    "No appointment or confirmation code was saved."
                ),
                navigation_target="care",
                ui_actions=[
                    WebsiteUiAction(
                        action="confirm_appointment",
                        target_page="care",
                        status="failed",
                        message=str(exc),
                    )
                ],
                action_results=[{"action": "confirm_appointment", "ok": False, "error": str(exc)}],
                failed=True,
            )

        session.pending_confirmation = None
        session.active_appointment_id = verified["appointment_id"]
        session.selected_provider_id = verified["provider"]["provider_id"]
        session.active_page = "care"

        reply = (
            f"Created a simulated appointment with {verified['provider']['name']} "
            f"(confirmation {verified['confirmation_code']}, scheduled {verified['scheduled_date']}, "
            f"wait {verified['waiting_period_days']} days) and activated SafeBridge plan {verified['safebridge_plan_id']}."
        )
        if language == "hi":
            reply = (
                f"{verified['provider']['name']} के लिए आपका सिम्युलेटेड अपॉइंटमेंट बन गया है "
                f"(कोड {verified['confirmation_code']}, तारीख {verified['scheduled_date']}, प्रतीक्षा {verified['waiting_period_days']} दिन) "
                f"और सेफब्रिज प्लान {verified['safebridge_plan_id']} सक्रिय हो गया है।"
            )
        elif language == "te":
            reply = (
                f"{verified['provider']['name']} వద్ద మీ సిమ్యులేటెడ్ అపాయింట్‌మెంట్ నిర్ధారించబడింది "
                f"(కోడ్ {verified['confirmation_code']}, తేదీ {verified['scheduled_date']}, వేచి ఉండే రోజులు {verified['waiting_period_days']}) "
                f"మరియు సేఫ్‌బ్రిడ్జ్ ప్లాన్ {verified['safebridge_plan_id']} ప్రారంభించబడింది."
            )

        return ActionExecutionOutcome(
            intent_label="appointment_simulated",
            reply_text=reply,
            navigation_target="care",
            ui_actions=[
                WebsiteUiAction(
                    action="confirm_appointment",
                    target_page="care",
                    params={"appointment_id": verified["appointment_id"], "safebridge_plan_id": verified.get("safebridge_plan_id")},
                    status="executed",
                    message="Simulated appointment saved in database and linked to SafeBridge.",
                    data=verified,
                )
            ],
            action_results=[
                {
                    "action": "confirm_appointment",
                    "ok": True,
                    "appointment_id": verified["appointment_id"],
                    "confirmation_code": verified["confirmation_code"],
                    "safebridge_plan_id": verified.get("safebridge_plan_id"),
                }
            ],
            healthcare_data=verified,
            risk_level="urgent" if verified.get("escalation_required") else "low",
        )

    def _act_list_appointments(
        self,
        *,
        plan: IntentPlan,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> ActionExecutionOutcome:
        del plan, user_text, context
        assert self.healthcare_bridge is not None
        try:
            res = self.healthcare_bridge["list_appointments"](session.session_id)
        except Exception as exc:
            return ActionExecutionOutcome(
                intent_label="list_appointments_failed",
                reply_text=f"I could not retrieve your appointments from the database ({type(exc).__name__}).",
                navigation_target="care",
                ui_actions=[
                    WebsiteUiAction(
                        action="list_appointments",
                        target_page="care",
                        status="failed",
                        message=str(exc),
                    )
                ],
                action_results=[{"action": "list_appointments", "ok": False, "error": str(exc)}],
                failed=True,
            )

        appts = list(res.get("appointments") or [])
        active = [a for a in appts if a.get("status") != "cancelled"]
        if active:
            session.active_appointment_id = active[0]["appointment_id"]
        session.active_page = "care"

        if not appts:
            if language == "hi":
                reply = "इस सत्र में अभी कोई अपॉइंटमेंट नहीं मिली है। क्या आप सरकारी या किफायती अस्पताल देखना चाहेंगे?"
            elif language == "te":
                reply = "ఈ సెషన్‌లో ఇంకా ఏ అపాయింట్‌మెంట్ బుక్ కాలేదు. ప్రభుత్వ లేదా తక్కువ ఖర్చు ఆసుపత్రులు చూపించమంటారా?"
            else:
                reply = "You have no saved simulated appointments in this session yet. Opening Care & Booking so you can explore providers."
        else:
            focus = active[0] if active else appts[0]
            p_name = (focus.get("provider") or {}).get("name", "Care Provider")
            if language == "hi":
                reply = f"आपकी {len(appts)} सिम्युलेटेड बुकिंग मिली है: {p_name}, तारीख {focus['scheduled_date']}, स्थिति {focus['status']} (कोड {focus['confirmation_code']})।"
            elif language == "te":
                reply = f"మీకు {len(appts)} సిమ్యులేటెడ్ బుకింగ్ ఉంది: {p_name}, తేదీ {focus['scheduled_date']}, స్థితి {focus['status']} (కోడ్ {focus['confirmation_code']})."
            else:
                reply = (
                    f"You have {len(appts)} simulated appointment record(s): "
                    f"{p_name} scheduled for {focus['scheduled_date']} "
                    f"(status: {focus['status']}, confirmation {focus['confirmation_code']}, wait {focus['waiting_period_days']} days)."
                )

        return ActionExecutionOutcome(
            intent_label="appointments_listed",
            reply_text=reply,
            navigation_target="care",
            ui_actions=[
                WebsiteUiAction(
                    action="list_appointments",
                    target_page="care",
                    status="executed",
                    message=f"Loaded {len(appts)} appointment(s).",
                    data=res,
                )
            ],
            action_results=[{"action": "list_appointments", "ok": True, "count": len(appts)}],
            healthcare_data=res,
        )

    def _act_cancel_appointment(
        self,
        *,
        plan: IntentPlan,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> ActionExecutionOutcome:
        del context, language
        assert self.healthcare_bridge is not None
        pending = session.pending_confirmation
        if pending and pending.get("kind") == "cancel_appointment":
            if plan.needs_clarification:
                prompt = str(pending.get("confirm_prompt"))
                return ActionExecutionOutcome(
                    intent_label="permission_clarification_needed",
                    reply_text=f"Before I cancel your appointment: {prompt}",
                    navigation_target="care",
                    clarification_needed=True,
                )
            if not plan.is_explicit_confirm:
                session.pending_confirmation = None
                return ActionExecutionOutcome(
                    intent_label="appointment_cancel_aborted",
                    reply_text="Understood, your appointment stays active.",
                    navigation_target="care",
                )
            try:
                res = self.healthcare_bridge["cancel_appointment"](
                    pending["appointment_id"],
                    session_id=session.session_id,
                    confirmed=True,
                    reason=user_text[:200],
                )
                session.pending_confirmation = None
                return ActionExecutionOutcome(
                    intent_label="appointment_cancelled",
                    reply_text=f"Your simulated appointment ({res['confirmation_code']}) at {res['provider']['name']} has been cancelled in our records.",
                    navigation_target="care",
                    ui_actions=[
                        WebsiteUiAction(
                            action="cancel_appointment",
                            target_page="care",
                            params={"appointment_id": res["appointment_id"]},
                            status="executed",
                            message="Appointment cancelled.",
                            data=res,
                        )
                    ],
                    action_results=[{"action": "cancel_appointment", "ok": True, "appointment_id": res["appointment_id"]}],
                    healthcare_data=res,
                )
            except Exception as exc:
                return ActionExecutionOutcome(
                    intent_label="appointment_cancel_failed",
                    reply_text=f"I could not cancel the appointment because the API returned an error ({exc}).",
                    navigation_target="care",
                    ui_actions=[WebsiteUiAction(action="cancel_appointment", target_page="care", status="failed", message=str(exc))],
                    action_results=[{"action": "cancel_appointment", "ok": False, "error": str(exc)}],
                    failed=True,
                )

        try:
            appts_res = self.healthcare_bridge["list_appointments"](session.session_id)
        except Exception as exc:
            return ActionExecutionOutcome(
                intent_label="appointment_cancel_failed",
                reply_text=f"I couldn't inspect your appointments right now ({exc}).",
                navigation_target="care",
                failed=True,
            )
        active = [a for a in appts_res.get("appointments", []) if a.get("status") != "cancelled"]
        if not active:
            return ActionExecutionOutcome(
                intent_label="no_active_appointment",
                reply_text="There is no active appointment in this session to cancel.",
                navigation_target="care",
                healthcare_data=appts_res,
            )

        target = active[0]
        p_name = (target.get("provider") or {}).get("name", "your clinic")
        prompt = f"Say 'yes, cancel appointment' to cancel {p_name} on {target['scheduled_date']} ({target['confirmation_code']})."
        draft = {
            "kind": "cancel_appointment",
            "appointment_id": target["appointment_id"],
            "provider_name": p_name,
            "scheduled_date": target["scheduled_date"],
            "confirmation_code": target["confirmation_code"],
            "confirm_prompt": prompt,
        }
        session.pending_confirmation = draft
        return ActionExecutionOutcome(
            intent_label="appointment_cancel_confirmation_needed",
            reply_text=f"I found your simulated booking at {p_name} on {target['scheduled_date']} ({target['confirmation_code']}). Are you sure you want to cancel it?",
            navigation_target="care",
            ui_actions=[
                WebsiteUiAction(
                    action="cancel_appointment",
                    target_page="care",
                    params={"appointment_id": target["appointment_id"]},
                    status="awaiting_confirmation",
                    message=prompt,
                )
            ],
            pending_confirmation=PendingConfirmationSummary(
                kind="cancel_appointment",
                title=f"Cancel {target['confirmation_code']}?",
                summary=f"{p_name} | {target['scheduled_date']}",
                confirm_prompt=prompt,
                target_id=target["appointment_id"],
                details=draft,
            ),
            next_question=prompt,
        )

    def _act_reschedule_appointment(
        self,
        *,
        plan: IntentPlan,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> ActionExecutionOutcome:
        del user_text, context, language
        assert self.healthcare_bridge is not None
        pending = session.pending_confirmation
        if pending and pending.get("kind") == "reschedule_appointment":
            if plan.needs_clarification:
                prompt = str(pending.get("confirm_prompt"))
                return ActionExecutionOutcome(
                    intent_label="permission_clarification_needed",
                    reply_text=f"Before updating your booking: {prompt}",
                    navigation_target="care",
                    clarification_needed=True,
                )
            if not plan.is_explicit_confirm:
                session.pending_confirmation = None
                return ActionExecutionOutcome(
                    intent_label="appointment_reschedule_aborted",
                    reply_text="Okay, I kept your existing appointment schedule unchanged.",
                    navigation_target="care",
                )
            try:
                res = self.healthcare_bridge["reschedule_appointment"](
                    pending["appointment_id"],
                    session_id=session.session_id,
                    scheduled_date=pending.get("scheduled_date"),
                    consultation_mode=pending.get("consultation_mode"),
                    provider_id=pending.get("provider_id"),
                    confirmed=True,
                )
                session.pending_confirmation = None
                return ActionExecutionOutcome(
                    intent_label="appointment_rescheduled",
                    reply_text=(
                        f"Your simulated appointment ({res['confirmation_code']}) has been updated to "
                        f"{res['provider']['name']} on {res['scheduled_date']} (wait {res['waiting_period_days']} days), "
                        f"and SafeBridge plan {res.get('safebridge_plan_id')} has been adapted."
                    ),
                    navigation_target="care",
                    ui_actions=[
                        WebsiteUiAction(
                            action="reschedule_appointment",
                            target_page="care",
                            params={"appointment_id": res["appointment_id"], "scheduled_date": res["scheduled_date"]},
                            status="executed",
                            message="Appointment rescheduled.",
                            data=res,
                        )
                    ],
                    action_results=[{"action": "reschedule_appointment", "ok": True, "appointment_id": res["appointment_id"]}],
                    healthcare_data=res,
                )
            except Exception as exc:
                return ActionExecutionOutcome(
                    intent_label="appointment_reschedule_failed",
                    reply_text=f"Rescheduling failed because the healthcare API returned an error ({exc}).",
                    navigation_target="care",
                    ui_actions=[WebsiteUiAction(action="reschedule_appointment", target_page="care", status="failed", message=str(exc))],
                    action_results=[{"action": "reschedule_appointment", "ok": False, "error": str(exc)}],
                    failed=True,
                )

        try:
            appts_res = self.healthcare_bridge["list_appointments"](session.session_id)
            active = [a for a in appts_res.get("appointments", []) if a.get("status") != "cancelled"]
        except Exception as exc:
            return ActionExecutionOutcome(
                intent_label="appointment_reschedule_failed",
                reply_text=f"Could not inspect appointments right now ({exc}).",
                navigation_target="care",
                failed=True,
            )
        if not active:
            return ActionExecutionOutcome(
                intent_label="no_active_appointment",
                reply_text="You don't have an active appointment yet to reschedule or move earlier. Let's look at providers on Care & Booking.",
                navigation_target="care",
                healthcare_data=appts_res,
            )

        target = active[0]
        p_name = (target.get("provider") or {}).get("name", "current provider")
        earlier_options: list[dict[str, Any]] = []
        if "find_earlier_appointments" in self.healthcare_bridge:
            try:
                eo = self.healthcare_bridge["find_earlier_appointments"](
                    target["appointment_id"], session_id=session.session_id
                )
                earlier_options = list(eo.get("earlier_options") or [])
            except Exception:
                earlier_options = []

        chosen_provider_id = plan.provider_hint or target["provider"]["provider_id"]
        chosen_provider_name = p_name
        if plan.wants_earlier and not plan.preferred_date and not plan.provider_hint and earlier_options:
            chosen_provider_id = earlier_options[0]["provider_id"]
            chosen_provider_name = earlier_options[0]["name"]
        elif plan.provider_hint:
            found_p = self._resolve_provider_by_hint(plan.provider_hint)
            if found_p:
                chosen_provider_name = found_p["name"]

        prompt = f"Say 'confirm reschedule' to update your booking ({target['confirmation_code']}) to {chosen_provider_name}"
        if plan.preferred_date:
            prompt += f" on {plan.preferred_date}"
        prompt += "."

        draft = {
            "kind": "reschedule_appointment",
            "appointment_id": target["appointment_id"],
            "provider_id": chosen_provider_id if chosen_provider_id != target["provider"]["provider_id"] else None,
            "provider_name": chosen_provider_name,
            "scheduled_date": plan.preferred_date,
            "consultation_mode": plan.mode,
            "earlier_options": earlier_options[:3],
            "confirm_prompt": prompt,
        }
        session.pending_confirmation = draft

        extra = ""
        if earlier_options:
            top_early = ", ".join(
                f"{o['name']} ({o['next_available_days']}d wait, INR {o['fee_inr']})" for o in earlier_options[:2]
            )
            extra = f" Faster simulated options available: {top_early}."
        reply = (
            f"Your current simulated appointment is with {p_name} on {target['scheduled_date']} "
            f"({target['waiting_period_days']}d wait).{extra} {prompt}"
        )
        return ActionExecutionOutcome(
            intent_label="appointment_reschedule_confirmation_needed",
            reply_text=reply,
            navigation_target="care",
            ui_actions=[
                WebsiteUiAction(
                    action="reschedule_appointment",
                    target_page="care",
                    params={"appointment_id": target["appointment_id"], "earlier_count": len(earlier_options)},
                    status="awaiting_confirmation",
                    message=prompt,
                    data={"appointment": target, "earlier_options": earlier_options},
                )
            ],
            pending_confirmation=PendingConfirmationSummary(
                kind="reschedule_appointment",
                title=f"Reschedule {target['confirmation_code']}?",
                summary=f"Current: {p_name} ({target['scheduled_date']})",
                confirm_prompt=prompt,
                target_id=target["appointment_id"],
                details=draft,
            ),
            healthcare_data={"appointment": target, "earlier_options": earlier_options},
            next_question=prompt,
        )

    def _act_get_safebridge_plan(
        self,
        *,
        plan: IntentPlan,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> ActionExecutionOutcome:
        del plan, user_text, context
        assert self.healthcare_bridge is not None
        try:
            bundle = (
                self.healthcare_bridge["get_session_safebridge"](session.session_id)
                if "get_session_safebridge" in self.healthcare_bridge
                else {"has_plan": False, "plan": None, "next_activity": None, "appointment": None}
            )
        except Exception as exc:
            return ActionExecutionOutcome(
                intent_label="safebridge_load_failed",
                reply_text=f"I navigated to SafeBridge, though loading the waiting-period plan hit an error ({exc}).",
                navigation_target="safebridge",
                ui_actions=[
                    WebsiteUiAction(action="get_safebridge_plan", target_page="safebridge", status="failed", message=str(exc))
                ],
                action_results=[{"action": "get_safebridge_plan", "ok": False, "error": str(exc)}],
                failed=True,
            )

        session.active_page = "safebridge"
        next_act = (bundle.get("next_activity") or {}).get("next_activity")
        if next_act:
            session.latest_safebridge_activity_id = next_act.get("activity_id")

        appt = bundle.get("appointment")
        if bundle.get("has_plan") and bundle.get("plan"):
            plan_data = bundle["plan"]
            days_rem = (bundle.get("next_activity") or {}).get("days_remaining", plan_data.get("waiting_days"))
            appt_part = ""
            if appt and appt.get("provider"):
                appt_part = f"Your upcoming simulated visit is with {appt['provider']['name']} on {appt['scheduled_date']} ({days_rem} days left). "
            act_part = ""
            if next_act:
                act_part = f"Next SafeBridge activity: {next_act['title']} — {next_act['conversational_prompt']}"
            reply = f"Opening SafeBridge. {appt_part}{act_part}".strip()
            if language == "hi":
                reply = f"सेफब्रिज खोल रही हूँ। {appt_part or ''}{act_part or ''}".strip()
            elif language == "te":
                reply = f"సేఫ్‌బ్రిడ్జ్ తెరుస్తున్నాను. {appt_part or ''}{act_part or ''}".strip()
        else:
            reply = "Opening SafeBridge. You don't have an active waiting-period plan in this session yet — once you simulate or link an appointment, your daily pacing plan appears here."

        return ActionExecutionOutcome(
            intent_label="safebridge_plan_loaded",
            reply_text=reply,
            navigation_target="safebridge",
            ui_actions=[
                WebsiteUiAction(
                    action="get_safebridge_plan",
                    target_page="safebridge",
                    status="executed",
                    message="Loaded SafeBridge waiting plan.",
                    data=bundle,
                )
            ],
            action_results=[{"action": "get_safebridge_plan", "ok": True, "has_plan": bool(bundle.get("has_plan"))}],
            healthcare_data=bundle,
        )

    def _act_prepare_handoff(
        self,
        *,
        plan: IntentPlan,
        session: AnonymousSession,
        user_text: str,
        context: dict[str, Any],
        language: LanguageCode,
    ) -> ActionExecutionOutcome:
        del user_text, language
        assert self.healthcare_bridge is not None
        session.active_page = "handoff"
        try:
            preview = self.healthcare_bridge["create_handoff_preview"](
                {
                    "session_id": session.session_id,
                    "patient_id": str(context.get("patient_id") or session.session_id),
                    "patient_alias": str(context.get("patient_alias") or "Patient (Local Session)"),
                    "notes": "Prepared from conversation; awaiting explicit patient approval before PDF export.",
                }
            )
            session.pending_handoff_draft_id = preview["draft_id"]
        except Exception as exc:
            return ActionExecutionOutcome(
                intent_label="clinical_handoff_preview_failed",
                reply_text=f"I navigated to Clinical Handoff, though preparing the draft failed ({exc}).",
                navigation_target="handoff",
                ui_actions=[WebsiteUiAction(action="prepare_clinical_handoff", target_page="handoff", status="failed", message=str(exc))],
                failed=True,
            )

        reply = (
            f"Opening Clinical Handoff with draft preview {preview['draft_id']} ready. "
            "Nothing is exported until you review and say 'approve handoff'."
        )
        return ActionExecutionOutcome(
            intent_label="clinical_handoff_preview",
            reply_text=reply,
            navigation_target="handoff",
            ui_actions=[
                WebsiteUiAction(
                    action="prepare_clinical_handoff",
                    target_page="handoff",
                    params={"draft_id": preview["draft_id"]},
                    status="executed",
                    message="Prepared editable handoff preview.",
                    data=preview,
                )
            ],
            action_results=[{"action": "prepare_clinical_handoff", "ok": True, "draft_id": preview["draft_id"]}],
            healthcare_data=preview,
            next_question="Would you like to review or approve the clinical handoff PDF?",
        )
