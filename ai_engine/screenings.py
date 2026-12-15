"""Validated PHQ-9 and GAD-7 conversational screenings and one-question-at-a-time intake."""

from __future__ import annotations

import re
from typing import Literal

from ai_engine.schemas import LanguageCode, ScreeningProgress

PHQ9_QUESTIONS_EN: tuple[str, ...] = (
    "Over the last 2 weeks, how often have you had little interest or pleasure in doing things?",
    "Over the last 2 weeks, how often have you been feeling down, depressed, or hopeless?",
    "Over the last 2 weeks, how often have you had trouble falling or staying asleep, or sleeping too much?",
    "Over the last 2 weeks, how often have you been feeling tired or having little energy?",
    "Over the last 2 weeks, how often have you had a poor appetite or been overeating?",
    "Over the last 2 weeks, how often have you felt bad about yourself — or that you are a failure or have let yourself or your family down?",
    "Over the last 2 weeks, how often have you had trouble concentrating on things, such as reading or watching TV?",
    "Over the last 2 weeks, how often have you been moving or speaking so slowly that others noticed, or being so fidgety or restless that you moved around a lot more than usual?",
    "Over the last 2 weeks, how often have you had thoughts that you would be better off dead, or thoughts of hurting yourself in some way?",
)

GAD7_QUESTIONS_EN: tuple[str, ...] = (
    "Over the last 2 weeks, how often have you been feeling nervous, anxious, or on edge?",
    "Over the last 2 weeks, how often have you not been able to stop or control worrying?",
    "Over the last 2 weeks, how often have you been worrying too much about different things?",
    "Over the last 2 weeks, how often have you had trouble relaxing?",
    "Over the last 2 weeks, how often have you been so restless that it is hard to sit still?",
    "Over the last 2 weeks, how often have you become easily annoyed or irritable?",
    "Over the last 2 weeks, how often have you felt afraid, as if something awful might happen?",
)

SCALE_PROMPT_BY_LANG: dict[LanguageCode, str] = {
    "en": "You can reply naturally: Not at all (0), Several days (1), More than half the days (2), or Nearly every day (3).",
    "hi": "आप स्वाभाविक रूप से जवाब दे सकते हैं: बिल्कुल नहीं (0), कई दिन (1), आधे से अधिक दिन (2), या लगभग हर दिन (3)।",
    "kn": "ನೀವು ಸಹಜವಾಗಿ ಉತ್ತರಿಸಬಹುದು: ಇಲ್ಲವೇ ಇಲ್ಲ (0), ಕೆಲವು ದಿನಗಳು (1), ಅರ್ಧಕ್ಕಿಂತ ಹೆಚ್ಚು ದಿನಗಳು (2), ಅಥವಾ ಬಹುತೇಕ ಪ್ರತಿದಿನ (3).",
    "te": "మీరు సహజంగా చెప్పవచ్చు: అస్సలు లేదు (0), కొన్ని రోజులు (1), సగానికి పైగా రోజులు (2), లేదా దాదాపు ప్రతి రోజు (3).",
    "ta": "நீங்கள் இயல்பாக பதில் அளிக்கலாம்: இல்லவே இல்லை (0), சில நாட்கள் (1), பாதிக்கும் மேற்பட்ட நாட்கள் (2), அல்லது கிட்டத்தட்ட தினமும் (3).",
}

# One-question-at-a-time supportive intake prompts.
INTAKE_STEPS: tuple[tuple[str, dict[LanguageCode, str]], ...] = (
    (
        "primary_concern",
        {
            "en": "What feels heaviest on your mind right now?",
            "hi": "अभी आपके मन पर सबसे भारी क्या लग रहा है?",
            "kn": "ಈಗ ನಿಮ್ಮ ಮನಸ್ಸಿಗೆ ಹೆಚ್ಚು ಭಾರವಾಗಿರುವುದು ಏನು?",
            "te": "ప్రస్తుతం మీ మనసుకు అత్యంత భారంగా అనిపిస్తున్న విషయం ఏమిటి?",
            "ta": "இப்போது உங்கள் மனதுக்கு மிகவும் சுமையாக இருப்பது எது?",
        },
    ),
    (
        "sleep_stress",
        {
            "en": "How have your sleep and energy felt over the past few days?",
            "hi": "पिछले कुछ दिनों में आपकी नींद और ऊर्जा कैसी रही है?",
            "kn": "ಕಳೆದ ಕೆಲವು ದಿನಗಳಲ್ಲಿ ನಿಮ್ಮ ನಿದ್ರೆ ಮತ್ತು ಶಕ್ತಿ ಹೇಗಿದೆ?",
            "te": "గత కొన్ని రోజులుగా మీ నిద్ర మరియు శక్తి ఎలా ఉన్నాయి?",
            "ta": "கடந்த சில நாட்களில் உங்கள் தூக்கம் மற்றும் சக்தி எப்படி இருந்தது?",
        },
    ),
    (
        "barriers",
        {
            "en": "If you ever thought about getting support, has anything made it hard—like cost, time, language, or privacy?",
            "hi": "यदि आप सहायता लेने के बारे में सोचते हैं, तो क्या किसी चीज़ ने इसे कठिन बनाया है—जैसे खर्च, समय, भाषा या गोपनीयता?",
            "kn": "ಸಹಾಯ ಪಡೆಯಲು ಯೋಚಿಸಿದಾಗ ವೆಚ್ಚ, ಸಮಯ, ಭಾಷೆ ಅಥವಾ ಗೌಪ್ಯತೆಯಂತಹ ಯಾವುದೇ ಅಡಚಣೆ ಇದೆಯೇ?",
            "te": "మీరు సహాయం తీసుకోవాలని భావించినప్పుడు ఖర్చు, సమయం, భాష లేదా గోప్యత వంటివి ఏమైనా అడ్డంకిగా అనిపించాయా?",
            "ta": "உதவி பெற நினைத்தபோது செலவு, நேரம், மொழி அல்லது தனியுரிமை போன்ற எதுவும் தடையாக இருந்ததா?",
        },
    ),
    (
        "optional_screening_offer",
        {
            "en": "Would you like to try a brief, optional wellness check-in (PHQ-9 or GAD-7), one gentle question at a time?",
            "hi": "क्या आप एक-एक आसान प्रश्न के साथ एक वैकल्पिक वेलनेस चेक-इन (PHQ-9 या GAD-7) करना चाहेंगे?",
            "kn": "ಒಂದೊಂದೇ ಪ್ರಶ್ನೆಯೊಂದಿಗೆ ಐಚ್ಛಿಕ ಕ್ಷೇಮ ಪರಿಶೀಲನೆ (PHQ-9 ಅಥವಾ GAD-7) ಮಾಡಲು ಬಯಸುವಿರಾ?",
            "te": "ఒక్కో ప్రశ్న చొప్పున ఐచ్ఛిక వెల్‌నెస్ చెక్-ఇన్ (PHQ-9 లేదా GAD-7) చేయాలనుకుంటున్నారా?",
            "ta": "ஒரு நேரத்தில் ஒரு கேள்வியாக விருப்பமான நலன் சரிபார்ப்பை (PHQ-9 அல்லது GAD-7) செய்ய விரும்புகிறீர்களா?",
        },
    ),
)

_ZERO_RE = re.compile(
    r"\b(?:0|zero|not at all|never|none|no days|bilkul nahi|nahi|illa|assalu ledu|illave illai)\b",
    re.IGNORECASE,
)
_ONE_RE = re.compile(
    r"\b(?:1|one|several days|sometimes|a few days|occasionally|kai din|kelavu dina|konni rojulu|sila naatkal)\b",
    re.IGNORECASE,
)
_TWO_RE = re.compile(
    r"\b(?:2|two|more than half|often|most days|frequent|aadhe se adhik|ardhakkinta hecchu|saganiki paiga|paathikkum merpatta)\b",
    re.IGNORECASE,
)
_THREE_RE = re.compile(
    r"\b(?:3|three|nearly every day|every day|everyday|always|all the time|daily|har din|pratidina|prati roju|dinamum)\b",
    re.IGNORECASE,
)


def parse_screening_answer(raw_text: str) -> int | None:
    """Parse conversational 0-3 screening answer without requiring checkboxes."""
    cleaned = raw_text.strip()
    if cleaned in ("0", "1", "2", "3"):
        return int(cleaned)
    if _THREE_RE.search(cleaned):
        return 3
    if _TWO_RE.search(cleaned):
        return 2
    if _ONE_RE.search(cleaned):
        return 1
    if _ZERO_RE.search(cleaned):
        return 0
    return None


def score_phq9(answers: list[int]) -> tuple[int, str, bool]:
    """Compute validated PHQ-9 total score (0-27), non-diagnostic band, and Item 9 endorsement flag."""
    total = sum(answers)
    if total <= 4:
        band = "minimal"
    elif total <= 9:
        band = "mild"
    elif total <= 14:
        band = "moderate"
    elif total <= 19:
        band = "moderately_severe"
    else:
        band = "severe"
    item9_endorsed = len(answers) >= 9 and answers[8] >= 1
    return total, band, item9_endorsed


def score_gad7(answers: list[int]) -> tuple[int, str]:
    """Compute validated GAD-7 total score (0-21) and non-diagnostic band."""
    total = sum(answers)
    if total <= 4:
        band = "minimal"
    elif total <= 9:
        band = "mild"
    elif total <= 14:
        band = "moderate"
    else:
        band = "severe"
    return total, band


def start_screening_state(instrument: Literal["phq9", "gad7"]) -> ScreeningProgress:
    """Initialize a fresh one-question-at-a-time screening session."""
    questions = PHQ9_QUESTIONS_EN if instrument == "phq9" else GAD7_QUESTIONS_EN
    max_score = 27 if instrument == "phq9" else 21
    return ScreeningProgress(
        instrument=instrument,
        active=True,
        completed=False,
        current_index=0,
        total_questions=len(questions),
        current_question=questions[0],
        answers=[],
        total_score=None,
        max_score=max_score,
        severity_band=None,
    )


def format_screening_prompt(state: ScreeningProgress, language: LanguageCode) -> str:
    """Format the current screening question plus gentle natural-reply scale hint."""
    q_num = state.current_index + 1
    scale_hint = SCALE_PROMPT_BY_LANG.get(language, SCALE_PROMPT_BY_LANG["en"])
    return f"Question {q_num} of {state.total_questions}: {state.current_question} {scale_hint}"


def advance_screening_state(state: ScreeningProgress, score: int) -> tuple[ScreeningProgress, bool]:
    """Record 0-3 score for current question and return (updated_state, item9_endorsed)."""
    questions = PHQ9_QUESTIONS_EN if state.instrument == "phq9" else GAD7_QUESTIONS_EN
    new_answers = [*state.answers, score]
    next_idx = state.current_index + 1
    item9_endorsed = state.instrument == "phq9" and len(new_answers) == 9 and score >= 1

    if next_idx >= len(questions):
        if state.instrument == "phq9":
            total, band, item9_flag = score_phq9(new_answers)
            item9_endorsed = item9_flag
        else:
            total, band = score_gad7(new_answers)
        updated = ScreeningProgress(
            instrument=state.instrument,
            active=False,
            completed=True,
            current_index=len(questions),
            total_questions=len(questions),
            current_question=None,
            answers=new_answers,
            total_score=total,
            max_score=state.max_score,
            severity_band=band,
        )
        return updated, item9_endorsed

    updated = ScreeningProgress(
        instrument=state.instrument,
        active=True,
        completed=False,
        current_index=next_idx,
        total_questions=len(questions),
        current_question=questions[next_idx],
        answers=new_answers,
        total_score=None,
        max_score=state.max_score,
        severity_band=None,
    )
    return updated, item9_endorsed
