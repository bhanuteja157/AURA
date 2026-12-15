"""SafeBridge clinical triage, adaptive waiting-period plans, and AI Engine context."""

from __future__ import annotations

from datetime import datetime, timezone
import re
import sqlite3
from typing import Any
from uuid import uuid4

from healthcare.config import TELE_MANAS_RESOURCES
from healthcare.models import (
    InternalActivityItem,
    SafeBridgeAssessResponse,
    SafeBridgePlanResponse,
)

CRITICAL_PATTERNS = (
    r"\bsuicid(e|al)\b",
    r"\bkill myself\b",
    r"\bend my life\b",
    r"\bwant to die\b",
    r"\bself[- ]?harm\b",
    r"\bhurt myself\b",
    r"\boverdose\b",
    r"\bno reason to live\b",
    r"\bcan'?t go on\b",
    r"\bimmediate danger\b",
    r"\bmarna chaht",
    r"\baatmahatya\b",
)

HIGH_DISTRESS_PATTERNS = (
    r"\bhopeless\b",
    r"\bpanic attack\b",
    r"\bunable to function\b",
    r"\bcan'?t get out of bed\b",
    r"\bworsening\b",
    r"\bnot slept (in|for) days\b",
    r"\bbreaking down\b",
    r"\bsevere anxiety\b",
)

MODERATE_DISTRESS_PATTERNS = (
    r"\boverwhelmed\b",
    r"\bexhausted\b",
    r"\binsomnia\b",
    r"\blonely\b",
    r"\bstressed\b",
    r"\bsad\b",
    r"\banxious\b",
)


def assess_urgency(
    *,
    text: str,
    risk_score: float,
    language: str,
    functional_difficulty: int | None = None,
    difficulty_trend: str | None = None,
) -> SafeBridgeAssessResponse:
    """Assess clinical urgency using multi-factor signals; never rely on AI risk_score alone."""
    lowered = text.lower()
    basis: list[str] = []

    critical_hits = [p for p in CRITICAL_PATTERNS if re.search(p, lowered)]
    high_hits = [p for p in HIGH_DISTRESS_PATTERNS if re.search(p, lowered)]
    moderate_hits = [p for p in MODERATE_DISTRESS_PATTERNS if re.search(p, lowered)]

    if critical_hits:
        basis.append("explicit_crisis_or_self_harm_language")
    if high_hits:
        basis.append("high_distress_symptom_indicators")
    if moderate_hits:
        basis.append("moderate_emotional_distress_cues")
    if functional_difficulty is not None and functional_difficulty >= 8:
        basis.append(f"high_functional_difficulty ({functional_difficulty}/10)")
    elif functional_difficulty is not None and functional_difficulty >= 5:
        basis.append(f"moderate_functional_difficulty ({functional_difficulty}/10)")
    if difficulty_trend == "worsening":
        basis.append("patient_reported_worsening_trend")
    if risk_score >= 0.7:
        basis.append(f"corroborating_ai_signal ({risk_score:.2f}, advisory_only)")
    elif risk_score >= 0.4:
        basis.append(f"moderate_ai_signal ({risk_score:.2f}, advisory_only)")

    # Multi-factor decision matrix: AI risk_score alone NEVER triggers emergency escalation
    # without corroborating clinical/behavioral/functional signals.
    if critical_hits:
        severity = "critical"
        escalate = True
        guidance = (
            "Immediate human crisis support is recommended. Please connect the user "
            "directly to Tele-MANAS (14416) or Emergency Services (112) right now, stay "
            "supportive, and do not leave them with unverified automated advice."
        )
    elif high_hits and (
        difficulty_trend == "worsening"
        or (functional_difficulty is not None and functional_difficulty >= 7)
        or risk_score >= 0.65
    ):
        severity = "high"
        escalate = True
        guidance = (
            "Elevated distress with functional impact or worsening trajectory detected. "
            "Offer immediate human support via Tele-MANAS (14416) and surface earlier "
            "affordable government/NGO care options."
        )
    elif difficulty_trend == "worsening" and (
        functional_difficulty is not None and functional_difficulty >= 8
    ):
        severity = "high"
        escalate = True
        guidance = (
            "Severe functional difficulty with worsening trend reported. Recommend prompt "
            "human clinician review, Tele-MANAS (14416), and earlier affordable care."
        )
    elif high_hits or moderate_hits or risk_score >= 0.45 or (
        functional_difficulty is not None and functional_difficulty >= 5
    ):
        severity = "moderate"
        escalate = False
        if risk_score >= 0.8 and not (critical_hits or high_hits or difficulty_trend == "worsening"):
            basis.append("ai_score_alone_insufficient_for_critical_escalation")
        guidance = (
            "Continue compassionate SafeBridge check-ins, monitor sleep and daily "
            "functioning, and gently offer human helpline options if symptoms worsen."
        )
    else:
        severity = "low"
        escalate = False
        guidance = "Continue supportive check-in and natural conversational pacing."

    helplines = TELE_MANAS_RESOURCES if (escalate or severity in ("high", "critical")) else [
        TELE_MANAS_RESOURCES[0]
    ]

    return SafeBridgeAssessResponse(
        escalate=escalate,
        severity=severity,
        guidance=guidance,
        helpline_resources=helplines,
        urgency_basis=basis or ["baseline_supportive_check"],
        clinical_safety_note=(
            f"Multi-factor assessment ({language}): AI risk_score is advisory only and is "
            "never used alone to determine clinical urgency."
        ),
    )


def _select_cadence_label(waiting_days: int) -> str:
    if waiting_days <= 4:
        return "short_bridge_rapid_stabilization"
    if waiting_days <= 14:
        return "medium_bridge_structured_pacing"
    return "extended_bridge_resilience_checkpoints"


def _phase_for_day(day: int, total_days: int) -> tuple[str, str]:
    ratio = day / max(total_days, 1)
    if total_days <= 4:
        return ("immediate_stabilization", "Grounding, sleep protection, and pre-visit readiness")
    if ratio <= 0.30:
        return ("stabilization", "Safety grounding and nervous-system calming")
    if ratio <= 0.70:
        return ("rhythm_building", "Sleep consistency, gentle activity, and distress pacing")
    if ratio < 0.90:
        return ("mid_wait_review", "Reflective progress review and affordability/urgency check")
    return ("handoff_readiness", "Preparing clinical summary and questions for your clinician")


def _activity_spec_for_day(
    *,
    day: int,
    waiting_days: int,
    phase: str,
    concern_label: str,
    difficulty_trend: str,
) -> tuple[str, str, str, str, str, str]:
    """Return (activity_type, title, reminder_time, prompt, micro_routine, sleep_cue)."""
    if day == waiting_days or (waiting_days >= 3 and day == waiting_days - 1):
        activity_type = "appointment_reminder"
        title = "Appointment Readiness & Handoff Review"
        reminder_time = "08:30"
        prompt = (
            f"Day {day}/{waiting_days}: Your appointment is close; ask gently what the user "
            "most wants the clinician to know and offer to preview the 1-page handoff."
        )
        routine = "Gather top 2 symptom and sleep takeaways conversationally."
        cue = "Calm evening wind-down before your visit."
    elif day % 2 == 0:
        activity_type = "bedtime_routine"
        title = "Evening Sleep & Wind-Down Check"
        reminder_time = "21:30"
        prompt = (
            f"Day {day}/{waiting_days}: Check how sleep energy feels tonight around {concern_label} "
            "and offer a 2-minute slow-exhale wind-down without any pressure."
        )
        routine = "Dim screens 30 minutes before rest and sip warm water."
        cue = "Slow 4-6 breathing cadence before sleep."
    elif phase == "immediate_stabilization" or day == 1:
        activity_type = "daily_checkin"
        title = "Gentle Daily Wellbeing Check-In"
        reminder_time = "09:30"
        prompt = (
            f"Day {day}/{waiting_days}: Ask warmly how today started around {concern_label} "
            "and invite one calm 2-minute breathing pause together."
        )
        routine = "Hydration check + one small low-effort comfort step."
        cue = "Steady evening rest anchor at your usual bedtime."
    elif phase == "mid_wait_review":
        activity_type = "daily_checkin"
        title = "Mid-Wait Wellbeing & Care Review"
        reminder_time = "11:00"
        prompt = (
            f"Day {day}/{waiting_days}: Gently ask whether daily difficulties feel better, "
            "steady, or harder so earlier affordable care can be offered if needed."
        )
        routine = "Brief reflective summary captured conversationally for clinical handoff."
        cue = "Check nighttime restlessness and offer calming audio guidance."
    else:
        activity_type = "grounding_activity"
        title = "Adaptive Daytime Grounding Pause"
        reminder_time = "15:00"
        prompt = (
            f"Day {day}/{waiting_days}: Weave a brief check on what felt slightly easier or "
            "harder today, keeping pace gentle and optional."
        )
        routine = "5-minute sensory grounding (5 sights, 4 textures, 3 sounds) or short daylight stretch."
        cue = "Consistent wake time anchor to stabilize sleep trend."

    if difficulty_trend == "worsening" and day <= 3:
        prompt += " Gently note Tele-MANAS (14416) and faster low-cost care are available anytime."

    return activity_type, title, reminder_time, prompt, routine, cue


def generate_adaptive_plan(
    *,
    session_id: str,
    patient_id: str,
    waiting_days: int,
    difficulty_trend: str,
    primary_concerns: list[str],
    preferred_pace: str,
    affordable_alternatives: list[Any],
) -> SafeBridgePlanResponse:
    """Build an adaptive N-day SafeBridge schedule for natural AI voice/text delivery."""
    cadence = _select_cadence_label(waiting_days)
    concern_label = primary_concerns[0] if primary_concerns else "daily emotional load"

    if waiting_days <= 21:
        day_indices = list(range(1, waiting_days + 1))
    else:
        day_indices = sorted(
            set(list(range(1, 8)) + list(range(8, waiting_days, 2)) + [waiting_days])
        )

    schedule: list[InternalActivityItem] = []
    for day in day_indices:
        phase, theme = _phase_for_day(day, waiting_days)
        activity_type, title, reminder_time, prompt, routine, cue = _activity_spec_for_day(
            day=day,
            waiting_days=waiting_days,
            phase=phase,
            concern_label=concern_label,
            difficulty_trend=difficulty_trend,
        )

        schedule.append(
            InternalActivityItem(
                activity_id=f"act_{uuid4().hex[:10]}",
                day_index=day,
                phase=phase,
                activity_type=activity_type,
                title=title,
                focus_theme=f"{theme} ({preferred_pace} pace)",
                conversational_prompt=prompt,
                micro_routine_suggestion=routine,
                sleep_or_grounding_cue=cue,
                reminder_time=reminder_time,
                state="proposed",
            )
        )

    return SafeBridgePlanResponse(
        plan_id=f"sb_{uuid4().hex[:10]}",
        session_id=session_id,
        patient_id=patient_id,
        waiting_days=waiting_days,
        cadence_label=cadence,
        preferred_pace=preferred_pace,
        difficulty_trend=difficulty_trend,
        patient_facing_checkboxes=False,
        presentation_mode="conversational_weave",
        internal_ai_schedule=schedule,
        escalation_pathways=TELE_MANAS_RESOURCES,
        affordable_care_alternatives=affordable_alternatives if difficulty_trend == "worsening" else [],
        created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def row_to_activity(row: sqlite3.Row) -> InternalActivityItem:
    """Convert a SQLite safebridge_activities row into an InternalActivityItem."""
    return InternalActivityItem(
        activity_id=row["activity_id"],
        day_index=int(row["day_index"]),
        phase=row["phase"],
        activity_type=row["activity_type"],
        title=row["title"],
        focus_theme=row["focus_theme"],
        conversational_prompt=row["conversational_prompt"],
        micro_routine_suggestion=row["micro_routine_suggestion"],
        sleep_or_grounding_cue=row["sleep_or_grounding_cue"],
        reminder_time=row["reminder_time"],
        state=row["state"],
        rescheduled_to=row["rescheduled_to"],
    )


def adapt_plan_activities_for_wellbeing(
    conn: sqlite3.Connection,
    *,
    plan_id: str,
    mood_score: int | None = None,
    sleep_hours: float | None = None,
    functional_difficulty: int | None = None,
    difficulty_trend: str = "stable",
    waiting_days: int | None = None,
    primary_concerns: list[str] | None = None,
) -> tuple[SafeBridgePlanResponse | None, bool]:
    """Adapt upcoming non-completed activities in an existing SafeBridge plan to current wellbeing."""
    row = conn.execute(
        "SELECT * FROM safebridge_plans WHERE plan_id = ?", (plan_id,)
    ).fetchone()
    if not row:
        return None, False

    plan = SafeBridgePlanResponse.model_validate_json(row["plan_json"])
    needs_gentle = (
        difficulty_trend == "worsening"
        or (mood_score is not None and mood_score <= 4)
        or (sleep_hours is not None and sleep_hours < 5.0)
        or (functional_difficulty is not None and functional_difficulty >= 7)
    )
    new_pace = "gentle" if needs_gentle else ("structured" if difficulty_trend == "improving" else "balanced")
    new_wait = waiting_days or int(row["waiting_days"])
    new_cadence = _select_cadence_label(new_wait)
    concern = (primary_concerns[0] if primary_concerns else "recent wellbeing shifts")

    activity_rows = conn.execute(
        "SELECT * FROM safebridge_activities WHERE plan_id = ? ORDER BY day_index ASC",
        (plan_id,),
    ).fetchall()

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated_items: list[InternalActivityItem] = []
    for arow in activity_rows:
        item = row_to_activity(arow)
        if item.state in ("proposed", "rescheduled"):
            if needs_gentle:
                item.focus_theme = f"Gentle stabilization around {concern} ({new_pace} pace)"
                if item.activity_type == "grounding_activity":
                    item.micro_routine_suggestion = "Optional 90-second slow exhale; skip effortlessly if tired."
                if difficulty_trend == "worsening" and "14416" not in item.conversational_prompt:
                    item.conversational_prompt += " Remind gently that Tele-MANAS (14416) and earlier care are open."
            conn.execute(
                """
                UPDATE safebridge_activities
                SET focus_theme = ?, conversational_prompt = ?, micro_routine_suggestion = ?, updated_at = ?
                WHERE activity_id = ?
                """,
                (
                    item.focus_theme,
                    item.conversational_prompt,
                    item.micro_routine_suggestion,
                    now,
                    item.activity_id,
                ),
            )
        updated_items.append(item)

    plan.waiting_days = new_wait
    plan.cadence_label = new_cadence
    plan.preferred_pace = new_pace
    plan.difficulty_trend = difficulty_trend
    plan.internal_ai_schedule = updated_items

    conn.execute(
        """
        UPDATE safebridge_plans
        SET waiting_days = ?, cadence_label = ?, difficulty_trend = ?, plan_json = ?
        WHERE plan_id = ?
        """,
        (new_wait, new_cadence, difficulty_trend, plan.model_dump_json(), plan_id),
    )
    return plan, True
