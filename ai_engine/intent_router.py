"""Structured multilingual intent recognition and deterministic allowlist validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re
from typing import Any

from ai_engine.personalization import classify_permission_utterance
from ai_engine.schemas import AllowedPageId, LanguageCode


ALLOWED_PAGES: frozenset[str] = frozenset(
    {
        "home",
        "talk",
        "care",
        "safebridge",
        "resources",
        "desktop",
        "handoff",
        "settings",
        "cloak",
    }
)

ALLOWED_WEBSITE_ACTIONS: frozenset[str] = frozenset(
    {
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
    }
)

_PAGE_KEYWORDS: dict[AllowedPageId, tuple[str, ...]] = {
    "cloak": (
        "quick cloak",
        "cloak screen",
        "cloak mode",
        "activate cloak",
        "enable cloak",
        "study planner",
        "semester study planner",
        "hide this screen",
        "hide the screen",
        "hide screen",
        "क्विक क्लोक",
        "स्टडी प्लानर",
        "स्क्रीन छुपा",
        "క్విక్ క్లోక్",
        "స్టడీ ప్లానర్",
        "స్క్రీన్ దాచు",
        "ಸ್ಟಡಿ ಪ್ಲಾನರ್",
        "ಪರದೆ ಮರೆಮಾಡಿ",
        "ஸ்டடி பிளானர்",
        "திரையை மறை",
        "screen chupao",
        "cloak chalu",
        "cloak on",
    ),
    "safebridge": (
        "safebridge",
        "safe bridge",
        "waiting plan",
        "waiting support",
        "waiting room plan",
        "सेफब्रिज",
        "सेफ ब्रिज",
        "वेटिंग प्लान",
        "సేఫ్‌బ్రిడ్జ్",
        "సేఫ్ బ్రిడ్జ్",
        "వెయిటింగ్ ప్లాన్",
        "ಸೇಫ್‌ಬிரிಡ್ಜ್",
        "ಸೇಫ್ ಬ್ರಿಡ್ಜ್",
        "சேஃப்பிரிட்ஜ்",
    ),
    "handoff": (
        "clinical handoff",
        "handoff page",
        "doctor summary page",
        "handoff report",
        "क्लीनिकल हैंडऑफ",
        "क्लिनिकल हैंडऑफ",
        "हैंडऑफ",
        "క్లినికల్ హ్యాండ్‌ఆఫ్",
        "హ్యాండ్‌ఆఫ్",
        "ಕ್ಲಿನಿಕಲ್ ಹ್ಯಾಂಡ್‌ಆಫ್",
        "கிளினிக்கல் ஹேண்ட்ஆஃப்",
    ),
    "care": (
        "care & booking",
        "care and booking",
        "booking page",
        "hospitals page",
        "clinics page",
        "find care",
        "కేర్ పేజీ",
        "బుకింగ్ పేజీ",
        "बुकिंग पेज",
        "अस्पताल पेज",
    ),
    "resources": (
        "wellbeing resources",
        "mental wellbeing resources",
        "resources page",
        "coping resources",
        "coping guides",
        "wellbeing guides",
        "मानसिक स्वास्थ्य संसाधन",
        "माइंडफुलनेस संसाधन",
        "వనరులు పేజీ",
        "సహాయ వనరులు",
        "ಸಂಪನ್ಮೂಲಗಳು",
        "மனநல வளங்கள்",
    ),
    "desktop": (
        "desktop companion",
        "desktop page",
        "desktop workspace page",
        "डेस्कटॉप साथी",
        "डेस्कटॉप पेज",
        "డెస్క్‌టాప్ పేజీ",
        "డెస్క్‌టాప్ కంపానియన్",
        "ಡೆಸ್ಕ್‌ಟಾಪ್ ಪುಟ",
        "டெஸ்க்டாப் பக்கம்",
    ),
    "settings": (
        "settings & privacy",
        "settings and privacy",
        "privacy settings",
        "settings page",
        "open settings",
        "consent settings",
        "सेटिंग्स",
        "गोपनीयता सेटिंग्स",
        "సెట్టింగ్‌లు",
        "గోప్యత సెట్టింగ్స్",
        "ಸೆಟ್ಟಿಂಗ್‌ಗಳು",
        "அமைப்புகள்",
    ),
    "talk": (
        "talk to aura",
        "talk page",
        "chat page",
        "voice assistant page",
        "ओरा से बात",
        "टाक पेज",
        "మాట్లాడే పేజీ",
    ),
    "home": (
        "home page",
        "homepage",
        "landing page",
        "main page",
        "overview page",
        "return to home",
        "return home",
        "go to home",
        "go back home",
        "back to home",
        "navigate home",
        "take me home",
        "take me to home",
        "go home",
        "होम पेज",
        "होम पर जा",
        "होम पर वापस",
        "मुख्य पृष्ठ",
        "హోమ్ పేజీ",
        "హోమ్‌కు వెళ్ళ",
        "హోమ్ కి వెళ్ళ",
        "మొదటి పేజీ",
        "ಹೋಮ್ ಪುಟ",
        "ಮುಖಪುಟ",
        "முகப்பு",
        "ஹோம் பக்கம்",
        "home pe jao",
        "ghar pe",
        "home ki vellu",
    ),
}

_NAVIGATION_VERBS = (
    "take me",
    "go to",
    "go back",
    "return to",
    "navigate",
    "open ",
    "show ",
    "switch to",
    "bring me",
    "visit ",
    "jao",
    "chalo",
    "le chalo",
    "dikhao",
    "kholo",
    "जाओ",
    "चलो",
    "ले चलो",
    "दिखाओ",
    "खोलो",
    "వెళ్ళ",
    "తీసుకెళ్ళ",
    "చూపించు",
    "ఓపెన్",
    "తెరువు",
    "ಹೋಗಿ",
    "ತೋರಿಸಿ",
    "ತೆರೆಯಿರಿ",
    "செல்",
    "காட்டு",
    "திற",
)

_CONTRAST_TOPIC_RE = re.compile(
    r"\b(?:but|instead|wait|actually|however|rather|lekin|par|magar|kani|kaani|aana|aadre)\b"
    r"|(?:लेकिन|पर|मगर|बल्कि|కానీ|ಆದರೆ|ஆனால்)",
    re.IGNORECASE,
)

_CITY_SYNONYMS: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "बेंगलुरु": "Bengaluru",
    "బెంగళూరు": "Bengaluru",
    "ಬೆಂಗಳೂರು": "Bengaluru",
    "பெங்களூரு": "Bengaluru",
    "delhi": "New Delhi",
    "new delhi": "New Delhi",
    "दिल्ली": "New Delhi",
    "ఢిల్లీ": "New Delhi",
    "pune": "Pune",
    "पुणे": "Pune",
    "పుణె": "Pune",
    "mumbai": "Mumbai",
    "मुंबई": "Mumbai",
    "ముంబై": "Mumbai",
    "hyderabad": "Hyderabad",
    "हैदराबाद": "Hyderabad",
    "హైదరాబాద్": "Hyderabad",
    "ಹೈದರಾಬಾದ್": "Hyderabad",
    "goa": "Goa",
    "गोवा": "Goa",
    "గోవా": "Goa",
}

_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "government_hospital": (
        "government",
        "govt",
        "public hospital",
        "sarkari",
        "सरकारी",
        "ప్రభుత్వ",
        "గవర్నమెంట్",
        "ಸರ್ಕಾರಿ",
        "அரசு",
    ),
    "private_hospital": (
        "private",
        "प्राइवेट",
        "निजी",
        "ప్రైవేట్",
        "ಖಾಸಗಿ",
        "தனியார்",
    ),
    "medical_college": (
        "medical college",
        "teaching hospital",
        "मेडिकल कॉलेज",
        "మెడికల్ కాలేజ్",
        "ಮೆಡಿಕಲ್ ಕಾಲೇಜ್",
        "மருத்துவக் கல்லூரி",
    ),
    "ngo": (
        "ngo",
        "community clinic",
        "sliding scale",
        "charity",
        "स्वयंसेवी",
        "एनजीओ",
        "ఎన్జీఓ",
    ),
}

_PROVIDER_ALIAS_MAP: dict[str, str] = {
    "nimhans": "prov_govt_nimhans",
    "निमहंस": "prov_govt_nimhans",
    "నిమ్హాన్స్": "prov_govt_nimhans",
    "ihbas": "prov_govt_ihbas",
    "इहबास": "prov_govt_ihbas",
    "sangath": "prov_ngo_sangath",
    "संगठ": "prov_ngo_sangath",
    "mindcare": "prov_ngo_mindcare",
    "mind care": "prov_ngo_mindcare",
    "sassoon": "prov_medcollege_pune",
    "osmania": "prov_medcollege_hyderabad",
    "gandhi": "prov_medcollege_hyderabad",
    "nanavati": "prov_private_mumbai",
    "st john": "prov_private_bengaluru",
    "st. john": "prov_private_bengaluru",
}


@dataclass
class IntentPlan:
    """Validated structured plan derived from user utterance and optional AI extraction."""

    website_action: str | None = None
    navigation_target: AllowedPageId | None = None
    category: str | None = None
    city: str | None = None
    max_fee: int | None = None
    mode: str | None = None
    provider_hint: str | None = None
    preferred_date: str | None = None
    resource_topic: str | None = None
    screening_instrument: str | None = None
    is_healthcare: bool = False
    is_booking_request: bool = False
    is_explicit_confirm: bool = False
    is_topic_switch: bool = False
    wants_earlier: bool = False
    wants_handoff_nav_only: bool = False
    needs_clarification: bool = False
    clarification_question: str | None = None
    detected_intents: list[str] = field(default_factory=list)


def validate_page_id(raw: str | None) -> AllowedPageId | None:
    """Validate page ID against the strict ALLOWED_PAGES allowlist."""
    if not raw or not isinstance(raw, str):
        return None
    norm = raw.strip().lower()
    if norm in ALLOWED_PAGES:
        return norm  # type: ignore[return-value]
    for page_id, keywords in _PAGE_KEYWORDS.items():
        if any(kw in norm for kw in keywords):
            return page_id
    return None


def validate_website_action(raw: str | None) -> str | None:
    """Allow only explicitly approved website action identifiers."""
    if not raw or not isinstance(raw, str):
        return None
    norm = raw.strip().lower()
    return norm if norm in ALLOWED_WEBSITE_ACTIONS else None


def extract_relative_date(text: str) -> str | None:
    """Extract YYYY-MM-DD or simple relative day phrases into ISO date."""
    iso_m = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    if iso_m:
        return iso_m.group(1)
    lower = text.lower()
    today = datetime.now(timezone.utc).date()
    if any(w in lower for w in ("tomorrow", "कल", "రేపు", "ನಾಳೆ", "நாளை")):
        return (today + timedelta(days=1)).isoformat()
    if any(w in lower for w in ("next week", "अगले हफ्ते", "వచ్చే వారం")):
        return (today + timedelta(days=7)).isoformat()
    days_m = re.search(r"\b(?:in|after)\s+(\d{1,2})\s+days?\b", lower)
    if days_m:
        n = max(1, min(int(days_m.group(1)), 60))
        return (today + timedelta(days=n)).isoformat()
    return None


def extract_provider_hint(text: str, discovered_ids: list[str] | None = None) -> str | None:
    """Extract an explicitly named care provider ID from user text."""
    lower = text.lower()
    for alias, pid in _PROVIDER_ALIAS_MAP.items():
        if alias in lower:
            return pid
    id_m = re.search(r"\b(prov_[a-z0-9_]+)\b", lower)
    if id_m:
        return id_m.group(1)
    if discovered_ids:
        num_m = re.search(r"\b(?:option|choice|number|#)\s*([1-5])\b|\b(first|second|third)\b", lower)
        if num_m:
            word_map = {"first": 1, "second": 2, "third": 3}
            idx = int(num_m.group(1)) if num_m.group(1) else word_map.get(num_m.group(2) or "", 0)
            if 1 <= idx <= len(discovered_ids):
                return discovered_ids[idx - 1]
    return None


def _detect_page_navigation(lower: str) -> AllowedPageId | None:
    """Detect explicit page navigation instructions across supported languages."""
    for page_id, keywords in _PAGE_KEYWORDS.items():
        if page_id == "cloak" and any(kw in lower for kw in keywords):
            return "cloak"

    has_nav_verb = any(v in lower for v in _NAVIGATION_VERBS)
    for page_id in ("safebridge", "handoff", "care", "resources", "desktop", "settings", "talk", "home"):
        for kw in _PAGE_KEYWORDS[page_id]:
            if kw in lower:
                # Home bare phrases like "return home" or "go home" work cleanly; avoid false triggers on "at home".
                if page_id == "home" and kw == "home" and not has_nav_verb:
                    continue
                if page_id in ("safebridge", "handoff", "care", "resources", "settings", "home"):
                    return page_id
                if has_nav_verb:
                    return page_id

    if has_nav_verb and re.search(r"\bhome\b", lower):
        return "home"
    if has_nav_verb and any(w in lower for w in ("safebridge", "waiting plan")):
        return "safebridge"
    if has_nav_verb and any(w in lower for w in ("handoff", "clinical summary", "doctor summary")):
        return "handoff"
    return None


def _detect_healthcare_filters(text: str) -> tuple[str | None, str | None, int | None, str | None]:
    """Extract category, city, max_fee, and consultation mode cleanly."""
    lower = text.lower()
    category: str | None = None
    for cat, kws in _CATEGORY_KEYWORDS.items():
        if any(kw in lower for kw in kws):
            category = cat
            break

    city: str | None = None
    for token, canonical in _CITY_SYNONYMS.items():
        if token in lower:
            city = canonical
            break

    max_fee: int | None = None
    budget_m = re.search(r"\b(?:under|below|max|within|upto|up to)\s*(?:rs\.?|inr|₹)?\s*(\d{2,4})\b", lower)
    if budget_m:
        max_fee = int(budget_m.group(1))
    elif any(w in lower for w in ("free", "zero fee", "मुफ्त", "निशुल्क", "ఉచిత", "ಉಚಿತ", "இலவச")):
        max_fee = 0
    elif any(w in lower for w in ("affordable", "low cost", "cheap", "budget", "सस्ता", "कम खर्च", "తక్కువ ఖర్చు", "ಕಡಿಮೆ ವೆಚ್ಚ", "குறைந்த கட்டணம்")):
        max_fee = 100

    mode: str | None = None
    if any(w in lower for w in ("telehealth", "online", "video consult", "phone consult", "वीडियो", "ऑनलाइन", "ఆన్‌లైన్", "ಟೆಲಿಹೆಲ್ತ್")):
        mode = "telehealth"
    elif any(w in lower for w in ("in person", "in-person", "visit hospital", "offline", "प्रत्यक्ष", "నేరుగా")):
        mode = "in_person"
    elif "hybrid" in lower:
        mode = "hybrid"

    return category, city, max_fee, mode


def _resolve_pending_confirmation_decision(user_text: str, pending_kind: str | None) -> str:
    """Resolve explicit confirmation or abort while avoiding false 'cancel' collisions on cancel prompts."""
    lower = user_text.strip().lower()
    if any(w in lower for w in ("maybe", "not sure", "unsure", "should i", "?", "wait")):
        return "ambiguous"
    if pending_kind == "cancel_appointment":
        wants_keep = bool(
            re.search(
                r"\b(?:no|nope|don't|do not|never\s*mind|keep)\b|(?:nahi|mat|vaddu|beda|vendaam|रुक|मत|नहीं|వద్దు|ಬೇಡ)",
                lower,
            )
        )
        wants_confirm_cancel = bool(
            re.search(
                r"\b(?:yes|yeah|confirm|go ahead|proceed|ok|okay|sure|cancel it|haan|avunu|howdu|aama)\b|(?:हाँ|हां|అవును|ಹೌದು|ஆமாம்)",
                lower,
            )
        )
        if wants_keep and wants_confirm_cancel:
            return "ambiguous"
        if wants_keep:
            return "reject"
        if wants_confirm_cancel:
            return "approve"
        return "unrelated"
    return classify_permission_utterance(user_text)


def extract_structured_intent(
    user_text: str,
    *,
    language: LanguageCode,
    context: dict[str, Any] | None = None,
    discovered_provider_ids: list[str] | None = None,
    pending_confirmation: dict[str, Any] | None = None,
    ai_turn: Any | None = None,
) -> IntentPlan:
    """Recognize structured website, healthcare, navigation, and topic-switch intents."""
    del language  # Detection covers all 5 scripts and transliterations uniformly.
    ctx = context or {}
    text = user_text.strip()
    lower = text.lower()
    plan = IntentPlan()

    category, city, max_fee, mode = _detect_healthcare_filters(text)
    plan.category = category
    plan.city = city
    plan.max_fee = max_fee
    plan.mode = mode
    plan.provider_hint = extract_provider_hint(text, discovered_ids=discovered_provider_ids)
    plan.preferred_date = extract_relative_date(text)

    # 1. Quick Cloak by voice/text has immediate privacy priority.
    if ctx.get("action") == "activate_quick_cloak" or any(kw in lower for kw in _PAGE_KEYWORDS["cloak"]):
        plan.website_action = "activate_quick_cloak"
        plan.navigation_target = "cloak"
        plan.is_topic_switch = True
        plan.detected_intents.append("privacy_cloak")
        return plan

    # 2. Appointment cancellation / rescheduling / earlier options / status inquiry
    has_appt_noun = any(
        w in lower
        for w in (
            "appointment",
            "booking",
            "consultation",
            "visit",
            "slot",
            "अपॉइंटमेंट",
            "अपॉइंटमैंट",
            "बुकिंग",
            "अपाइंटमेंट",
            "అపాయింట్‌మెంట్",
            "అపాయింట్మెంట్",
            "బుకింగ్",
            "ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್",
            "ಅಪಾಯಿಂಟ್ಮೆಂಟ್",
            "அப்பாயிண்ட்மெண்ட்",
        )
    )
    wants_cancel = any(
        w in lower
        for w in ("cancel", "call off", "drop my", "रद्द", "कैंसल", "క్యాన్సిల్", "రద్దు", "ರದ್ದು", "ரத்து")
    )
    wants_reschedule = any(
        w in lower
        for w in (
            "reschedule",
            "change date",
            "change my",
            "move my",
            "postpone",
            "prepone",
            "earlier appointment",
            "earlier option",
            "earlier care",
            "sooner",
            "रीशेड्यूल",
            "तारीख बदल",
            "जल्दी अपॉइंटमेंट",
            "రీషెడ్యూల్",
            "తేదీ మార్చ",
            "త్వరగా",
            "ಮುಂದೂಡಿ",
            "ಬೇಗ ಅಪಾಯಿಂಟ್",
            "மாற்ற",
        )
    )
    wants_earlier = any(
        w in lower for w in ("earlier", "sooner", "faster", "wait less", "जल्दी", "త్వరగా", "బేగ", "ಬೇಗ", "முன்கூட்டியே")
    )
    wants_list_or_check = has_appt_noun and any(
        w in lower
        for w in (
            "check",
            "show",
            "list",
            "view",
            "when is",
            "what is my",
            "my booking",
            "my appointment",
            "upcoming",
            "status",
            "details",
            "do i have",
            "कब है",
            "दिखाओ",
            "चेक",
            "मेरी बुकिंग",
            "मेरा अपॉइंटमेंट",
            "ఎప్పుడు",
            "చూపించు",
            "చూడు",
            "నా బుకింగ్",
            "నా అపాయింట్",
            "ಯಾವಾಗ",
            "ತೋರಿಸಿ",
            "ಎப்போது",
            "காட்டு",
        )
    )
    wants_healthcare_details = any(
        p in lower
        for p in (
            "show my healthcare details",
            "my healthcare details",
            "healthcare details",
            "healthcare status",
            "mera healthcare",
            "నా హెల్త్‌కేర్ వివరాలు",
        )
    )

    if has_appt_noun and wants_cancel and "timer" not in lower and "break" not in lower:
        plan.website_action = "cancel_appointment"
        plan.navigation_target = "care"
        plan.is_healthcare = True
        plan.is_topic_switch = True
        if pending_confirmation and pending_confirmation.get("kind") == "cancel_appointment":
            dec = _resolve_pending_confirmation_decision(text, "cancel_appointment")
            plan.is_explicit_confirm = dec == "approve"
            plan.needs_clarification = dec == "ambiguous"
        plan.detected_intents.append("healthcare_request")
        return plan

    if has_appt_noun and (wants_reschedule or wants_earlier):
        plan.website_action = "reschedule_appointment"
        plan.wants_earlier = wants_earlier
        plan.navigation_target = "care"
        plan.is_healthcare = True
        plan.is_topic_switch = True
        if pending_confirmation and pending_confirmation.get("kind") == "reschedule_appointment":
            dec = _resolve_pending_confirmation_decision(text, "reschedule_appointment")
            plan.is_explicit_confirm = dec == "approve"
            plan.needs_clarification = dec == "ambiguous"
        plan.detected_intents.append("healthcare_request")
        return plan

    if wants_list_or_check or wants_healthcare_details:
        plan.website_action = "list_appointments"
        plan.navigation_target = "care"
        plan.is_healthcare = True
        plan.is_topic_switch = True
        plan.detected_intents.append("healthcare_request")
        return plan

    # 3. SafeBridge waiting plan inquiry or navigation
    if (
        "safebridge" in lower
        or "safe bridge" in lower
        or any(
            p in lower
            for p in (
                "waiting plan",
                "waiting activity",
                "next safebridge",
                "सेफब्रिज",
                "वेटिंग प्लान",
                "సేఫ్‌బ్రిడ్జ్",
                "వెయిటింగ్ ప్లాన్",
                "ಸೇಫ್‌ಬிரிಡ್ಜ್",
                "சேஃப்பிரிட்ஜ்",
            )
        )
    ) and not any(p in lower for p in ("accept activity", "complete activity", "done with activity", "skip activity", "decline activity")):
        plan.website_action = "get_safebridge_plan"
        plan.navigation_target = "safebridge"
        plan.is_healthcare = True
        plan.is_topic_switch = True
        plan.detected_intents.append("healthcare_request")
        return plan

    # 4. Wellbeing resources navigation / lookup
    if any(kw in lower for kw in _PAGE_KEYWORDS["resources"]) or any(
        p in lower
        for p in (
            "open breathing guide",
            "open sleep tips",
            "wellbeing guide",
            "show coping",
            "open helpline",
            "coping resources",
        )
    ):
        plan.website_action = "open_wellbeing_resource"
        plan.navigation_target = "resources"
        if "sleep" in lower:
            plan.resource_topic = "sleep"
        elif "breath" in lower or "calm" in lower:
            plan.resource_topic = "breathing"
        elif "exam" in lower or "study" in lower:
            plan.resource_topic = "academic"
        else:
            plan.resource_topic = "general"
        plan.is_topic_switch = True
        plan.detected_intents.append("wellbeing_resource")
        return plan

    # 5. Clinical Handoff explicit page navigation or preview (distinct from explicit approval to generate PDF)
    is_handoff_approve = any(
        p in lower for p in ("approve handoff", "approve clinical handoff", "generate handoff pdf", "export handoff pdf", "yes generate handoff")
    )
    nav_target = _detect_page_navigation(lower)
    if nav_target == "handoff" and not is_handoff_approve:
        plan.website_action = "prepare_clinical_handoff"
        plan.navigation_target = "handoff"
        plan.wants_handoff_nav_only = "preview" not in lower and "prepare" not in lower
        plan.is_healthcare = True
        plan.is_topic_switch = True
        plan.detected_intents.append("healthcare_request")
        return plan

    # 6. Pending healthcare confirmation reply (only if not switching away with a contrast clause/different request)
    has_care_discovery_or_booking = _looks_like_healthcare_discovery_or_booking(lower, plan)
    if pending_confirmation is not None and not has_care_discovery_or_booking and nav_target is None:
        kind = pending_confirmation.get("kind")
        perm = _resolve_pending_confirmation_decision(text, str(kind) if kind else None)
        if perm in ("approve", "reject", "ambiguous"):
            plan.website_action = str(kind) if kind else None
            plan.is_healthcare = True
            plan.is_explicit_confirm = perm == "approve"
            if perm == "ambiguous":
                plan.needs_clarification = True
            plan.detected_intents.append("healthcare_request")
            return plan

    # 7. Conversational booking / hospital & doctor discovery across languages
    if has_care_discovery_or_booking:
        plan.is_healthcare = True
        plan.is_topic_switch = True
        plan.detected_intents.append("healthcare_request")
        plan.navigation_target = "care"
        wants_book = any(
            w in lower
            for w in (
                "book",
                "schedule",
                "select",
                "choose",
                "confirm",
                "prepare booking",
                "बुक",
                "అపాయింట్",
                "బుక్",
                "ಬುಕ್",
                "புக்",
            )
        )
        # Disambiguate "I need to book an appointment" / "find a doctor" vs named provider selection
        if wants_book and plan.provider_hint:
            plan.is_booking_request = True
            if plan.provider_hint in (discovered_provider_ids or []) and any(
                p in lower for p in ("please book", "confirm", "yes book", "book appointment at", "book nimhans", "book ihbas", "book sangath")
            ):
                plan.website_action = "confirm_appointment"
                plan.is_explicit_confirm = True
            else:
                plan.website_action = "prepare_appointment"
        elif any(w in lower for w in ("select", "choose", "pick")) and plan.provider_hint:
            plan.is_booking_request = True
            plan.website_action = "prepare_appointment"
        else:
            plan.website_action = "discover_providers"
            plan.is_booking_request = wants_book
        return plan

    # 8. Pure explicit page navigation (Home, Settings, Desktop Companion, Talk to AURA)
    if nav_target is not None:
        plan.website_action = "navigate_page"
        plan.navigation_target = nav_target
        plan.is_topic_switch = True
        plan.detected_intents.append("navigation")
        return plan

    # 9. Optional Screening start command
    if any(w in lower for w in ("start phq", "start gad", "mental health screening", "take screening", "self reflection check", "depression check", "anxiety screening")):
        plan.website_action = "start_screening"
        plan.screening_instrument = "gad7" if "gad" in lower or "anxiety" in lower else "phq9"
        plan.is_topic_switch = True
        plan.detected_intents.append("screening")
        return plan

    # 10. Optional structured AI turn extraction fallback (validated strictly against allowlists!)
    if ai_turn is not None:
        validated_action = validate_website_action(getattr(ai_turn, "website_action", None))
        validated_page = validate_page_id(getattr(ai_turn, "target_page", None))
        raw_params = getattr(ai_turn, "action_params", None) or {}
        if validated_action or validated_page:
            plan.website_action = validated_action or ("navigate_page" if validated_page else None)
            plan.navigation_target = validated_page
            if isinstance(raw_params, dict):
                if isinstance(raw_params.get("category"), str) and raw_params["category"] in _CATEGORY_KEYWORDS:
                    plan.category = raw_params["category"]
                if isinstance(raw_params.get("city"), str):
                    plan.city = _CITY_SYNONYMS.get(raw_params["city"].lower(), raw_params["city"])
                if isinstance(raw_params.get("max_fee"), int) and raw_params["max_fee"] >= 0:
                    plan.max_fee = raw_params["max_fee"]
                if raw_params.get("mode") in ("in_person", "telehealth", "hybrid"):
                    plan.mode = raw_params["mode"]
            if validated_action in (
                "discover_providers",
                "prepare_appointment",
                "list_appointments",
                "cancel_appointment",
                "reschedule_appointment",
                "get_safebridge_plan",
                "prepare_clinical_handoff",
            ):
                plan.is_healthcare = True
                plan.is_topic_switch = True

    return plan


def _looks_like_healthcare_discovery_or_booking(lower: str, plan: IntentPlan) -> bool:
    """Detect natural healthcare discovery, doctor consultation, or appointment booking across languages."""
    if any(
        p in lower
        for p in (
            "book an appointment",
            "book appointment",
            "need an appointment",
            "want an appointment",
            "schedule an appointment",
            "schedule appointment",
            "consult a doctor",
            "consult doctor",
            "see a doctor",
            "see a psychiatrist",
            "see a therapist",
            "see a counselor",
            "find a doctor",
            "find doctor",
            "find hospital",
            "find me a government hospital",
            "government hospital",
            "govt hospital",
            "find clinic",
            "affordable hospital",
            "affordable clinic",
            "affordable care",
            "low cost clinic",
            "medical college",
            "ngo clinic",
            "show hospitals",
            "show providers",
            "mental health clinic",
            "hospital dikhao",
            "अपॉइंटमेंट बुक",
            "अपाइंटमेंट बुक",
            "अपॉइंटमेंट चाहिए",
            "अपाइंटमेंट चाहिए",
            "डॉक्टर से मिल",
            "सरकारी अस्पताल",
            "अस्पताल दिखा",
            "अस्पताल ढूंढ",
            "सस्ता इलाज",
            "ప్రభుత్వ ఆసుపత్రి",
            "ప్రభుత్వ హాస్పిటల్",
            "డాక్టర్‌ను కల",
            "డాక్టర్ ను కల",
            "డాక్టర్ కావాలి",
            "అపాయింట్‌మెంట్ కావాలి",
            "అపాయింట్‌మెంట్ బుక్",
            "ఆసుపత్రి చూపించు",
            "సెకండ్/గవర్నమెంట్ హాస్పిటల్",
            "ಸರ್ಕಾರಿ ಆಸ್ಪತ್ರೆ",
            "ವೈದ್ಯರನ್ನು ಭೇಟಿ",
            "ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಬೇಕು",
            "ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ಬುಕ್",
            "ஆஸ்பத்திரி",
            "அரசு மருத்துவமனை",
            "மருத்துவரை பார்க்க",
            "அப்பாயிண்ட்மெண்ட் வேண்டும்",
            "doctor se milna",
            "sarkari hospital",
            "appointment book karna",
            "doctor ni kalavali",
            "appointment book cheyali",
            "govt hospital chupinchu",
            "hospital chupinchu",
            "naku doctor kavali",
            "naku appointment kavali",
        )
    ):
        return True
    if plan.category in ("government_hospital", "medical_college", "ngo") and any(
        w in lower for w in ("find", "show", "need", "want", "book", "consult", "nearby", "search", "look")
    ):
        return True
    if plan.provider_hint and any(w in lower for w in ("book", "select", "choose", "prepare", "appointment", "consult")):
        return True
    return False


def has_contrast_topic_switch(user_text: str) -> bool:
    """Return True when the user uses a contrast marker like 'Okay, but I need...' to change topic."""
    return bool(_CONTRAST_TOPIC_RE.search(user_text))
