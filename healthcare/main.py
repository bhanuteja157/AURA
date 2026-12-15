"""AURA Healthcare Backend, Hospital Booking, SafeBridge, and Clinical Handoff FastAPI app."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

import uvicorn
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from healthcare.config import (
    HANDOFF_DIR,
    SERVICE_NAME,
    SERVICE_VERSION,
    SIMULATED_DATA_DISCLAIMER,
    TELE_MANAS_RESOURCES,
    get_allowed_origins,
    get_host,
    get_port,
)
from healthcare.db import check_db_health, get_connection, init_db
from healthcare.models import (
    ActivityStateResponse,
    ActivityStateUpdateRequest,
    AppointmentCancelRequest,
    AppointmentCreateRequest,
    AppointmentRescheduleRequest,
    AppointmentResponse,
    AppointmentUpdateRequest,
    CheckinRequest,
    CheckinResponse,
    ErrorDetail,
    ErrorEnvelope,
    HandoffDraftResponse,
    HandoffDraftUpdateRequest,
    HandoffPreviewRequest,
    HandoffRequest,
    HandoffResponse,
    HealthResponse,
    NextActivityResponse,
    ProvidersResponse,
    SafeBridgeAdaptRequest,
    SafeBridgeAssessRequest,
    SafeBridgeAssessResponse,
    SafeBridgePlanRequest,
    SafeBridgePlanResponse,
)
from healthcare.services.handoff_pdf import generate_one_page_handoff_pdf
from healthcare.services.providers import (
    get_provider,
    query_providers,
    recommend_affordable_alternatives,
)
from healthcare.services.safebridge import (
    adapt_plan_activities_for_wellbeing,
    assess_urgency,
    generate_adaptive_plan,
    row_to_activity,
)

HOST = get_host()
PORT = get_port()
ALLOWED_ORIGINS = get_allowed_origins()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _request_id(request: Request) -> str:
    return request.headers.get("X-Request-ID") or f"req_{uuid4().hex[:12]}"


def _error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request: Request,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    payload = ErrorEnvelope(
        error=ErrorDetail(code=code, message=message, details=details or {}),
        request_id=_request_id(request),
        timestamp=_utc_now(),
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump())


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite schema and simulated provider seed data on startup."""
    init_db()
    yield


app = FastAPI(
    title="AURA Healthcare Backend & SafeBridge",
    description=(
        "Healthcare provider discovery, simulated appointment booking, SafeBridge adaptive "
        "waiting-period support, conversational AI activity scheduling, wellbeing check-ins, "
        "and patient-approved clinical handoff."
    ),
    version=SERVICE_VERSION,
    lifespan=lifespan,
)

router = APIRouter()

_desktop_engine: Any = None


def bind_desktop_engine(engine: Any, _task_manager: Any = None) -> None:
    """Attach in-process DesktopAutomationEngine for urgent SafeBridge interruptions."""
    global _desktop_engine
    _desktop_engine = engine


def _notify_desktop_escalation(
    session_id: str,
    reason: str,
    *,
    severity: str = "urgent",
) -> bool:
    """Interrupt nonessential desktop tasks and pause timers on healthcare escalation."""
    if _desktop_engine is None:
        return False
    try:
        from desktop_agent.schemas import SafeBridgeEscalationRequest

        res = _desktop_engine.trigger_urgent_escalation(
            SafeBridgeEscalationRequest(
                session_id=session_id,
                source="healthcare",
                severity="crisis" if severity == "crisis" else "urgent",
                reason=reason[:380],
                pause_timers=True,
            )
        )
        return bool(res.escalation_active)
    except Exception:
        return False


def handle_desktop_activity(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Receive sanitized PHI-free desktop activity inside unified server."""
    return {
        "received": True,
        "mode": "internal_python",
        "escalation_active": bool(snapshot.get("escalation_active")),
    }


def handle_referral(payload: dict[str, Any]) -> dict[str, Any]:
    """Process an AI Engine referral or distress handoff directly in Python."""
    session_id = str(payload.get("session_id") or "anon_referral")
    reason = str(payload.get("reason") or "AI referral request")
    severity_in = str(payload.get("severity") or "")
    text_summary = reason
    if payload.get("screening_summary"):
        text_summary = f"{reason} (non-diagnostic summary shared with patient consent)"

    triage = assess_urgency(
        text=text_summary,
        risk_score=0.8 if severity_in in ("crisis", "urgent") else 0.3,
        language=str(payload.get("language") or "en"),
        difficulty_trend="worsening" if severity_in in ("crisis", "urgent") else "stable",
    )
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO safebridge_assessments (
                assessment_id, session_id, text_summary, risk_score, language,
                severity, escalate, urgency_basis_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"sba_{uuid4().hex[:10]}",
                session_id,
                text_summary[:500],
                0.8 if severity_in in ("crisis", "urgent") else 0.3,
                str(payload.get("language") or "en"),
                triage.severity,
                1 if triage.escalate else 0,
                json.dumps(triage.urgency_basis),
                _utc_now(),
            ),
        )
        alternatives = recommend_affordable_alternatives(conn)
        conn.commit()

    if triage.escalate or severity_in in ("crisis", "urgent"):
        _notify_desktop_escalation(
            session_id,
            f"Healthcare referral escalation: {reason}",
            severity="crisis" if severity_in == "crisis" else "urgent",
        )

    return {
        "referral_recorded": True,
        "severity": triage.severity,
        "escalate": triage.escalate,
        "affordable_alternatives": [alt.model_dump() for alt in alternatives],
        "helpline_resources": TELE_MANAS_RESOURCES,
    }


def get_ai_healthcare_bridge() -> dict[str, Any]:
    """Expose in-process Python callables for AI Engine orchestration."""

    def discover_providers(**filters: Any) -> dict[str, Any]:
        resp = list_providers(
            category=filters.get("category"),
            max_fee=filters.get("max_fee"),
            max_wait_days=filters.get("max_wait_days"),
            city=filters.get("city"),
            language=filters.get("language"),
            mode=filters.get("mode"),
            q=filters.get("q"),
            accepting_only=bool(filters.get("accepting_only", True)),
        )
        return resp.model_dump()

    def book_appointment(payload_dict: dict[str, Any]) -> dict[str, Any]:
        req = AppointmentCreateRequest(**payload_dict)
        return create_appointment(req).model_dump()

    def list_session_appointments(
        session_id: str,
        *,
        include_cancelled: bool = True,
    ) -> dict[str, Any]:
        return list_appointments(
            session_id=session_id,
            patient_id=None,
            include_cancelled=include_cancelled,
        )

    def get_single_appointment(
        appointment_id: str,
        *,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        return get_appointment_detail(appointment_id=appointment_id, session_id=session_id).model_dump()

    def cancel_session_appointment(
        appointment_id: str,
        *,
        session_id: str | None = None,
        confirmed: bool = True,
        reason: str = "",
    ) -> dict[str, Any]:
        req = AppointmentCancelRequest(session_id=session_id, confirmed=confirmed, reason=reason)
        return cancel_appointment(appointment_id=appointment_id, payload=req).model_dump()

    def reschedule_session_appointment(
        appointment_id: str,
        *,
        session_id: str | None = None,
        scheduled_date: str | None = None,
        consultation_mode: str | None = None,
        provider_id: str | None = None,
        confirmed: bool = True,
    ) -> dict[str, Any]:
        req = AppointmentRescheduleRequest(
            session_id=session_id,
            scheduled_date=scheduled_date,
            consultation_mode=consultation_mode,  # type: ignore[arg-type]
            provider_id=provider_id,
            confirmed=confirmed,
        )
        return reschedule_appointment(appointment_id=appointment_id, payload=req).model_dump()

    def find_earlier_appointments(
        appointment_id: str,
        *,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        return get_earlier_appointment_options(appointment_id=appointment_id, session_id=session_id)

    def get_session_safebridge(session_id: str) -> dict[str, Any]:
        return get_safebridge_by_session(session_id=session_id)

    def get_next_activity(
        session_id: str,
        *,
        current_day: int | None = None,
        local_time: str | None = None,
        is_session_resume: bool = False,
    ) -> dict[str, Any]:
        return get_next_safebridge_activity(
            session_id=session_id,
            current_day=current_day,
            local_time=local_time,
            is_session_resume=is_session_resume,
        ).model_dump()

    def update_activity(activity_id: str, state: str, **extra: Any) -> dict[str, Any]:
        req = ActivityStateUpdateRequest(state=state, **extra)
        return update_activity_state(activity_id, req).model_dump()

    def submit_checkin(payload_dict: dict[str, Any]) -> dict[str, Any]:
        req = CheckinRequest(**payload_dict)
        return record_checkin(req).model_dump()

    def create_preview(payload_dict: dict[str, Any]) -> dict[str, Any]:
        req = HandoffPreviewRequest(**payload_dict)
        return create_handoff_preview(req).model_dump()

    def generate_handoff(payload_dict: dict[str, Any]) -> dict[str, Any]:
        req = HandoffRequest(**payload_dict)
        res = create_clinical_handoff(req, format="json")
        return res.model_dump() if hasattr(res, "model_dump") else dict(res)

    return {
        "discover_providers": discover_providers,
        "book_appointment": book_appointment,
        "list_appointments": list_session_appointments,
        "get_appointment": get_single_appointment,
        "cancel_appointment": cancel_session_appointment,
        "reschedule_appointment": reschedule_session_appointment,
        "find_earlier_appointments": find_earlier_appointments,
        "get_session_safebridge": get_session_safebridge,
        "get_next_activity": get_next_activity,
        "update_activity_state": update_activity,
        "record_checkin": submit_checkin,
        "create_handoff_preview": create_preview,
        "create_clinical_handoff": generate_handoff,
    }

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


class ApiError(HTTPException):
    """Structured domain error mapped into contracts/api-contract.md error envelope."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=message)
        self.code = code
        self.message = message
        self.details = details or {}


def register_healthcare_exception_handlers(target_app: FastAPI) -> None:
    """Register healthcare ApiError handler onto standalone or unified FastAPI app."""

    @target_app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            request=request,
            details=exc.details,
        )


register_healthcare_exception_handlers(app)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return _error_response(
        status_code=exc.status_code,
        code=f"HTTP_{exc.status_code}",
        message=str(exc.detail),
        request=request,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return _error_response(
        status_code=422,
        code="VALIDATION_ERROR",
        message="Request validation failed.",
        request=request,
        details={"errors": exc.errors()},
    )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Return service health status and SQLite dependency check."""
    db_ok = check_db_health()
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        service=SERVICE_NAME,
        version=SERVICE_VERSION,
        host=HOST,
        port=PORT,
        timestamp=_utc_now(),
    )


@router.get("/api/healthcare/health", response_model=HealthResponse)
def unified_healthcare_health() -> HealthResponse:
    """Healthcare health check exposed under /api/healthcare/health on unified server."""
    db_ok = check_db_health()
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        service=SERVICE_NAME,
        version=SERVICE_VERSION,
        host=HOST,
        port=PORT,
        timestamp=_utc_now(),
    )


@router.get("/api/providers", response_model=ProvidersResponse)
def list_providers(
    category: str | None = Query(default=None),
    max_fee: int | None = Query(default=None, ge=0),
    max_wait_days: int | None = Query(default=None, ge=0),
    city: str | None = Query(default=None),
    language: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    q: str | None = Query(default=None),
    accepting_only: bool = Query(default=True),
) -> ProvidersResponse:
    """Discover simulated government, private, medical college, and NGO care providers."""
    with get_connection() as conn:
        items = query_providers(
            conn,
            category=category,
            max_fee=max_fee,
            max_wait_days=max_wait_days,
            city=city,
            language=language,
            mode=mode,
            q=q,
            accepting_only=accepting_only,
        )
    return ProvidersResponse(
        count=len(items),
        filters_applied={
            "category": category,
            "max_fee": max_fee,
            "max_wait_days": max_wait_days,
            "city": city,
            "language": language,
            "mode": mode,
            "q": q,
            "accepting_only": accepting_only,
        },
        is_simulated=True,
        disclaimer=SIMULATED_DATA_DISCLAIMER,
        providers=items,
    )


def _persist_safebridge_plan(
    conn: Any,
    plan: SafeBridgePlanResponse,
    appointment_id: str | None,
    difficulty_trend: str,
) -> None:
    conn.execute(
        """
        INSERT INTO safebridge_plans (
            plan_id, session_id, patient_id, appointment_id, waiting_days,
            cadence_label, difficulty_trend, plan_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            plan.plan_id,
            plan.session_id,
            plan.patient_id,
            appointment_id,
            plan.waiting_days,
            plan.cadence_label,
            difficulty_trend,
            plan.model_dump_json(),
            plan.created_at,
        ),
    )
    now = plan.created_at
    for item in plan.internal_ai_schedule:
        conn.execute(
            """
            INSERT INTO safebridge_activities (
                activity_id, plan_id, session_id, day_index, phase, activity_type,
                title, focus_theme, conversational_prompt, micro_routine_suggestion,
                sleep_or_grounding_cue, reminder_time, state, rescheduled_to,
                patient_feedback, session_break_flag, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.activity_id,
                plan.plan_id,
                plan.session_id,
                item.day_index,
                item.phase,
                item.activity_type,
                item.title,
                item.focus_theme,
                item.conversational_prompt,
                item.micro_routine_suggestion,
                item.sleep_or_grounding_cue,
                item.reminder_time,
                item.state,
                item.rescheduled_to,
                "",
                0,
                now,
            ),
        )


@router.post("/api/appointments", response_model=AppointmentResponse, status_code=201)
def create_appointment(payload: AppointmentCreateRequest) -> AppointmentResponse:
    """Create a clearly labelled simulated appointment with wait tracking & SafeBridge link."""
    with get_connection() as conn:
        provider = get_provider(conn, payload.provider_id)
        if not provider:
            raise ApiError(
                status_code=404,
                code="PROVIDER_NOT_FOUND",
                message=f"Provider '{payload.provider_id}' was not found.",
            )
        if payload.consultation_mode not in provider.consultation_modes:
            raise ApiError(
                status_code=400,
                code="MODE_NOT_SUPPORTED",
                message=(
                    f"Provider '{provider.name}' supports modes "
                    f"{provider.consultation_modes}, not '{payload.consultation_mode}'."
                ),
            )

        wait_days = max(provider.next_available_days, 1)
        scheduled_dt = datetime.now(timezone.utc).date() + timedelta(days=wait_days)
        scheduled_date = payload.preferred_date or scheduled_dt.isoformat()
        now = _utc_now()
        appointment_id = f"appt_{uuid4().hex[:10]}"
        confirmation_code = f"SIM-{uuid4().hex[:6].upper()}"

        alternatives = recommend_affordable_alternatives(
            conn,
            exclude_provider_id=provider.provider_id,
            current_wait_days=wait_days,
            budget_max_inr=payload.budget_max_inr,
        )

        concerns = [payload.symptoms_summary] if payload.symptoms_summary else []
        plan = generate_adaptive_plan(
            session_id=payload.session_id,
            patient_id=payload.patient_id,
            waiting_days=wait_days,
            difficulty_trend=payload.difficulty_trend,
            primary_concerns=concerns,
            preferred_pace="gentle" if payload.difficulty_trend == "worsening" else "balanced",
            affordable_alternatives=alternatives,
        )
        _persist_safebridge_plan(conn, plan, appointment_id, payload.difficulty_trend)

        conn.execute(
            """
            INSERT INTO appointments (
                appointment_id, confirmation_code, session_id, patient_id, provider_id,
                consultation_mode, scheduled_date, waiting_period_days, status,
                difficulty_trend, symptoms_summary, budget_max_inr, safebridge_plan_id,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                appointment_id,
                confirmation_code,
                payload.session_id,
                payload.patient_id,
                provider.provider_id,
                payload.consultation_mode,
                scheduled_date,
                wait_days,
                "simulated_confirmed",
                payload.difficulty_trend,
                payload.symptoms_summary,
                payload.budget_max_inr,
                plan.plan_id,
                now,
                now,
            ),
        )
        conn.commit()

    worsening = payload.difficulty_trend == "worsening"
    if worsening:
        _notify_desktop_escalation(
            payload.session_id,
            "Patient reported worsening difficulties during appointment scheduling",
            severity="urgent",
        )
    return AppointmentResponse(
        appointment_id=appointment_id,
        confirmation_code=confirmation_code,
        session_id=payload.session_id,
        patient_id=payload.patient_id,
        provider=provider,
        consultation_mode=payload.consultation_mode,
        scheduled_date=scheduled_date,
        waiting_period_days=wait_days,
        status="simulated_confirmed",
        difficulty_trend=payload.difficulty_trend,
        is_simulated=True,
        booking_disclaimer=SIMULATED_DATA_DISCLAIMER,
        safebridge_plan_id=plan.plan_id,
        alternative_affordable_care=alternatives if worsening else [],
        escalation_required=worsening,
        helpline_resources=TELE_MANAS_RESOURCES if worsening else [TELE_MANAS_RESOURCES[0]],
        created_at=now,
    )


def _assert_appointment_access(row: Any, session_id: str | None) -> None:
    """Enforce session ownership when session_id is supplied for appointment access."""
    if session_id and row["session_id"] != session_id:
        raise ApiError(
            status_code=403,
            code="SESSION_ACCESS_DENIED",
            message="This session does not have permission to access or modify that appointment.",
        )


def _compute_date_and_wait_days(
    *,
    requested_date: str | None,
    provider_wait_days: int,
) -> tuple[str, int]:
    """Validate optional ISO date and compute non-negative waiting_period_days."""
    today = datetime.now(timezone.utc).date()
    default_wait = max(int(provider_wait_days), 1)
    if not requested_date:
        return (today + timedelta(days=default_wait)).isoformat(), default_wait
    try:
        parsed = datetime.strptime(requested_date.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ApiError(
            status_code=400,
            code="INVALID_DATE_FORMAT",
            message="scheduled_date must use YYYY-MM-DD format.",
        ) from exc
    if parsed < today:
        raise ApiError(
            status_code=400,
            code="INVALID_DATE_PAST",
            message="Cannot schedule or reschedule an appointment into a past date.",
        )
    wait_days = max((parsed - today).days, 1)
    return parsed.isoformat(), wait_days


@router.get("/api/appointments")
def list_appointments(
    session_id: str | None = Query(default=None),
    patient_id: str | None = Query(default=None),
    include_cancelled: bool = Query(default=True),
) -> dict[str, Any]:
    """List simulated appointments and remaining waiting days."""
    with get_connection() as conn:
        sql = "SELECT * FROM appointments WHERE 1=1"
        params: list[Any] = []
        if session_id:
            sql += " AND session_id = ?"
            params.append(session_id)
        if patient_id:
            sql += " AND patient_id = ?"
            params.append(patient_id)
        if not include_cancelled:
            sql += " AND status != 'cancelled'"
        sql += " ORDER BY created_at DESC, rowid DESC"
        rows = conn.execute(sql, params).fetchall()

        results = []
        for r in rows:
            provider = get_provider(conn, r["provider_id"])
            results.append(
                {
                    "appointment_id": r["appointment_id"],
                    "confirmation_code": r["confirmation_code"],
                    "session_id": r["session_id"],
                    "patient_id": r["patient_id"],
                    "provider": provider.model_dump() if provider else None,
                    "consultation_mode": r["consultation_mode"],
                    "scheduled_date": r["scheduled_date"],
                    "waiting_period_days": int(r["waiting_period_days"]),
                    "status": r["status"],
                    "difficulty_trend": r["difficulty_trend"],
                    "symptoms_summary": r["symptoms_summary"],
                    "safebridge_plan_id": r["safebridge_plan_id"],
                    "is_simulated": True,
                    "booking_disclaimer": SIMULATED_DATA_DISCLAIMER,
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
            )
    return {"count": len(results), "appointments": results}


@router.get("/api/appointments/{appointment_id}", response_model=AppointmentResponse)
def get_appointment_detail(
    appointment_id: str,
    session_id: str | None = Query(default=None),
) -> AppointmentResponse:
    """Retrieve a single simulated appointment with optional session ownership verification."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM appointments WHERE appointment_id = ?", (appointment_id,)
        ).fetchone()
        if not row:
            raise ApiError(
                status_code=404,
                code="APPOINTMENT_NOT_FOUND",
                message=f"Appointment '{appointment_id}' was not found.",
            )
        _assert_appointment_access(row, session_id)
        provider = get_provider(conn, row["provider_id"])
        assert provider is not None
        wait_days = int(row["waiting_period_days"])
        worsening = row["difficulty_trend"] == "worsening"
        alternatives = (
            recommend_affordable_alternatives(
                conn,
                exclude_provider_id=provider.provider_id,
                current_wait_days=wait_days,
                budget_max_inr=row["budget_max_inr"],
            )
            if worsening
            else []
        )
    return AppointmentResponse(
        appointment_id=row["appointment_id"],
        confirmation_code=row["confirmation_code"],
        session_id=row["session_id"],
        patient_id=row["patient_id"],
        provider=provider,
        consultation_mode=row["consultation_mode"],
        scheduled_date=row["scheduled_date"],
        waiting_period_days=wait_days,
        status=row["status"],
        difficulty_trend=row["difficulty_trend"],
        is_simulated=True,
        booking_disclaimer=SIMULATED_DATA_DISCLAIMER,
        safebridge_plan_id=row["safebridge_plan_id"],
        alternative_affordable_care=alternatives,
        escalation_required=worsening,
        helpline_resources=TELE_MANAS_RESOURCES if worsening else [TELE_MANAS_RESOURCES[0]],
        created_at=row["created_at"],
    )


@router.post("/api/appointments/{appointment_id}/cancel", response_model=AppointmentResponse)
def cancel_appointment(
    appointment_id: str, payload: AppointmentCancelRequest
) -> AppointmentResponse:
    """Cancel an existing simulated appointment only after explicit confirmation."""
    if not payload.confirmed:
        raise ApiError(
            status_code=400,
            code="CONFIRMATION_REQUIRED",
            message="Explicit confirmation is required before cancelling an appointment.",
        )
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM appointments WHERE appointment_id = ?", (appointment_id,)
        ).fetchone()
        if not row:
            raise ApiError(
                status_code=404,
                code="APPOINTMENT_NOT_FOUND",
                message=f"Appointment '{appointment_id}' was not found.",
            )
        _assert_appointment_access(row, payload.session_id)
        if row["status"] == "cancelled":
            raise ApiError(
                status_code=400,
                code="ALREADY_CANCELLED",
                message="This appointment is already cancelled.",
            )
        provider = get_provider(conn, row["provider_id"])
        assert provider is not None
        now = _utc_now()
        notes = row["symptoms_summary"]
        if payload.reason.strip():
            notes = f"{notes} | Cancelled: {payload.reason.strip()}".strip(" |")
        conn.execute(
            "UPDATE appointments SET status = 'cancelled', symptoms_summary = ?, updated_at = ? WHERE appointment_id = ?",
            (notes[:2000], now, appointment_id),
        )
        conn.commit()
    return AppointmentResponse(
        appointment_id=row["appointment_id"],
        confirmation_code=row["confirmation_code"],
        session_id=row["session_id"],
        patient_id=row["patient_id"],
        provider=provider,
        consultation_mode=row["consultation_mode"],
        scheduled_date=row["scheduled_date"],
        waiting_period_days=int(row["waiting_period_days"]),
        status="cancelled",
        difficulty_trend=row["difficulty_trend"],
        is_simulated=True,
        booking_disclaimer=SIMULATED_DATA_DISCLAIMER,
        safebridge_plan_id=row["safebridge_plan_id"],
        alternative_affordable_care=[],
        escalation_required=False,
        helpline_resources=[TELE_MANAS_RESOURCES[0]],
        created_at=row["created_at"],
    )


@router.post("/api/appointments/{appointment_id}/reschedule", response_model=AppointmentResponse)
def reschedule_appointment(
    appointment_id: str, payload: AppointmentRescheduleRequest
) -> AppointmentResponse:
    """Reschedule an existing appointment cleanly after explicit patient confirmation."""
    if not payload.confirmed:
        raise ApiError(
            status_code=400,
            code="CONFIRMATION_REQUIRED",
            message="Explicit confirmation is required before rescheduling an appointment.",
        )
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM appointments WHERE appointment_id = ?", (appointment_id,)
        ).fetchone()
        if not row:
            raise ApiError(
                status_code=404,
                code="APPOINTMENT_NOT_FOUND",
                message=f"Appointment '{appointment_id}' was not found.",
            )
        _assert_appointment_access(row, payload.session_id)
        if row["status"] == "cancelled":
            raise ApiError(
                status_code=400,
                code="APPOINTMENT_CANCELLED",
                message="Cannot reschedule a cancelled appointment; create a new booking instead.",
            )
        target_provider_id = payload.provider_id or row["provider_id"]
        provider = get_provider(conn, target_provider_id)
        if not provider:
            raise ApiError(
                status_code=404,
                code="PROVIDER_NOT_FOUND",
                message=f"Provider '{target_provider_id}' was not found.",
            )
        new_mode = payload.consultation_mode or row["consultation_mode"]
        if new_mode not in provider.consultation_modes:
            new_mode = provider.consultation_modes[0]
        new_date, wait_days = _compute_date_and_wait_days(
            requested_date=payload.scheduled_date,
            provider_wait_days=provider.next_available_days,
        )
        now = _utc_now()
        conn.execute(
            """
            UPDATE appointments
            SET provider_id = ?, consultation_mode = ?, scheduled_date = ?,
                waiting_period_days = ?, status = 'rescheduled', updated_at = ?
            WHERE appointment_id = ?
            """,
            (provider.provider_id, new_mode, new_date, wait_days, now, appointment_id),
        )
        if row["safebridge_plan_id"]:
            adapt_plan_activities_for_wellbeing(
                conn,
                plan_id=row["safebridge_plan_id"],
                waiting_days=wait_days,
                difficulty_trend=row["difficulty_trend"],
            )
        conn.commit()
        worsening = row["difficulty_trend"] == "worsening"
        alternatives = recommend_affordable_alternatives(
            conn,
            exclude_provider_id=provider.provider_id,
            current_wait_days=wait_days,
            budget_max_inr=row["budget_max_inr"],
        )
    return AppointmentResponse(
        appointment_id=row["appointment_id"],
        confirmation_code=row["confirmation_code"],
        session_id=row["session_id"],
        patient_id=row["patient_id"],
        provider=provider,
        consultation_mode=new_mode,
        scheduled_date=new_date,
        waiting_period_days=wait_days,
        status="rescheduled",
        difficulty_trend=row["difficulty_trend"],
        is_simulated=True,
        booking_disclaimer=SIMULATED_DATA_DISCLAIMER,
        safebridge_plan_id=row["safebridge_plan_id"],
        alternative_affordable_care=alternatives,
        escalation_required=worsening,
        helpline_resources=TELE_MANAS_RESOURCES if worsening else [TELE_MANAS_RESOURCES[0]],
        created_at=row["created_at"],
    )


@router.get("/api/appointments/{appointment_id}/earlier-options")
def get_earlier_appointment_options(
    appointment_id: str,
    session_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Find real simulated care options with shorter waiting periods than the current appointment."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM appointments WHERE appointment_id = ?", (appointment_id,)
        ).fetchone()
        if not row:
            raise ApiError(
                status_code=404,
                code="APPOINTMENT_NOT_FOUND",
                message=f"Appointment '{appointment_id}' was not found.",
            )
        _assert_appointment_access(row, session_id)
        current_wait = int(row["waiting_period_days"])
        all_providers = query_providers(conn, accepting_only=True)
        faster = [
            p.model_dump()
            for p in all_providers
            if p.provider_id != row["provider_id"] and p.next_available_days < current_wait
        ]
        faster.sort(key=lambda item: (item["next_available_days"], item["fee_inr"]))
    return {
        "appointment_id": appointment_id,
        "current_wait_days": current_wait,
        "current_scheduled_date": row["scheduled_date"],
        "count": len(faster),
        "earlier_options": faster,
        "is_simulated": True,
        "disclaimer": SIMULATED_DATA_DISCLAIMER,
    }


@router.patch("/api/appointments/{appointment_id}", response_model=AppointmentResponse)
def update_appointment(
    appointment_id: str, payload: AppointmentUpdateRequest
) -> AppointmentResponse:
    """Update appointment status or report worsening difficulties for earlier affordable care."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM appointments WHERE appointment_id = ?", (appointment_id,)
        ).fetchone()
        if not row:
            raise ApiError(
                status_code=404,
                code="APPOINTMENT_NOT_FOUND",
                message=f"Appointment '{appointment_id}' was not found.",
            )
        _assert_appointment_access(row, payload.session_id)
        target_provider_id = payload.provider_id or row["provider_id"]
        provider = get_provider(conn, target_provider_id)
        if not provider:
            raise ApiError(
                status_code=404,
                code="PROVIDER_NOT_FOUND",
                message=f"Provider '{target_provider_id}' was not found.",
            )

        new_trend = payload.difficulty_trend or row["difficulty_trend"]
        new_symptoms = (
            payload.symptoms_summary
            if payload.symptoms_summary is not None
            else row["symptoms_summary"]
        )
        if payload.cancellation_reason:
            new_symptoms = f"{new_symptoms} | {payload.cancellation_reason}".strip(" |")
        new_budget = (
            payload.budget_max_inr
            if payload.budget_max_inr is not None
            else row["budget_max_inr"]
        )
        new_mode = payload.consultation_mode or row["consultation_mode"]
        if new_mode not in provider.consultation_modes:
            raise ApiError(
                status_code=400,
                code="MODE_NOT_SUPPORTED",
                message=f"Provider '{provider.name}' supports {provider.consultation_modes}, not '{new_mode}'.",
            )
        new_status = payload.status or row["status"]
        new_date = row["scheduled_date"]
        wait_days = int(row["waiting_period_days"])
        if payload.scheduled_date or payload.provider_id:
            new_date, wait_days = _compute_date_and_wait_days(
                requested_date=payload.scheduled_date,
                provider_wait_days=provider.next_available_days,
            )
        now = _utc_now()

        conn.execute(
            """
            UPDATE appointments
            SET provider_id = ?, consultation_mode = ?, scheduled_date = ?,
                waiting_period_days = ?, difficulty_trend = ?, symptoms_summary = ?,
                budget_max_inr = ?, status = ?, updated_at = ?
            WHERE appointment_id = ?
            """,
            (
                provider.provider_id,
                new_mode,
                new_date,
                wait_days,
                new_trend,
                new_symptoms,
                new_budget,
                new_status,
                now,
                appointment_id,
            ),
        )

        worsening = new_trend == "worsening"
        if row["safebridge_plan_id"] and (payload.difficulty_trend or payload.scheduled_date or payload.provider_id):
            adapt_plan_activities_for_wellbeing(
                conn,
                plan_id=row["safebridge_plan_id"],
                difficulty_trend=new_trend,
                waiting_days=wait_days,
                primary_concerns=[new_symptoms] if new_symptoms else None,
            )
        conn.commit()

        alternatives = (
            recommend_affordable_alternatives(
                conn,
                exclude_provider_id=provider.provider_id,
                current_wait_days=wait_days,
                budget_max_inr=new_budget,
            )
            if worsening
            else []
        )

    if worsening:
        _notify_desktop_escalation(
            row["session_id"],
            "Worsening symptom trend reported on appointment update",
            severity="urgent",
        )

    return AppointmentResponse(
        appointment_id=row["appointment_id"],
        confirmation_code=row["confirmation_code"],
        session_id=row["session_id"],
        patient_id=row["patient_id"],
        provider=provider,
        consultation_mode=new_mode,
        scheduled_date=new_date,
        waiting_period_days=wait_days,
        status=new_status,
        difficulty_trend=new_trend,
        is_simulated=True,
        booking_disclaimer=SIMULATED_DATA_DISCLAIMER,
        safebridge_plan_id=row["safebridge_plan_id"],
        alternative_affordable_care=alternatives,
        escalation_required=worsening,
        helpline_resources=TELE_MANAS_RESOURCES if worsening else [TELE_MANAS_RESOURCES[0]],
        created_at=row["created_at"],
    )


@router.post("/safebridge/assess", response_model=SafeBridgeAssessResponse)
@router.post("/api/safebridge/assess", response_model=SafeBridgeAssessResponse)
def safebridge_assess(payload: SafeBridgeAssessRequest) -> SafeBridgeAssessResponse:
    """Multi-factor SafeBridge urgency assessment (AI score is never used alone)."""
    result = assess_urgency(
        text=payload.text,
        risk_score=payload.risk_score,
        language=payload.language,
        functional_difficulty=payload.functional_difficulty,
        difficulty_trend=payload.difficulty_trend,
    )
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO safebridge_assessments (
                assessment_id, session_id, text_summary, risk_score, language,
                severity, escalate, urgency_basis_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"sba_{uuid4().hex[:10]}",
                payload.session_id,
                payload.text[:500],
                payload.risk_score,
                payload.language,
                result.severity,
                1 if result.escalate else 0,
                json.dumps(result.urgency_basis),
                _utc_now(),
            ),
        )
        conn.commit()
    if result.escalate:
        _notify_desktop_escalation(
            payload.session_id,
            f"SafeBridge assessment triggered escalation ({result.severity})",
            severity="crisis" if result.severity in ("critical", "high") else "urgent",
        )
    return result


@router.post("/api/safebridge/plan", response_model=SafeBridgePlanResponse, status_code=201)
def create_safebridge_plan(payload: SafeBridgePlanRequest) -> SafeBridgePlanResponse:
    """Create an adaptive SafeBridge plan for any waiting period (3, 10, 20, or N days)."""
    with get_connection() as conn:
        if payload.appointment_id:
            appt_row = conn.execute(
                "SELECT session_id FROM appointments WHERE appointment_id = ?",
                (payload.appointment_id,),
            ).fetchone()
            if not appt_row:
                raise ApiError(
                    status_code=404,
                    code="APPOINTMENT_NOT_FOUND",
                    message=f"Appointment '{payload.appointment_id}' was not found.",
                )
            if appt_row["session_id"] != payload.session_id:
                raise ApiError(
                    status_code=403,
                    code="SESSION_ACCESS_DENIED",
                    message="Appointment belongs to a different session.",
                )
        alternatives = (
            recommend_affordable_alternatives(conn, current_wait_days=payload.waiting_days)
            if payload.difficulty_trend == "worsening"
            else []
        )
        plan = generate_adaptive_plan(
            session_id=payload.session_id,
            patient_id=payload.patient_id,
            waiting_days=payload.waiting_days,
            difficulty_trend=payload.difficulty_trend,
            primary_concerns=payload.primary_concerns,
            preferred_pace=payload.preferred_pace,
            affordable_alternatives=alternatives,
        )
        _persist_safebridge_plan(conn, plan, payload.appointment_id, payload.difficulty_trend)
        conn.commit()
    return plan


@router.post("/api/safebridge/plan/{plan_id}/adapt", response_model=SafeBridgePlanResponse)
def adapt_safebridge_plan(
    plan_id: str, payload: SafeBridgeAdaptRequest
) -> SafeBridgePlanResponse:
    """Dynamically adapt an active SafeBridge plan to updated wait days and wellbeing."""
    with get_connection() as conn:
        plan, found = adapt_plan_activities_for_wellbeing(
            conn,
            plan_id=plan_id,
            mood_score=payload.mood_score,
            sleep_hours=payload.sleep_hours,
            functional_difficulty=payload.functional_difficulty,
            difficulty_trend=payload.difficulty_trend,
            waiting_days=payload.waiting_days,
            primary_concerns=payload.primary_concerns,
        )
        if not found or plan is None:
            raise ApiError(
                status_code=404,
                code="SAFEBRIDGE_PLAN_NOT_FOUND",
                message=f"SafeBridge plan '{plan_id}' was not found.",
            )
        if payload.difficulty_trend == "worsening" or (
            payload.functional_difficulty is not None and payload.functional_difficulty >= 8
        ):
            plan.affordable_care_alternatives = recommend_affordable_alternatives(
                conn, current_wait_days=plan.waiting_days
            )
            conn.execute(
                "UPDATE safebridge_plans SET plan_json = ? WHERE plan_id = ?",
                (plan.model_dump_json(), plan_id),
            )
        conn.commit()
    return plan


@router.get("/api/safebridge/session/{session_id}")
def get_safebridge_by_session(session_id: str) -> dict[str, Any]:
    """Retrieve the session's active appointment, SafeBridge plan, and next activity."""
    with get_connection() as conn:
        appt_row = conn.execute(
            """
            SELECT * FROM appointments
            WHERE session_id = ?
            ORDER BY CASE WHEN status != 'cancelled' THEN 0 ELSE 1 END, created_at DESC, rowid DESC
            LIMIT 1
            """,
            (session_id,),
        ).fetchone()
        plan_row = conn.execute(
            "SELECT * FROM safebridge_plans WHERE session_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (session_id,),
        ).fetchone()

        appointment_dict = None
        if appt_row:
            provider = get_provider(conn, appt_row["provider_id"])
            appointment_dict = {
                "appointment_id": appt_row["appointment_id"],
                "confirmation_code": appt_row["confirmation_code"],
                "session_id": appt_row["session_id"],
                "patient_id": appt_row["patient_id"],
                "provider": provider.model_dump() if provider else None,
                "consultation_mode": appt_row["consultation_mode"],
                "scheduled_date": appt_row["scheduled_date"],
                "waiting_period_days": int(appt_row["waiting_period_days"]),
                "status": appt_row["status"],
                "difficulty_trend": appt_row["difficulty_trend"],
                "safebridge_plan_id": appt_row["safebridge_plan_id"],
                "is_simulated": True,
                "booking_disclaimer": SIMULATED_DATA_DISCLAIMER,
                "created_at": appt_row["created_at"],
            }

        if not plan_row:
            return {
                "session_id": session_id,
                "has_plan": False,
                "appointment": appointment_dict,
                "plan": None,
                "next_activity": None,
                "is_simulated": True,
                "disclaimer": SIMULATED_DATA_DISCLAIMER,
            }

        plan = SafeBridgePlanResponse.model_validate_json(plan_row["plan_json"])
        act_rows = conn.execute(
            "SELECT * FROM safebridge_activities WHERE plan_id = ? ORDER BY day_index ASC",
            (plan.plan_id,),
        ).fetchall()
        if act_rows:
            plan.internal_ai_schedule = [row_to_activity(r) for r in act_rows]

    next_payload = get_next_safebridge_activity(
        session_id=session_id,
        current_day=None,
        local_time=None,
        is_session_resume=False,
    ).model_dump()
    return {
        "session_id": session_id,
        "has_plan": True,
        "appointment": appointment_dict,
        "plan": plan.model_dump(),
        "next_activity": next_payload,
        "is_simulated": True,
        "disclaimer": SIMULATED_DATA_DISCLAIMER,
    }


@router.get("/api/safebridge/plan/{plan_id}", response_model=SafeBridgePlanResponse)
def get_safebridge_plan(plan_id: str) -> SafeBridgePlanResponse:
    """Retrieve a stored SafeBridge adaptive support plan by ID with latest task states."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT plan_json FROM safebridge_plans WHERE plan_id = ?", (plan_id,)
        ).fetchone()
        if not row:
            raise ApiError(
                status_code=404,
                code="SAFEBRIDGE_PLAN_NOT_FOUND",
                message=f"SafeBridge plan '{plan_id}' was not found.",
            )
        plan = SafeBridgePlanResponse.model_validate_json(row["plan_json"])
        act_rows = conn.execute(
            "SELECT * FROM safebridge_activities WHERE plan_id = ? ORDER BY day_index ASC",
            (plan_id,),
        ).fetchall()
        if act_rows:
            plan.internal_ai_schedule = [row_to_activity(r) for r in act_rows]
    return plan


@router.patch(
    "/api/safebridge/activities/{activity_id}/state",
    response_model=ActivityStateResponse,
)
@router.post(
    "/api/safebridge/activities/{activity_id}/state",
    response_model=ActivityStateResponse,
)
def update_activity_state(
    activity_id: str, payload: ActivityStateUpdateRequest
) -> ActivityStateResponse:
    """Update conversational task state without patient-facing checkboxes."""
    now = _utc_now()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM safebridge_activities WHERE activity_id = ?", (activity_id,)
        ).fetchone()
        if not row:
            raise ApiError(
                status_code=404,
                code="ACTIVITY_NOT_FOUND",
                message=f"SafeBridge activity '{activity_id}' was not found.",
            )

        new_reminder_time = row["reminder_time"]
        if payload.state == "rescheduled" and payload.rescheduled_to:
            if re.match(r"^\d{2}:\d{2}$", payload.rescheduled_to.strip()):
                new_reminder_time = payload.rescheduled_to.strip()

        conn.execute(
            """
            UPDATE safebridge_activities
            SET state = ?, rescheduled_to = ?, reminder_time = ?,
                patient_feedback = ?, session_break_flag = ?, updated_at = ?
            WHERE activity_id = ?
            """,
            (
                payload.state,
                payload.rescheduled_to,
                new_reminder_time,
                payload.patient_feedback,
                1 if payload.session_break else 0,
                now,
                activity_id,
            ),
        )
        conn.commit()

    return ActivityStateResponse(
        activity_id=activity_id,
        plan_id=row["plan_id"],
        session_id=row["session_id"],
        day_index=int(row["day_index"]),
        activity_type=row["activity_type"],
        state=payload.state,
        rescheduled_to=payload.rescheduled_to,
        patient_feedback=payload.patient_feedback,
        session_break_recorded=payload.session_break,
        patient_facing_checkboxes=False,
        updated_at=now,
    )


@router.get("/api/safebridge/next", response_model=NextActivityResponse)
def get_next_safebridge_activity(
    session_id: str = Query(..., min_length=1),
    current_day: int | None = Query(default=None, ge=1, le=90),
    local_time: str | None = Query(default=None, pattern=r"^\d{2}:\d{2}$"),
    is_session_resume: bool = Query(default=False),
) -> NextActivityResponse:
    """Return the next suitable activity, prompt, reminder time, and patient context for AI Engine."""
    with get_connection() as conn:
        plan_row = conn.execute(
            "SELECT * FROM safebridge_plans WHERE session_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        if not plan_row:
            raise ApiError(
                status_code=404,
                code="SAFEBRIDGE_PLAN_NOT_FOUND",
                message=f"No SafeBridge plan found for session '{session_id}'.",
            )

        plan_id = plan_row["plan_id"]
        waiting_days = int(plan_row["waiting_days"])
        act_rows = conn.execute(
            "SELECT * FROM safebridge_activities WHERE plan_id = ? ORDER BY day_index ASC",
            (plan_id,),
        ).fetchall()
        activities = [row_to_activity(r) for r in act_rows]

        checkins = conn.execute(
            "SELECT * FROM checkins WHERE session_id = ? ORDER BY created_at DESC, rowid DESC",
            (session_id,),
        ).fetchall()
        appt = conn.execute(
            """
            SELECT a.*, p.name AS provider_name, p.category AS provider_category, p.fee_inr
            FROM appointments a
            JOIN providers p ON a.provider_id = p.provider_id
            WHERE a.session_id = ?
            ORDER BY a.created_at DESC, a.rowid DESC LIMIT 1
            """,
            (session_id,),
        ).fetchone()

        effective_day = current_day or min(len(checkins) + 1, waiting_days)
        days_remaining = max(waiting_days - effective_day + 1, 0)

        # Filter to open/actionable tasks (ignore completed, declined, skipped)
        open_tasks = [
            a for a in activities if a.state in ("accepted", "rescheduled", "proposed")
        ]
        evening_mode = local_time is not None and local_time >= "20:00"

        chosen = None
        if days_remaining <= 1:
            chosen = next(
                (a for a in open_tasks if a.activity_type == "appointment_reminder"),
                None,
            )
        if chosen is None and evening_mode:
            chosen = next(
                (
                    a
                    for a in open_tasks
                    if a.activity_type == "bedtime_routine" and a.day_index >= effective_day
                ),
                None,
            )
        if chosen is None:
            # Prefer accepted/rescheduled tasks for current day, then earliest open task >= effective_day
            same_day = [a for a in open_tasks if a.day_index == effective_day]
            chosen = next(
                (a for a in same_day if a.state in ("accepted", "rescheduled")),
                same_day[0] if same_day else None,
            )
        if chosen is None and open_tasks:
            chosen = next(
                (a for a in open_tasks if a.day_index >= effective_day),
                open_tasks[0],
            )

        session_break_rows = [r for r in act_rows if int(r["session_break_flag"]) == 1]
        resuming = is_session_resume or len(session_break_rows) > 0
        last_outcome = None
        if act_rows:
            touched = [r for r in act_rows if r["state"] != "proposed"]
            if touched:
                latest_touched = sorted(touched, key=lambda r: r["updated_at"], reverse=True)[0]
                last_outcome = {
                    "activity_id": latest_touched["activity_id"],
                    "title": latest_touched["title"],
                    "state": latest_touched["state"],
                }

        latest_checkin = dict(checkins[0]) if checkins else None
        latest_trend = (
            latest_checkin["difficulty_trend"]
            if latest_checkin
            else plan_row["difficulty_trend"]
        )
        latest_diff = int(latest_checkin["functional_difficulty"]) if latest_checkin else None
        latest_mood = int(latest_checkin["mood_score"]) if latest_checkin else None
        latest_sleep = float(latest_checkin["sleep_hours"]) if latest_checkin else None

        escalation_required = (
            latest_trend == "worsening"
            or (latest_diff is not None and latest_diff >= 8)
            or (latest_mood is not None and latest_mood <= 2)
            or (latest_sleep is not None and latest_sleep <= 3.0)
        )
        reassessed_care = (
            recommend_affordable_alternatives(
                conn,
                exclude_provider_id=appt["provider_id"] if appt else None,
                current_wait_days=days_remaining or waiting_days,
            )
            if escalation_required
            else []
        )

        # Pending reminders (bedtime routines, daily checkins, appointment reminders)
        pending_reminders = [
            {
                "activity_id": a.activity_id,
                "day_index": a.day_index,
                "activity_type": a.activity_type,
                "title": a.title,
                "reminder_time": a.rescheduled_to or a.reminder_time,
                "state": a.state,
            }
            for a in open_tasks
            if a.day_index >= effective_day
        ][:4]

        if chosen is not None:
            prompt = chosen.conversational_prompt
            if resuming:
                prompt = (
                    "Welcome back whenever you are ready — no need to catch up on missed "
                    f"items. {prompt}"
                )
            reminder_time = chosen.rescheduled_to or chosen.reminder_time
        else:
            prompt = (
                "All scheduled SafeBridge activities for this wait are wrapped up. "
                "Check in warmly on how they feel ahead of their appointment."
            )
            reminder_time = None

        avg_mood = (
            round(sum(int(c["mood_score"]) for c in checkins) / len(checkins), 2)
            if checkins
            else None
        )
        avg_sleep = (
            round(sum(float(c["sleep_hours"]) for c in checkins) / len(checkins), 2)
            if checkins
            else None
        )

    return NextActivityResponse(
        session_id=session_id,
        plan_id=plan_id,
        waiting_days=waiting_days,
        days_remaining=days_remaining,
        cadence_label=plan_row["cadence_label"],
        patient_facing_checkboxes=False,
        presentation_mode="conversational_weave",
        next_activity=chosen,
        conversation_prompt=prompt,
        reminder_time=reminder_time,
        pending_reminders=pending_reminders,
        session_break_context={
            "resuming_after_break": resuming,
            "last_activity_outcome": last_outcome,
            "skip_guilt_policy": "Never scold or re-prompt declined/skipped tasks.",
        },
        patient_context={
            "total_checkins": len(checkins),
            "average_mood_score": avg_mood,
            "average_sleep_hours": avg_sleep,
            "latest_difficulty_trend": latest_trend,
            "latest_functional_difficulty": latest_diff,
            "latest_symptom_notes": latest_checkin["symptom_notes"] if latest_checkin else "",
            "simulated_appointment": (
                {
                    "appointment_id": appt["appointment_id"],
                    "provider_name": appt["provider_name"],
                    "scheduled_date": appt["scheduled_date"],
                    "waiting_period_days": int(appt["waiting_period_days"]),
                    "status": appt["status"],
                }
                if appt
                else None
            ),
        },
        escalation_required=escalation_required,
        helpline_resources=TELE_MANAS_RESOURCES if escalation_required else [TELE_MANAS_RESOURCES[0]],
        reassessed_care_options=reassessed_care,
    )


@router.post("/healthcare/checkin", response_model=CheckinResponse, status_code=201)
@router.post("/api/checkins", response_model=CheckinResponse, status_code=201)
def record_checkin(payload: CheckinRequest) -> CheckinResponse:
    """Store daily wellbeing check-in, adapt SafeBridge plan, and reassess care if worsening."""
    checkin_id = f"chk_{uuid4().hex[:10]}"
    now = _utc_now()
    checkin_date = payload.checkin_date or datetime.now(timezone.utc).date().isoformat()

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO checkins (
                checkin_id, session_id, patient_id, checkin_date, mood_score,
                sleep_hours, sleep_quality, functional_difficulty, difficulty_trend,
                symptom_notes, conversational_summary, language, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                checkin_id,
                payload.session_id,
                payload.patient_id,
                checkin_date,
                payload.mood_score,
                payload.sleep_hours,
                payload.sleep_quality,
                payload.functional_difficulty,
                payload.difficulty_trend,
                payload.symptom_notes,
                payload.conversational_summary,
                payload.language,
                now,
            ),
        )

        # Dynamically adapt any active SafeBridge plan for this session
        plan_row = conn.execute(
            "SELECT plan_id FROM safebridge_plans WHERE session_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (payload.session_id,),
        ).fetchone()
        plan_adapted = False
        adapted_plan_id = None
        if plan_row:
            adapted_plan, plan_adapted = adapt_plan_activities_for_wellbeing(
                conn,
                plan_id=plan_row["plan_id"],
                mood_score=payload.mood_score,
                sleep_hours=payload.sleep_hours,
                functional_difficulty=payload.functional_difficulty,
                difficulty_trend=payload.difficulty_trend,
                primary_concerns=[payload.symptom_notes] if payload.symptom_notes else None,
            )
            if adapted_plan:
                adapted_plan_id = adapted_plan.plan_id

        conn.commit()

        history = conn.execute(
            """
            SELECT mood_score, sleep_hours, sleep_quality, functional_difficulty,
                   difficulty_trend, checkin_date
            FROM checkins
            WHERE session_id = ?
            ORDER BY created_at ASC, rowid ASC
            """,
            (payload.session_id,),
        ).fetchall()

        avg_mood = round(sum(int(r["mood_score"]) for r in history) / len(history), 2)
        avg_sleep = round(sum(float(r["sleep_hours"]) for r in history) / len(history), 2)
        avg_diff = round(
            sum(int(r["functional_difficulty"]) for r in history) / len(history), 2
        )

        triage = assess_urgency(
            text=payload.symptom_notes or payload.conversational_summary or "daily checkin",
            risk_score=0.0,
            language=payload.language,
            functional_difficulty=payload.functional_difficulty,
            difficulty_trend=payload.difficulty_trend,
        )
        needs_support = (
            triage.escalate
            or payload.difficulty_trend == "worsening"
            or payload.functional_difficulty >= 8
            or payload.mood_score <= 2
            or payload.sleep_hours <= 3.0
        )
        alternatives = recommend_affordable_alternatives(conn) if needs_support else []

    progress = {
        "total_checkins": len(history),
        "average_mood_score": avg_mood,
        "average_sleep_hours": avg_sleep,
        "average_functional_difficulty": avg_diff,
        "latest_trend": payload.difficulty_trend,
        "conversational_followup_cue": (
            "Offer human support options (Tele-MANAS 14416) and earlier affordable care gently."
            if needs_support
            else "Acknowledge progress warmly and weave a gentle sleep/energy check into chat."
        ),
    }

    if needs_support:
        _notify_desktop_escalation(
            payload.session_id,
            "Daily wellbeing check-in indicated urgent support need or worsening trend",
            severity="crisis" if triage.escalate and triage.severity == "critical" else "urgent",
        )

    return CheckinResponse(
        checkin_id=checkin_id,
        session_id=payload.session_id,
        patient_id=payload.patient_id,
        checkin_date=checkin_date,
        progress_tracking=progress,
        plan_adapted=plan_adapted,
        adapted_plan_id=adapted_plan_id,
        escalation_required=needs_support,
        helpline_resources=TELE_MANAS_RESOURCES if needs_support else [TELE_MANAS_RESOURCES[0]],
        alternative_affordable_care=alternatives,
        created_at=now,
    )


@router.get("/healthcare/checkins")
@router.get("/api/checkins")
def list_checkins(session_id: str = Query(..., min_length=1)) -> dict[str, Any]:
    """List local wellbeing check-ins for a session."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM checkins WHERE session_id = ? ORDER BY created_at DESC, rowid DESC",
            (session_id,),
        ).fetchall()
    return {"count": len(rows), "checkins": [dict(r) for r in rows]}


@router.get("/api/escalation/resources")
def get_escalation_resources() -> dict[str, Any]:
    """Return verified immediate human-support escalation pathways (Tele-MANAS 14416, 112)."""
    return {
        "immediate_human_support": True,
        "resources": TELE_MANAS_RESOURCES,
    }


def _aggregate_handoff_context(conn: Any, session_id: str) -> dict[str, Any]:
    checkins = conn.execute(
        "SELECT * FROM checkins WHERE session_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 6",
        (session_id,),
    ).fetchall()
    assessments = conn.execute(
        "SELECT * FROM safebridge_assessments WHERE session_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 3",
        (session_id,),
    ).fetchall()
    appt = conn.execute(
        """
        SELECT a.*, p.name AS provider_name
        FROM appointments a
        JOIN providers p ON a.provider_id = p.provider_id
        WHERE a.session_id = ?
        ORDER BY a.created_at DESC, a.rowid DESC LIMIT 1
        """,
        (session_id,),
    ).fetchone()

    symptoms = [
        f"{r['checkin_date']}: {r['symptom_notes'] or r['conversational_summary']}"
        for r in checkins
        if (r["symptom_notes"] or r["conversational_summary"])
    ]
    screening: dict[str, Any] = {}
    if assessments:
        latest = assessments[0]
        screening["SafeBridge_MultiFactor_Severity"] = latest["severity"]
        screening["SafeBridge_Escalated"] = bool(latest["escalate"])
        screening["SafeBridge_Basis"] = ", ".join(json.loads(latest["urgency_basis_json"]))

    sleep_trends = [
        {
            "date": r["checkin_date"],
            "sleep_hours": r["sleep_hours"],
            "sleep_quality": r["sleep_quality"],
            "note": f"mood {r['mood_score']}/10",
        }
        for r in checkins
    ]
    functional = [
        f"{r['checkin_date']}: difficulty {r['functional_difficulty']}/10 (trend: {r['difficulty_trend']})"
        for r in checkins
    ]
    appt_summary = (
        f"{appt['provider_name']} — {appt['scheduled_date']} "
        f"(Wait: {appt['waiting_period_days']}d, {appt['status']})"
        if appt
        else "No simulated appointment booked yet"
    )
    return {
        "symptom_history": symptoms,
        "screening_results": screening,
        "sleep_trends": sleep_trends,
        "functional_difficulties": functional,
        "appointment_status": appt_summary,
    }


@router.post("/api/handoff/preview", response_model=HandoffDraftResponse, status_code=201)
def create_handoff_preview(payload: HandoffPreviewRequest) -> HandoffDraftResponse:
    """Create an editable handoff preview draft for patient review before PDF generation."""
    now = _utc_now()
    draft_id = f"hdraft_{uuid4().hex[:10]}"
    with get_connection() as conn:
        ctx = _aggregate_handoff_context(conn, payload.session_id)
        draft = HandoffDraftResponse(
            draft_id=draft_id,
            session_id=payload.session_id,
            patient_id=payload.patient_id,
            patient_alias=payload.patient_alias,
            recipient_clinician=payload.recipient_clinician,
            patient_approved=False,
            symptom_history=ctx["symptom_history"],
            screening_results=ctx["screening_results"],
            sleep_trends=ctx["sleep_trends"],
            functional_difficulties=ctx["functional_difficulties"],
            appointment_status=ctx["appointment_status"],
            notes=payload.notes,
            editable_fields=[
                "patient_alias",
                "recipient_clinician",
                "symptom_history",
                "screening_results",
                "sleep_trends",
                "functional_difficulties",
                "notes",
                "patient_approved",
            ],
            created_at=now,
            updated_at=now,
        )
        conn.execute(
            """
            INSERT INTO handoff_drafts (
                draft_id, session_id, patient_id, patient_alias, recipient_clinician,
                patient_approved, draft_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                draft_id,
                payload.session_id,
                payload.patient_id,
                payload.patient_alias,
                payload.recipient_clinician,
                0,
                draft.model_dump_json(),
                now,
                now,
            ),
        )
        conn.commit()
    return draft


@router.patch("/api/handoff/preview/{draft_id}", response_model=HandoffDraftResponse)
def update_handoff_preview(
    draft_id: str,
    payload: HandoffDraftUpdateRequest,
    request: Request,
    session_id: str | None = Query(default=None),
) -> HandoffDraftResponse:
    """Allow the patient to correct and approve their clinical handoff summary before PDF export."""
    caller_session = payload.session_id or session_id or request.headers.get("X-Session-ID")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT session_id, draft_json FROM handoff_drafts WHERE draft_id = ?", (draft_id,)
        ).fetchone()
        if not row:
            raise ApiError(
                status_code=404,
                code="HANDOFF_DRAFT_NOT_FOUND",
                message=f"Handoff preview draft '{draft_id}' was not found.",
            )
        if not caller_session or row["session_id"] != caller_session:
            raise ApiError(
                status_code=403,
                code="SESSION_ACCESS_DENIED",
                message="Unauthorized session cannot view or edit this clinical handoff draft.",
            )
        draft = HandoffDraftResponse.model_validate_json(row["draft_json"])
        if payload.patient_alias is not None:
            draft.patient_alias = payload.patient_alias
        if payload.recipient_clinician is not None:
            draft.recipient_clinician = payload.recipient_clinician
        if payload.symptom_history is not None:
            draft.symptom_history = payload.symptom_history
        if payload.screening_results is not None:
            draft.screening_results = payload.screening_results
        if payload.sleep_trends is not None:
            draft.sleep_trends = payload.sleep_trends
        if payload.functional_difficulties is not None:
            draft.functional_difficulties = payload.functional_difficulties
        if payload.notes is not None:
            draft.notes = payload.notes
        if payload.patient_approved is not None:
            draft.patient_approved = payload.patient_approved
        draft.updated_at = _utc_now()

        conn.execute(
            """
            UPDATE handoff_drafts
            SET patient_alias = ?, recipient_clinician = ?, patient_approved = ?,
                draft_json = ?, updated_at = ?
            WHERE draft_id = ?
            """,
            (
                draft.patient_alias,
                draft.recipient_clinician,
                1 if draft.patient_approved else 0,
                draft.model_dump_json(),
                draft.updated_at,
                draft_id,
            ),
        )
        conn.commit()
    return draft


@router.post("/api/handoff", response_model=HandoffResponse, status_code=201)
def create_clinical_handoff(
    payload: HandoffRequest,
    format: str = Query(default="json", pattern="^(json|pdf)$"),
):
    """Generate a patient-approved one-page clinical handoff PDF."""
    with get_connection() as conn:
        draft: HandoffDraftResponse | None = None
        if payload.draft_id:
            drow = conn.execute(
                "SELECT session_id, draft_json FROM handoff_drafts WHERE draft_id = ?",
                (payload.draft_id,),
            ).fetchone()
            if not drow:
                raise ApiError(
                    status_code=404,
                    code="HANDOFF_DRAFT_NOT_FOUND",
                    message=f"Handoff preview draft '{payload.draft_id}' was not found.",
                )
            if drow["session_id"] != payload.session_id:
                raise ApiError(
                    status_code=403,
                    code="SESSION_ACCESS_DENIED",
                    message="Unauthorized session cannot export another session's handoff draft.",
                )
            draft = HandoffDraftResponse.model_validate_json(drow["draft_json"])

        is_approved = payload.patient_approved or (draft.patient_approved if draft else False)
        if not is_approved:
            raise ApiError(
                status_code=403,
                code="CONSENT_REQUIRED",
                message=(
                    "Explicit patient approval (patient_approved=true) is required before "
                    "generating or sharing a clinical handoff PDF."
                ),
            )

        handoff_id = f"hnd_{uuid4().hex[:10]}"
        created_at = _utc_now()
        ctx = _aggregate_handoff_context(conn, payload.session_id)

        symptoms = list(payload.symptom_history) or (
            list(draft.symptom_history) if draft else ctx["symptom_history"]
        )
        screening = dict(payload.screening_results) or (
            dict(draft.screening_results) if draft else ctx["screening_results"]
        )
        sleep_trends = list(payload.sleep_trends) or (
            list(draft.sleep_trends) if draft else ctx["sleep_trends"]
        )
        functional = list(payload.functional_difficulties) or (
            list(draft.functional_difficulties) if draft else ctx["functional_difficulties"]
        )
        patient_alias = (
            draft.patient_alias
            if draft and payload.patient_alias == "Patient (Local Session)"
            else payload.patient_alias
        )
        recipient = (
            draft.recipient_clinician
            if draft and payload.recipient_clinician == "Receiving Mental Health Clinician"
            else payload.recipient_clinician
        )
        notes = payload.notes or (draft.notes if draft else "")
        appt_summary = draft.appointment_status if draft else ctx["appointment_status"]

        pdf_filename = f"{handoff_id}.pdf"
        pdf_path = (HANDOFF_DIR / pdf_filename).resolve()
        page_count = generate_one_page_handoff_pdf(
            pdf_path,
            handoff_id=handoff_id,
            created_at=created_at,
            patient_alias=patient_alias,
            patient_id=payload.patient_id,
            session_id=payload.session_id,
            recipient_clinician=recipient,
            appointment_summary=appt_summary,
            symptom_history=symptoms,
            screening_results=screening,
            sleep_trends=sleep_trends,
            functional_difficulties=functional,
            notes=notes,
        )

        summary = {
            "symptom_history": symptoms,
            "screening_results": screening,
            "sleep_trends": sleep_trends,
            "functional_difficulties": functional,
            "appointment_status": appt_summary,
            "notes": notes,
        }

        conn.execute(
            """
            INSERT INTO handoffs (
                handoff_id, session_id, patient_id, patient_approved,
                page_count, pdf_path, summary_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                handoff_id,
                payload.session_id,
                payload.patient_id,
                1,
                page_count,
                str(pdf_path),
                json.dumps(summary),
                created_at,
            ),
        )
        conn.commit()

    if format == "pdf":
        return FileResponse(
            path=pdf_path,
            media_type="application/pdf",
            filename=pdf_filename,
        )

    return HandoffResponse(
        handoff_id=handoff_id,
        session_id=payload.session_id,
        patient_id=payload.patient_id,
        patient_approved=True,
        page_count=page_count,
        pdf_filename=pdf_filename,
        download_url=f"/api/handoff/{handoff_id}/pdf?session_id={payload.session_id}",
        is_simulated_context=True,
        summary=summary,
        created_at=created_at,
    )


@router.get("/api/handoff/{handoff_id}/pdf")
def download_handoff_pdf(
    handoff_id: str,
    request: Request,
    session_id: str | None = Query(default=None),
) -> FileResponse:
    """Download a previously generated patient-approved one-page clinical handoff PDF."""
    caller_session = session_id or request.headers.get("X-Session-ID")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT session_id, pdf_path, patient_approved FROM handoffs WHERE handoff_id = ?",
            (handoff_id,),
        ).fetchone()
    if not row:
        raise ApiError(
            status_code=404,
            code="HANDOFF_NOT_FOUND",
            message=f"Clinical handoff '{handoff_id}' was not found.",
        )
    if not caller_session or row["session_id"] != caller_session:
        raise ApiError(
            status_code=403,
            code="SESSION_ACCESS_DENIED",
            message="Unauthorized session cannot access this clinical handoff document.",
        )
    if not row["patient_approved"]:
        raise ApiError(
            status_code=403,
            code="CONSENT_REQUIRED",
            message="Patient approval is required to download this clinical handoff.",
        )
    pdf_path = Path(row["pdf_path"])
    if not pdf_path.exists():
        raise ApiError(
            status_code=404,
            code="HANDOFF_PDF_MISSING",
            message="Generated clinical handoff PDF file could not be found on disk.",
        )
    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=pdf_path.name,
    )


app.include_router(router)


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)
