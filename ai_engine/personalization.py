"""Multilingual localization, DiSC communication adaptation, BACE barriers, and wellness guidance."""

from __future__ import annotations

import re

from ai_engine.schemas import DiscStyle, LanguageCode

# Script detection ranges for Indian languages.
_KANNADA_RE = re.compile(r"[\u0C80-\u0CFF]")
_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

_LANG_REQUEST_MAP: dict[str, LanguageCode] = {
    "english": "en",
    "kannada": "kn",
    "ಕನ್ನಡ": "kn",
    "telugu": "te",
    "తెలుగు": "te",
    "hindi": "hi",
    "हिन्दी": "hi",
    "हिंदी": "hi",
    "tamil": "ta",
    "தமிழ்": "ta",
}

_BACE_PATTERNS: dict[str, tuple[re.Pattern[str], str]] = {
    "cost_financial": (
        re.compile(r"\b(?:cost|expensive|money|afford|fee|fees|budget|financial|free|cheap|paisa|kharch|dabbu|selavu|hana)\b", re.I),
        "Tele-MANAS (14416) offers free, government-supported 24/7 confidential mental health counseling.",
    ),
    "stigma_privacy": (
        re.compile(
            r"\b(?:stigma|judge|judged|judgment|embarrass|shame|family\s+(?:will\s+|might\s+|may\s+)?find\s+out|privacy|anonymous|private|secret|nobody\s+know|what\s+people\s+think|log\s+kya|parivaar)\b",
            re.I,
        ),
        "Your AURA session is completely anonymous with no login required, and your personal files stay locally on your device.",
    ),
    "time_scheduling": (
        re.compile(r"\b(?:no time|busy|schedule|classes|exam|work|long wait|waiting|hours|time nahi|samay)\b", re.I),
        "We can break things into calm 15-minute steps or 5-minute check-ins that fit around your schedule.",
    ),
    "language_literacy": (
        re.compile(r"\b(?:language|understand|english hard|jargon|explain simply|kannada|telugu|hindi|tamil|mother tongue)\b", re.I),
        "You can talk with AURA in English, Kannada, Telugu, Hindi, or Tamil anytime without medical jargon.",
    ),
    "navigation_logistics": (
        re.compile(r"\b(?:where to go|how to book|appointment|clinic|hospital|far|transport|travel|confused how)\b", re.I),
        "AURA can connect with SafeBridge referrals or walk you through finding nearby care step by step.",
    ),
    "trust_past_experience": (
        re.compile(
            r"\b(?:bad\s+experience|don't\s+trust|scared\s+of\s+(?:what\s+the\s+)?doctor|afraid\s+of\s+(?:the\s+)?doctor|medication\s+fear|side\s+effects|(?:scared|afraid|worried|nervous).{0,25}doctor)\b",
            re.I,
        ),
        "You stay in full control—we can prepare simple questions for your clinician so you feel heard and respected.",
    ),
}

LOCALIZED_MESSAGES: dict[str, dict[LanguageCode, str]] = {
    "empathy_default": {
        "en": "I'm here with you. Take a slow breath—we can take one small, manageable step at a time.",
        "hi": "मैं आपके साथ हूँ। एक गहरी और शांत सांस लें—हम एक समय में एक छोटा, आसान कदम उठाएंगे।",
        "kn": "ನಾನು ನಿಮ್ಮೊಂದಿಗೆ ಇದ್ದೇನೆ. ನಿಧಾನವಾಗಿ ಉಸಿರಾಡಿ—ನಾವು ಒಂದೊಂದೇ ಸಣ್ಣ ಹೆಜ್ಜೆಯನ್ನು ತೆಗೆದುಕೊಳ್ಳೋಣ.",
        "te": "నేను మీతో ఉన్నాను. నెమ్మదిగా శ్వాస తీసుకోండి—మనం ఒక్కో చిన్న అడుగు వేద్దాం.",
        "ta": "நான் உங்களுடன் இருக்கிறேன். மெதுவாக மூச்சு விடுங்கள்—நாம் ஒரு நேரத்தில் ஒரு சிறிய அடியாக எடுத்து வைப்போம்.",
    },
    "stress_guidance": {
        "en": "Try a gentle 4-4-6 breath: breathe in for 4 seconds, hold for 4, and exhale slowly for 6. When you're ready, we can clear distracting windows or break one task into 15-minute steps.",
        "hi": "धीमी 4-4-6 सांस लेने की कोशिश करें: 4 सेकंड सांस लें, 4 सेकंड रोकें, और 6 सेकंड में धीरे से छोड़ें। जब आप तैयार हों, हम काम को छोटे 15-मिनट के चरणों में बाँट सकते हैं।",
        "kn": "ನಿಧಾನವಾಗಿ 4-4-6 ಉಸಿರಾಟವನ್ನು ಪ್ರಯತ್ನಿಸಿ: 4 ಸೆಕೆಂಡ್ ಉಸಿರು ಒಳಗೆ ತೆಗೆದುಕೊಳ್ಳಿ, 4 ಸೆಕೆಂಡ್ ಹಿಡಿದಿಡಿ, 6 ಸೆಕೆಂಡ್ ನಿಧಾನವಾಗಿ ಬಿಡಿ. ನಂತರ ಕೆಲಸವನ್ನು 15 ನಿಮಿಷಗಳ ಸಣ್ಣ ಭಾಗಗಳಾಗಿ ವಿಂಗಡಿಸೋಣ.",
        "te": "నెమ్మదిగా 4-4-6 శ్వాసను ప్రయత్నించండి: 4 సెకన్లు శ్వాస తీసుకోండి, 4 సెకన్లు ఆపండి, 6 సెకన్లు నెమ్మదిగా వదలండి. ఆ తర్వాత పనిని 15 నిమిషాల చిన్న భాగాలుగా చేద్దాం.",
        "ta": "மெதுவான 4-4-6 சுவாசத்தை முயற்சிக்கவும்: 4 வினாடிகள் மூச்சை உள்ளிழுத்து, 4 வினாடிகள் நிறுத்தி, 6 வினாடிகள் மெதுவாக வெளியிடவும். பின்னர் பணிகளை 15 நிமிட சிறிய படிகளாகப் பிரிக்கலாம்.",
    },
    "sleep_guidance": {
        "en": "For calmer sleep tonight: dim bright screens, step away from stressful work 30 minutes before bed, sip warm water, and write tomorrow's top note so your mind can rest. I can also offer Night Wind-Down if you'd like.",
        "hi": "आज रात बेहतर नींद के लिए: स्क्रीन की रोशनी कम करें, सोने से 30 मिनट पहले काम बंद करें, और कल का एक छोटा नोट लिखकर मन को आराम दें। चाहें तो मैं नाइट वाइंड-डाउन शुरू कर सकता हूँ।",
        "kn": "ಇಂದು ರಾತ್ರಿ ಶಾಂತ ನಿದ್ರೆಗಾಗಿ: ಪರದೆಯ ಬೆಳಕನ್ನು ಕಡಿಮೆ ಮಾಡಿ, ಮಲಗುವ 30 ನಿಮಿಷ ಮೊದಲು ಕೆಲಸದಿಂದ ವಿರಾಮ ತೆಗೆದುಕೊಳ್ಳಿ. ಬೇಕಿದ್ದರೆ ನಾನು ನೈಟ್ ವೈಂಡ್-ಡೌನ್ ಸಹಾಯ ಮಾಡಬಲ್ಲೆ.",
        "te": "ఈ రాత్రి ప్రశాంతమైన నిద్ర కోసం: స్క్రీన్ కాంతిని తగ్గించండి, పడుకోవడానికి 30 నిమిషాల ముందు పని ఆపి విశ్రాంతి తీసుకోండి. మీకు కావాలంటే నైట్ వైండ్-డౌన్ ప్రారంభించగలను.",
        "ta": "இன்று இரவு அமைதியான தூக்கத்திற்கு: திரையின் ஒளியைக் குறைத்து, தூங்குவதற்கு 30 நிமிடங்களுக்கு முன் வேலையிலிருந்து விலகுங்கள். நீங்கள் விரும்பினால் இரவு ஓய்வு பயன்முறையைப் பரிந்துரைக்கலாம்.",
    },
    "crisis_support": {
        "en": "You matter, and you don't have to carry this alone right now. Please connect immediately with free, confidential human support at Tele-MANAS: 14416 (or 1-800-891-4416), or call emergency services at 112 if you are in immediate danger.",
        "hi": "आप बहुत महत्वपूर्ण हैं और आपको यह अकेले नहीं झेलना है। कृपया अभी टेली-मानस (Tele-MANAS) पर 14416 (या 1-800-891-4416) पर निःशुल्क और गोपनीय सहायता लें, या तत्काल खतरे में 112 पर कॉल करें।",
        "kn": "ನೀವು ತುಂಬಾ ಮುಖ್ಯರು, ಇದನ್ನು ನೀವು ಒಬ್ಬರೇ ಎದುರಿಸಬೇಕಾಗಿಲ್ಲ. ದಯವಿಟ್ಟು ತಕ್ಷಣ ಟೆಲಿ-ಮನಸ್ (Tele-MANAS) 14416 (ಅಥವಾ 1-800-891-4416) ಗೆ ಕರೆ ಮಾಡಿ, ಅಥವಾ ತುರ್ತು ಅಪಾಯದಲ್ಲಿದ್ದರೆ 112 ಗೆ ಕರೆ ಮಾಡಿ.",
        "te": "మీరు చాలా ముఖ్యమైనవారు, దీనిని మీరు ఒంటరిగా మోయాల్సిన అవసరం లేదు. దయచేసి వెంటనే Tele-MANAS 14416 (లేదా 1-800-891-4416) కు కాల్ చేయండి, లేదా అత్యవసర పరిస్థితిలో 112 కు కాల్ చేయండి.",
        "ta": "நீங்கள் மிகவும் முக்கியமானவர்; இதை நீங்கள் தனியாக சுமக்க வேண்டியதில்லை. தயவுசெய்து உடனடியாக Tele-MANAS 14416 (அல்லது 1-800-891-4416) என்ற எண்ணில் இலவச உதவி பெறுங்கள், அல்லது அவசர ஆபத்தில் 112 ஐ அழைக்கவும்.",
    },
    "non_diagnostic_boundary": {
        "en": "I cannot diagnose medical conditions or prescribe medication, as only a qualified doctor or mental health professional can do that. I can still support you calmly, help organize tasks, or connect you with care.",
        "hi": "मैं किसी बीमारी का निदान नहीं कर सकता और न ही दवा लिख सकता हूँ—यह केवल एक योग्य चिकित्सक ही कर सकते हैं। लेकिन मैं आपको शांत रखने, काम आसान करने या डॉक्टर से जुड़ने में मदद कर सकता हूँ।",
        "kn": "ನಾನು ಯಾವುದೇ ಕಾಯಿಲೆಯನ್ನು ನಿರ್ಣಯಿಸಲು ಅಥವಾ ಔಷಧಿಯನ್ನು ಸೂಚಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ—ಅದನ್ನು ಅರ್ಹ ವೈದ್ಯರು ಮಾತ್ರ ಮಾಡಬಹುದು. ಆದರೆ ನಾನು ನಿಮಗೆ ಶಾಂತವಾಗಿರಲು ಮತ್ತು ಸಹಾಯ ಪಡೆಯಲು ನೆರವಾಗಬಲ್ಲೆ.",
        "te": "నేను వైద్య నిర్ధారణ చేయలేను లేదా మందులు సూచించలేను—అది అర్హులైన వైద్యులు మాత్రమే చేయగలరు. కానీ నేను మీకు ప్రశాంతంగా సహాయం చేయగలను మరియు సంరక్షణతో కలపగలను.",
        "ta": "என்னால் நோயறிதல் செய்யவோ மருந்து பரிந்துரைக்கவோ முடியாது—அதை தகுதியான மருத்துவரே செய்ய முடியும். ஆனால் உங்களுக்கு அமைதியான ஆதரவையும் உதவியையும் வழங்க முடியும்.",
    },
}


def detect_language(user_text: str, explicit_language: str | None = None) -> LanguageCode:
    """Detect user's preferred language (en, kn, te, hi, ta) cleanly."""
    if explicit_language:
        norm = explicit_language.strip().lower()[:2]
        if norm in ("en", "kn", "te", "hi", "ta"):
            return norm  # type: ignore[return-value]

    lowered = user_text.lower()
    for name, code in _LANG_REQUEST_MAP.items():
        if re.search(rf"\b{re.escape(name)}\b", lowered) or name in lowered:
            if any(phrase in lowered for phrase in ("in ", "speak ", "reply ", "talk ", "language")):
                return code

    if _KANNADA_RE.search(user_text):
        return "kn"
    if _TELUGU_RE.search(user_text):
        return "te"
    if _TAMIL_RE.search(user_text):
        return "ta"
    if _DEVANAGARI_RE.search(user_text):
        return "hi"
    return "en"


def infer_disc_communication_style(user_text: str, prior_style: DiscStyle = "S") -> DiscStyle:
    """Infer preferred communication tone (D/I/S/C) strictly as non-clinical style."""
    text = user_text.lower()
    if any(w in text for w in ("quick", "brief", "bullet", "fast", "bottom line", "directly", "action now")):
        return "D"
    if any(w in text for w in ("explain why", "details", "how does", "step by step", "steps", "score", "privacy", "exact")):
        return "C"
    if any(w in text for w in ("excited", "friend", "chat", "talk", "share", "story", "feel better")):
        return "I"
    if any(w in text for w in ("calm", "gentle", "overwhelmed", "anxious", "slow", "scared", "tired", "nervous")):
        return "S"
    return prior_style


def style_guidance_for_prompt(style: DiscStyle) -> str:
    """Return non-diagnostic tone instruction for Gemini or template formatting."""
    return {
        "D": "Be concise, clear, and action-oriented with 1-2 short next options.",
        "I": "Be warm, encouraging, collaborative, and conversational.",
        "S": "Be very gentle, calm, steady, reassuring, and unhurried.",
        "C": "Be structured, transparent, clear about safety/privacy, and well-organized.",
    }[style]


def detect_bace_barriers(user_text: str, existing: list[str] | None = None) -> tuple[list[str], list[str]]:
    """Identify BACE-inspired healthcare accessibility barriers and supportive tips."""
    found = list(existing or [])
    tips: list[str] = []
    for barrier_key, (pattern, tip) in _BACE_PATTERNS.items():
        if pattern.search(user_text):
            if barrier_key not in found:
                found.append(barrier_key)
            tips.append(tip)
    return found, tips
