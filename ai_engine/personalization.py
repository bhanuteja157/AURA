"""Multilingual localization, adaptive DiSC/BACE personalization, voice permissions, and wellness mentoring."""

from __future__ import annotations

import re
from typing import Literal

from ai_engine.schemas import DiscStyle, LanguageCode

VerbosityLevel = Literal["concise", "balanced", "detailed"]
PermissionDecision = Literal["approve", "reject", "pause", "resume", "ambiguous", "unrelated"]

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

_TRANSLITERATED_LANG_CUES: dict[LanguageCode, re.Pattern[str]] = {
    "hi": re.compile(r"\b(?:mujhe|bahut|tanaav|chinta|neend|nahi|chahiye|madad|theek|karo|bhai|yaar|kaisey?|samajh)\b", re.I),
    "te": re.compile(r"\b(?:naku|naaku|koncham|undi|unnadi|cheppandi|cheyyandi|nidra|ledu|vaddu|avunu|baaga|kastam|chala)\b", re.I),
    "kn": re.compile(r"\b(?:nange|nanage|thumba|tumba|aagtide|aaguttide|maadi|heli|nidde|illa|beda|hudu|ottada|kashta)\b", re.I),
    "ta": re.compile(r"\b(?:enaku|enakku|romba|irukku|irukirathu|sollunga|pannunga|thookkam|illai|venda|aam|seri|kashtam)\b", re.I),
}

_BACE_PATTERNS: dict[str, tuple[re.Pattern[str], str]] = {
    "cost_financial": (
        re.compile(
            r"(?:\b(?:cost|expensive|money|afford|fee|fees|budget|financial|free|cheap|paisa|kharch|kharcha|dabbu|selavu|hana)\b|खर्च|पैसे|महंगा|డబ్బు|ఖర్చు|ಹಣ|ಖರ್ಚು|பணம்|செலவு)",
            re.I,
        ),
        "Tele-MANAS (14416) is completely free, and we can prioritize zero-fee or nominal-fee care options.",
    ),
    "stigma_privacy": (
        re.compile(
            r"(?:\b(?:stigma|judge|judged|judgment|embarrass|shame|family\s+(?:will\s+|might\s+|may\s+)?find\s+out|privacy|anonymous|private|secret|nobody\s+know|what\s+people\s+think|log\s+kya|parivaar|sharam)\b|शर्म|परिवार|गोपनीयता|పరువు|కుటుంబం|ಗೌಪ್ಯತೆ|குடும்பம்|தனியுரிமை)",
            re.I,
        ),
        "Everything stays anonymous here without login, and your files stay strictly on your local device.",
    ),
    "time_scheduling": (
        re.compile(
            r"(?:\b(?:no time|busy|schedule|classes|exam|work|long wait|waiting|hours|time nahi|samay|samayam)\b|समय|परीक्षा|సమయం|పరీక్ష|ಸಮಯ|ಪರೀಕ್ಷೆ|நேரம்|தேர்வு)",
            re.I,
        ),
        "We can break things into calm 15-minute steps or 5-minute check-ins around your schedule.",
    ),
    "language_literacy": (
        re.compile(
            r"(?:\b(?:language|understand|english hard|jargon|explain simply|kannada|telugu|hindi|tamil|mother tongue|bhasha|basha)\b|भाषा|తెలుగు|ಕನ್ನಡ|தமிழ்|हिन्दी)",
            re.I,
        ),
        "You can speak or mix English, Hindi, Telugu, Kannada, and Tamil anytime with plain, jargon-free guidance.",
    ),
    "navigation_logistics": (
        re.compile(
            r"\b(?:where to go|how to book|appointment|clinic|hospital|far|transport|travel|confused how|kaha jaye|ekkada)\b",
            re.I,
        ),
        "AURA can find affordable clinics and walk you through simulated booking step by step.",
    ),
    "trust_past_experience": (
        re.compile(
            r"\b(?:bad\s+experience|don't\s+trust|scared\s+of\s+(?:what\s+the\s+)?doctor|afraid\s+of\s+(?:the\s+)?doctor|medication\s+fear|side\s+effects|(?:scared|afraid|worried|nervous).{0,25}doctor)\b",
            re.I,
        ),
        "You stay in control—we can prepare two short questions so you feel heard and respected.",
    ),
}

_EMOTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "anxiety_worry": re.compile(r"(?:\b(?:anxious|anxiety|worried|worry|nervous|panic|fear|scared|tension|ghabrahat|bhayam|bhaya)\b|चिंता|घबराहट|ఆందోళన|ఆతృత|ಆತಂಕ|ಪದಬಡ|பயம்|பதட்டம்)", re.I),
    "overwhelm": re.compile(r"(?:\b(?:overwhelm|overwhelmed|too much|stuck|heavy|stressed|stress|tanaav|ottada|pressure)\b|तनाव|बोझ|ఒత్తిడి|ಒತ್ತಡ|மன அழுத்தம்)", re.I),
    "low_mood_sadness": re.compile(r"(?:\b(?:sad|down|lonely|empty|cry|crying|udaas|dukhi|baadha|bejar)\b|उदास|दुखी|బాధ|ಬೇಸರ|சோகம்)", re.I),
    "exhaustion_fatigue": re.compile(r"(?:\b(?:tired|exhausted|drained|burnout|burnt out|thak|romba tired|alupu|sustu)\b|थकान|अलावा|అలసట|ಆಯಾಸ|சோர்வு)", re.I),
    "sleep_distress": re.compile(r"(?:\b(?:sleep|insomnia|awake|nightmare|can't sleep|cannot sleep|neend|nidra|nidde|thookkam)\b|नींद|निद्रा|నిద్ర|ನಿದ್ರೆ|தூக்கம்)", re.I),
    "frustration": re.compile(r"(?:\b(?:frustrated|annoyed|irritated|angry|fed up)\b)", re.I),
}

_STRESSOR_PATTERNS: dict[str, re.Pattern[str]] = {
    "academic_exams": re.compile(r"(?:\b(?:exam|exams|test|assignment|homework|study|studies|semester|thesis|lab|deadline|backlog|padhai)\b|पढ़ाई|परीक्षा|పరీక్ష|ಪರೀಕ್ಷೆ|தேர்வு)", re.I),
    "sleep_schedule": re.compile(r"(?:\b(?:late night|3 am|2 am|can't sleep|insomnia|bedtime|night)\b|नींद|రాత్రి|ರಾತ್ರಿ|இரவு)", re.I),
    "financial_strain": re.compile(r"(?:\b(?:afford|expensive|fees|money|rent|loan|cost|budget|paisa|dabbu|hana)\b|खर्च|पैसे|డబ్బు|ಹಣ|பணம்)", re.I),
    "family_expectations": re.compile(r"(?:\b(?:parents|family|mother|father|mom|dad|parivaar|relatives|expectations)\b|परिवार|కుటుంబం|ಕುಟುಂಬ|குடும்பம்)", re.I),
    "hospital_waiting": re.compile(r"\b(?:wait|waiting|queue|days away|appointment|delayed|waiting room)\b", re.I),
    "digital_clutter": re.compile(r"\b(?:tabs|distracting|notifications|social media|too many windows|clutter)\b", re.I),
}

_INDIC_L = r"(?<![^\s,.;:!?'\"()\-\u0964])"
_INDIC_R = r"(?![^\s,.;:!?'\"()\-\u0964])"

_UNCERTAIN_OR_AMBIGUOUS_RE = re.compile(
    r"(?:\?|\b(?:maybe|perhaps|not sure|unsure|don't know|dont know|do not know|i guess|might|could|should i|let me think|think about it|wait a (?:sec|second|minute|bit)|what happens|explain first|or cancel|or not|shayad|pata nahi|kya karu|teliyadu|gottilla|theriyala|theriyadhu)\b)",
    re.I,
)
_CLEAR_APPROVE_RE = re.compile(
    rf"(?:\b(?:yes|yeah|yep|yup|sure|ok|okay|go ahead|please do|do it|sounds good|proceed|approve|approved|confirm|confirmed|haan|ha|theek hai|thik hai|karo|kardo|avunu|cheyyandi|cheyandi|hudu|maadi|madi|aam|aama|sari|seri)\b|{_INDIC_L}(?:हाँ|हां|अवुनु|అవును|ಹೌದು|ஆம்){_INDIC_R})",
    re.I,
)
_CLEAR_REJECT_RE = re.compile(
    rf"(?:\b(?:no|nope|nah|decline|declined|reject|cancel|stop|don't|dont|do not|never mind|skip it|nahi|na|mat karo|band karo|vaddu|vaddhu|aapu|beda|madi beda|venda|vendam)\b|{_INDIC_L}(?:नहीं|मत करो|వద్దు|ಬೇಡ|வேண்டாம்|வேண்டா){_INDIC_R})",
    re.I,
)
_CLEAR_PAUSE_RE = re.compile(
    rf"(?:\b(?:pause|hold on|hang on|ruko|thairo|aagandi|nillisi|niruthunga|niruthu)\b|{_INDIC_L}(?:रुको|ఆగు|ನಿಲ್ಲಿಸಿ|நிறுத்து){_INDIC_R})",
    re.I,
)
_CLEAR_RESUME_RE = re.compile(
    r"(?:\b(?:resume|continue|chalu karo|shuru karo|konasaginchu|munde hogona|thodarungal)\b)",
    re.I,
)

# Diverse daily/waiting micro-activities indexed cleanly to avoid repetition.
_ACTIVITY_CATALOG: tuple[dict[str, object], ...] = (
    {
        "id": "breath_446",
        "tags": {"anxiety_worry", "overwhelm", "hospital_waiting"},
        "text": {
            "en": "Try two rounds of 4-4-6 breathing: inhale 4s, hold 4s, exhale slowly for 6s.",
            "hi": "दो बार शांत 4-4-6 सांस लें: 4 सेकंड अंदर, 4 सेकंड रोकें, 6 सेकंड धीरे छोड़ें।",
            "kn": "ಎರಡು ಬಾರಿ 4-4-6 ಉಸಿರಾಟ ಮಾಡಿ: 4 ಸೆಕೆಂಡ್ ಒಳಗೆ, 4 ಹಿಡಿದಿಡಿ, 6 ನಿಧಾನವಾಗಿ ಬಿಡಿ.",
            "te": "రెండు సార్లు 4-4-6 శ్వాస తీసుకోండి: 4 సెకన్లు లోపలికి, 4 ఆపండి, 6 నెమ్మదిగా వదలండి.",
            "ta": "இரண்டு முறை 4-4-6 மூச்சுப் பயிற்சி செய்யுங்கள்: 4 வினாடி உள்ளே, 4 நிறுத்தி, 6 மெதுவாக விடுங்கள்.",
        },
    },
    {
        "id": "grounding_54321",
        "tags": {"anxiety_worry", "overwhelm", "frustration"},
        "text": {
            "en": "Do a silent 30-second grounding check: notice 3 steady things you see and 2 things your hands feel.",
            "hi": "30 सेकंड का शांत ग्राउंडिंग अभ्यास करें: आसपास 3 शांत चीज़ें देखें और 2 चीज़ें महसूस करें।",
            "kn": "30 ಸೆಕೆಂಡ್ ಗ್ರೌಂಡಿಂಗ್ ಮಾಡಿ: ಕಾಣುವ 3 ವಸ್ತುಗಳು ಮತ್ತು ಕೈಗೆ ತಾಗುವ 2 ಸ್ಪರ್ಶಗಳನ್ನು ಗಮನಿಸಿ.",
            "te": "30 సెకన్ల గ్రౌండింగ్ చేయండి: కనిపించే 3 వస్తువులు, తాకే 2 విషయాలను గమనించండి.",
            "ta": "30 வினாடி நிலையாக்கப் பயிற்சி செய்யுங்கள்: பார்க்கும் 3 பொருட்கள், தொடும் 2 உணர்வுகளைக் கவனியுங்கள்.",
        },
    },
    {
        "id": "sleep_warm_unwind",
        "tags": {"sleep_distress", "sleep_schedule", "exhaustion_fatigue"},
        "text": {
            "en": "Dim harsh screen glare, sip a few sips of water, and park tomorrow's top task in one short note.",
            "hi": "स्क्रीन की चमक कम करें, थोड़ा पानी पिएं, और कल का बस एक मुख्य काम नोट में लिखकर आराम करें।",
            "kn": "ಪರದೆಯ ಬೆಳಕು ಕಡಿಮೆ ಮಾಡಿ, ಸ್ವಲ್ಪ ನೀರು ಕುಡಿದು, ನಾಳೆಯ ಒಂದೇ ಮುಖ್ಯ ಕೆಲಸವನ್ನು ಬರೆದಿಡಿ.",
            "te": "స్క్రీన్ వెలుతురు తగ్గించి, కొంచెం నీరు తాగి, రేపటి ఒక్క ముఖ్యమైన పనిని రాసి విశ్రాంతి తీసుకోండి.",
            "ta": "திரை ஒளியைக் குறைத்து, சிறிது தண்ணீர் குடித்து, நாளைய ஒரு முக்கிய வேலையை மட்டும் குறித்து வைத்து ஓய்வெடுங்கள்.",
        },
    },
    {
        "id": "academic_single_chunk",
        "tags": {"academic_exams", "overwhelm", "digital_clutter"},
        "text": {
            "en": "Pick just one small 15-minute study piece instead of the whole syllabus right now.",
            "hi": "पूरे सिलेबस की चिंता छोड़कर अभी सिर्फ एक छोटा 15-मिनट का हिस्सा चुनें।",
            "kn": "ಪೂರ್ತಿ ಪಠ್ಯದ ಬದಲು ಈಗ ಕೇವಲ ಒಂದು ಸಣ್ಣ 15-ನಿಮಿಷದ ಭಾಗವನ್ನು ಮಾತ್ರ ಆಯ್ಕೆ ಮಾಡಿ.",
            "te": "మొత్తం సిలబస్ కాకుండా ఇప్పుడు కేవలం ఒక చిన్న 15 నిమిషాల భాగాన్ని మాత్రమే ఎంచుకోండి.",
            "ta": "முழு பாடத்திட்டத்தையும் நினைக்காமல் இப்போது ஒரு சிறிய 15 நிமிடப் பகுதியை மட்டும் எடுங்கள்.",
        },
    },
    {
        "id": "shoulder_eye_reset",
        "tags": {"exhaustion_fatigue", "hospital_waiting", "academic_exams"},
        "text": {
            "en": "Drop your shoulders away from your ears, soften your jaw, and look 20 feet away for 20 seconds.",
            "hi": "कंधों को ढीला छोड़ें, जबड़े को शांत करें, और 20 सेकंड के लिए दूर किसी बिंदु को देखें।",
            "kn": "ಭುಜಗಳನ್ನು ಸಡಿಲಬಿಡಿ ಮತ್ತು 20 ಸೆಕೆಂಡ್ ದೂರದ ದಿಕ್ಕನ್ನು ಶಾಂತವಾಗಿ ನೋಡಿ.",
            "te": "భుజాలను వదులుగా ఉంచి, 20 సెకన్లు దూరంగా ప్రశాంతంగా చూడండి.",
            "ta": "தோள்களைத் தளர்த்தி, 20 வினாடிகள் தூரத்தை அமைதியாகப் பாருங்கள்.",
        },
    },
    {
        "id": "doctor_one_question",
        "tags": {"hospital_waiting", "financial_strain", "low_mood_sadness"},
        "text": {
            "en": "Jot one honest sentence you want your counselor or clinician to hear so you don't have to remember everything.",
            "hi": "बस एक सरल वाक्य तय कर लें जो आप डॉक्टर या काउंसलर से कहना चाहते हैं।",
            "kn": "ವೈದ್ಯರು ಅಥವಾ ಕೌನ್ಸಿಲರ್‌ಗೆ ಹೇಳಬೇಕಾದ ಒಂದು ಸರಳ ವಾಕ್ಯವನ್ನು ಮನಸ್ಸಿನಲ್ಲಿ ಸಿದ್ಧಪಡಿಸಿ.",
            "te": "డాక్టర్ లేదా కౌన్సిలర్‌తో చెప్పాలనుకున్న ఒక్క చిన్న వాక్యాన్ని సిద్ధం చేసుకోండి.",
            "ta": "மருத்துவர் அல்லது ஆலோசகரிடம் சொல்ல விரும்பும் ஒரு எளிய வாக்கியத்தை மட்டும் மனதில் தயாரியுங்கள்.",
        },
    },
)

LOCALIZED_MESSAGES: dict[str, dict[LanguageCode, str]] = {
    "empathy_default": {
        "en": "I'm here with you. Let's take one calm, manageable step at a time.",
        "hi": "मैं आपके साथ हूँ। हम एक समय में एक शांत, आसान कदम उठाएंगे।",
        "kn": "ನಾನು ನಿಮ್ಮೊಂದಿಗೆ ಇದ್ದೇನೆ. ನಾವು ಒಂದೊಂದೇ ಶಾಂತ, ಸುಲಭ ಹೆಜ್ಜೆಯನ್ನು ತೆಗೆದುಕೊಳ್ಳೋಣ.",
        "te": "నేను మీతో ఉన్నాను. మనం ఒక్కో ప్రశాంతమైన, చిన్న అడుగు వేద్దాం.",
        "ta": "நான் உங்களுடன் இருக்கிறேன். நாம் ஒரு நேரத்தில் ஒரு அமைதியான சிறிய அடியாக எடுத்து வைப்போம்.",
    },
    "stress_guidance": {
        "en": "I hear how stressful that feels right now. Try a slow 4-4-6 breath, and we can tackle just one 15-minute piece.",
        "hi": "मैं समझ सकता हूँ कि अभी कितना तनाव लग रहा है। धीमी 4-4-6 सांस लें, फिर हम बस एक छोटा 15-मिनट का कदम उठाएंगे।",
        "kn": "ಈಗ ಎಷ್ಟು ಒತ್ತಡವಿದೆ ಎಂದು ನನಗೆ ಅರ್ಥವಾಗುತ್ತಿದೆ. ನಿಧಾನವಾಗಿ 4-4-6 ಉಸಿರು ತೆಗೆದುಕೊಳ್ಳಿ, ನಂತರ 15 ನಿಮಿಷದ ಸಣ್ಣ ಹೆಜ್ಜೆ ನೋಡೋಣ.",
        "te": "ఇప్పుడు ఎంత ఒత్తిడిగా ఉందో నాకు అర్థమవుతోంది. నెమ్మదిగా 4-4-6 శ్వాస తీసుకోండి, ఆ తర్వాత 15 నిమిషాల చిన్న అడుగు వేద్దాం.",
        "ta": "இப்போது எவ்வளவு அழுத்தமாக இருக்கிறது என்பது புரிகிறது. மெதுவாக 4-4-6 மூச்சு விடுங்கள், பின்னர் ஒரு 15 நிமிடப் பகுதியை மட்டும் பார்க்கலாம்.",
    },
    "sleep_guidance": {
        "en": "For calmer rest tonight, dim bright screens 30 minutes before bed and jot tomorrow's top thought down.",
        "hi": "आज रात शांत नींद के लिए सोने से 30 मिनट पहले स्क्रीन की रोशनी कम करें और कल की बस एक बात लिखकर मन को आराम दें।",
        "kn": "ಇಂದು ರಾತ್ರಿ ಶಾಂತ ನಿದ್ರೆಗಾಗಿ ಮಲಗುವ 30 ನಿಮಿಷ ಮೊದಲು ಪರದೆಯ ಬೆಳಕು ಕಡಿಮೆ ಮಾಡಿ ಮನಸ್ಸಿಗೆ ವಿಶ್ರಾಂತಿ ನೀಡಿ.",
        "te": "ఈ రాత్రి ప్రశాంతమైన నిద్ర కోసం పడుకోవడానికి 30 నిమిషాల ముందు స్క్రీన్ వెలుతురు తగ్గించి విశ్రాంతి తీసుకోండి.",
        "ta": "இன்று இரவு அமைதியான தூக்கத்திற்கு தூங்குவதற்கு 30 நிமிடங்களுக்கு முன் திரை ஒளியைக் குறைத்து ஓய்வெடுங்கள்.",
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


def detect_language(
    user_text: str,
    explicit_language: str | None = None,
    prior_language: LanguageCode = "en",
) -> LanguageCode:
    """Detect English, Kannada, Telugu, Hindi, or Tamil including mixed/corrected speech."""
    if explicit_language:
        norm = explicit_language.strip().lower()[:2]
        if norm in ("en", "kn", "te", "hi", "ta"):
            return norm  # type: ignore[return-value]

    lowered = user_text.lower()

    # Check explicit language preference / correction ("no, speak telugu not hindi", "hindi mein", "telugu lo")
    lang_positions: list[tuple[int, LanguageCode]] = []
    for name, code in _LANG_REQUEST_MAP.items():
        for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", lowered):
            prefix = lowered[max(0, m.start() - 18) : m.start()]
            suffix = lowered[m.end() : min(len(lowered), m.end() + 14)]
            # Skip negated mentions like "not hindi"
            if re.search(r"\bnot\s+$", prefix):
                continue
            if re.search(
                r"\b(?:in|speak|reply|talk|switch to|use|to|prefer)\s+$", prefix
            ) or re.match(r"\s+(?:mein|me|lo|dalli|nalli|la|please)\b", suffix):
                lang_positions.append((m.start(), code))
    if lang_positions:
        # Take the last affirmatively requested language in the sentence.
        lang_positions.sort(key=lambda item: item[0])
        return lang_positions[-1][1]

    if _KANNADA_RE.search(user_text):
        return "kn"
    if _TELUGU_RE.search(user_text):
        return "te"
    if _TAMIL_RE.search(user_text):
        return "ta"
    if _DEVANAGARI_RE.search(user_text):
        return "hi"

    # Mixed/transliterated speech detection (requires >= 2 matching language tokens).
    best_code: LanguageCode | None = None
    best_hits = 0
    for code, pat in _TRANSLITERATED_LANG_CUES.items():
        hits = len(pat.findall(lowered))
        if hits >= 2 and hits > best_hits:
            best_hits = hits
            best_code = code
    if best_code is not None:
        return best_code

    # Preserve session language on very short follow-ups ("yes", "okay", "2") when no English cue forces switch.
    words = re.findall(r"[a-zA-Z]+", user_text)
    if len(words) <= 2 and prior_language in ("kn", "te", "hi", "ta") and not _TRANSLITERATED_LANG_CUES["hi"].search(lowered):
        return prior_language

    return "en"


def adapt_communication_style(
    user_text: str,
    prior_style: DiscStyle = "S",
    prior_verbosity: VerbosityLevel = "concise",
) -> tuple[DiscStyle, VerbosityLevel, str | None]:
    """Dynamically adapt DiSC tone and verbosity based on direct patient feedback & cues."""
    text = user_text.lower()
    fewer_q = any(w in text for w in ("stop asking", "no more questions", "don't ask", "too many questions"))

    # Explicit feedback overrides take immediate priority over static cues.
    if any(
        w in text
        for w in (
            "too long",
            "shorter",
            "keep it short",
            "be brief",
            "short answer",
            "just tell me",
            "quick",
            "brief",
            "bullet",
            "bottom line",
            "directly",
            "action now",
        )
    ):
        note = (
            "Adapted to concise responses with fewer follow-up prompts."
            if fewer_q
            else "Adapted to concise, direct responses per user preference."
        )
        return "D", "concise", note

    if any(
        w in text
        for w in (
            "more detail",
            "more details",
            "explain why",
            "how does",
            "step by step",
            "steps",
            "exact",
            "score",
            "privacy",
        )
    ):
        note = (
            "Adapted to structured explanation with fewer follow-up prompts."
            if fewer_q
            else "Adapted to structured, transparent explanation."
        )
        return "C", "detailed", note

    if fewer_q or any(w in text for w in ("slow down", "gentler", "go gently", "don't rush", "too fast")):
        return "S", "concise", "Slowed pace cleanly with fewer follow-up prompts."

    if any(w in text for w in ("like a friend", "encouraging", "excited", "talk with me", "share", "story", "feel better")):
        return "I", "balanced", "Adapted to warm, conversational encouragement."

    if any(w in text for w in ("calm", "gentle", "overwhelmed", "anxious", "slow", "scared", "tired", "nervous")):
        return "S", prior_verbosity, None

    return prior_style, prior_verbosity, None


def infer_disc_communication_style(user_text: str, prior_style: DiscStyle = "S") -> DiscStyle:
    """Backward-compatible wrapper returning updated DiSC preference."""
    style, _, _ = adapt_communication_style(user_text, prior_style)
    return style


def style_guidance_for_prompt(style: DiscStyle, verbosity: VerbosityLevel = "concise") -> str:
    """Return non-diagnostic tone & voice-length instruction for Gemini or local synthesis."""
    base = {
        "D": "Be crisp, respectful, and action-focused in 1-2 short sentences.",
        "I": "Be warm, encouraging, natural, and conversational in 2 short sentences.",
        "S": "Be gentle, calm, reassuring, and unhurried in 1-2 short sentences.",
        "C": "Be structured, transparent about safety/privacy, and clear.",
    }[style]
    length_hint = (
        "Optimize for natural voice playback (under 40 words when possible)."
        if verbosity == "concise"
        else "Keep explanation clear and soothing without robotic filler."
    )
    return f"{base} {length_hint}"


def extract_emotional_and_stressor_signals(
    user_text: str,
    existing_emotions: list[str] | None = None,
    existing_stressors: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Dynamically identify emotional concerns and practical stressors without diagnosing."""
    emotions = list(existing_emotions or [])
    stressors = list(existing_stressors or [])

    for key, pat in _EMOTION_PATTERNS.items():
        if pat.search(user_text) and key not in emotions:
            emotions.append(key)

    for key, pat in _STRESSOR_PATTERNS.items():
        if pat.search(user_text) and key not in stressors:
            stressors.append(key)

    return emotions, stressors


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


def classify_permission_utterance(user_text: str) -> PermissionDecision:
    """Strictly classify spoken/typed consent without ever treating ambiguous speech as approval."""
    text = user_text.strip()
    if not text:
        return "unrelated"

    has_uncertainty = bool(_UNCERTAIN_OR_AMBIGUOUS_RE.search(text))
    has_approve = bool(_CLEAR_APPROVE_RE.search(text))
    has_reject = bool(_CLEAR_REJECT_RE.search(text))
    has_pause = bool(_CLEAR_PAUSE_RE.search(text))
    has_resume = bool(_CLEAR_RESUME_RE.search(text))

    signal_count = sum(bool(flag) for flag in (has_approve, has_reject, has_pause, has_resume))

    # Ambiguity, questions, hedging, or mixed yes/no signals MUST NEVER execute protected actions.
    if has_uncertainty and (has_approve or signal_count >= 1):
        return "ambiguous"
    if signal_count > 1:
        # "yes wait no" or "approve or cancel" -> ambiguous unless explicit negation ("sorry no, cancel")
        if has_reject and not has_approve and not has_resume:
            return "reject"
        return "ambiguous"

    if has_reject:
        if (
            len(text.split()) > 6
            and not re.search(r"(?:\b(?:cancel|decline|reject|stop|never mind|skip|mat karo|band karo)\b|मत करो|बंद करो)", text, re.I)
            and re.search(r"(?:नहीं\s+(?:आ|लग|हो|रहा|रही|पा)|don't\s+(?:understand|sleep|feel|know)|do not\s+(?:understand|feel|know))", text, re.I)
        ):
            return "unrelated"
        return "reject"
    if has_pause:
        return "pause"
    if has_resume:
        return "resume"
    if has_approve:
        # Guard long rambling paragraphs containing incidental "ok"/"yes" among unrelated words:
        if len(text.split()) > 10 and not re.search(r"\b(?:go ahead|approve|confirm|please do)\b", text, re.I):
            return "ambiguous"
        return "approve"
    if has_uncertainty:
        return "ambiguous"
    return "unrelated"


def select_personalized_activity(
    *,
    concerns: list[str],
    stressors: list[str],
    barriers: list[str],
    mood_score: int | None = None,
    sleep_hours: float | None = None,
    waiting_days: int | None = None,
    already_recommended: list[str] | None = None,
    language: LanguageCode = "en",
) -> tuple[str, str]:
    """Choose a fresh, non-repetitive context-aware micro-activity."""
    seen = set(already_recommended or [])
    context_tags = set(concerns) | set(stressors) | set(barriers)
    if sleep_hours is not None and sleep_hours <= 5.5:
        context_tags.add("sleep_distress")
        context_tags.add("exhaustion_fatigue")
    if mood_score is not None and mood_score <= 4:
        context_tags.add("low_mood_sadness")
        context_tags.add("anxiety_worry")
    if waiting_days is not None and waiting_days >= 1:
        context_tags.add("hospital_waiting")

    ranked: list[tuple[int, dict[str, object]]] = []
    for item in _ACTIVITY_CATALOG:
        item_tags = item["tags"]
        assert isinstance(item_tags, set)
        overlap = len(item_tags & context_tags)
        ranked.append((overlap, item))

    ranked.sort(key=lambda pair: pair[0], reverse=True)

    # Pick highest-relevance unseen activity first; cycle only after exhausting fresh options.
    chosen = None
    for _, item in ranked:
        if str(item["id"]) not in seen:
            chosen = item
            break
    if chosen is None:
        chosen = ranked[0][1]

    act_id = str(chosen["id"])
    text_map = chosen["text"]
    assert isinstance(text_map, dict)
    return act_id, str(text_map.get(language, text_map["en"]))
