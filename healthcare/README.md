# AURA Healthcare Backend, SafeBridge & Clinical Handoff (`127.0.0.1:8003`)

Owner: **Tarun** (`healthcare/`, branch `feature/healthcare`)
Shared Contract: [`contracts/api-contract.md`](../contracts/api-contract.md)

## Quick Start (Windows PowerShell)

```powershell
# 1. Create virtual environment (one-time)
python -m venv healthcare\.venv
.\healthcare\.venv\Scripts\python.exe -m pip install -r healthcare\requirements.txt

# 2. Run Healthcare Backend on 127.0.0.1:8003
.\healthcare\start-healthcare.ps1

# 3. Run automated tests
.\healthcare\.venv\Scripts\python.exe -m pytest healthcare\tests -v

# 4. Run 10-day SafeBridge demo simulation (fictional patient data)
.\healthcare\.venv\Scripts\python.exe -m healthcare.demo_simulation
```

- **CORS Origins Allowed:** `http://localhost:5173`, `http://127.0.0.1:5173`
- **Error Envelope (all non-2xx):** `{ "error": { "code", "message", "details" }, "request_id", "timestamp" }`
- **Simulated Data Policy:** Provider fees, slots, and appointments carry `is_simulated: true` and are prototype placeholders only.
- **Clinical Safety Policy:** AI `risk_score` / screening scores are advisory only and never used alone to determine urgency or delay care.

---

## Integration Guide for Manish (`8002`) & Ananya (`5173`)

### 1. Health Check
- `GET /health` -> `200 OK`:
  ```json
  {"status":"ok","service":"healthcare","version":"0.1.0","host":"127.0.0.1","port":8003,"timestamp":"2026-12-15T08:00:00Z"}
  ```

### 2. Provider Discovery (Budget & Availability)
- `GET /api/providers?category=government_hospital&max_fee=100&max_wait_days=10&language=en&mode=telehealth`
  - Categories: `government_hospital`, `private_hospital`, `medical_college`, `ngo`

### 3. Simulated Appointment Booking & Worsening Updates
- `POST /api/appointments`
  ```json
  {
    "session_id": "sess_123",
    "patient_id": "pat_01",
    "provider_id": "prov_govt_nimhans",
    "consultation_mode": "telehealth",
    "budget_max_inr": 250,
    "symptoms_summary": "Sleep disruption and anxiety",
    "difficulty_trend": "stable"
  }
  ```
- `GET /api/appointments?session_id=sess_123`
- `PATCH /api/appointments/{appointment_id}` — updating `difficulty_trend: "worsening"` adapts the linked SafeBridge plan and returns `alternative_affordable_care` + verified helplines.

### 4. SafeBridge Adaptive Plan & Next Conversational Context (For Manish `8002`)
SafeBridge handles waiting-period scheduling, reminder times, and conversational task state **without** patient-facing checkboxes (`patient_facing_checkboxes: false`) and without duplicating the AI Engine's dialogue generation.

- `POST /api/safebridge/plan`
  ```json
  {"session_id": "sess_123", "waiting_days": 10, "difficulty_trend": "stable", "primary_concerns": ["insomnia"]}
  ```
- `POST /api/safebridge/plan/{plan_id}/adapt` — dynamically re-paces remaining activities when mood, sleep, functional difficulty, or wait days change.
- `GET /api/safebridge/next?session_id=sess_123&current_day=3&local_time=21:30&is_session_resume=true`
  - Returns:
    - `next_activity`: `{ activity_id, day_index, phase, activity_type, title, conversational_prompt, reminder_time, state }`
    - `conversation_prompt` & `reminder_time`
    - `pending_reminders` (daily check-ins, bedtime routines, appointment reminders)
    - `session_break_context` (`resuming_after_break`, `last_activity_outcome`, `skip_guilt_policy`)
    - `patient_context` (mood/sleep/difficulty averages, simulated appointment metadata)
    - `reassessed_care_options` & `helpline_resources` (populated immediately if worsening)
- `PATCH /api/safebridge/activities/{activity_id}/state`
  ```json
  {"state": "rescheduled", "rescheduled_to": "22:00", "patient_feedback": "Better after dinner", "session_break": false}
  ```
  - Valid states: `proposed`, `accepted`, `completed`, `declined`, `skipped`, `rescheduled`

### 5. Multi-Factor SafeBridge Urgency & Official Helplines
- `POST /safebridge/assess` (alias: `POST /api/safebridge/assess`)
  ```json
  {"session_id": "sess_123", "text": "Feeling hopeless", "risk_score": 0.72, "language": "en", "functional_difficulty": 8, "difficulty_trend": "worsening"}
  ```
- `GET /api/escalation/resources` — returns verified Government of India resources:
  - **Tele-MANAS:** `14416` / `1800-891-4416` (24/7 MoHFW, `https://telemanas.mohfw.gov.in/`)
  - **Emergency Services:** `112` / `108` (`https://112.gov.in/`)

### 6. Daily Wellbeing Check-Ins
- `POST /healthcare/checkin` (alias: `POST /api/checkins`)
  ```json
  {"session_id": "sess_123", "mood_score": 5, "sleep_hours": 5.5, "sleep_quality": 2, "functional_difficulty": 6, "difficulty_trend": "stable", "symptom_notes": "Restless night", "language": "en"}
  ```
  - Automatically adapts the session's SafeBridge plan and reassesses care options if difficulties worsen.
- `GET /healthcare/checkins?session_id=sess_123`

### 7. Patient-Approved One-Page Clinical Handoff PDF (For Ananya `5173`)
1. **Preview:** `POST /api/handoff/preview` with `{ "session_id": "sess_123", "patient_alias": "..." }` -> returns `draft_id` and editable clinical fields (`patient_approved: false`).
2. **Correct & Approve:** `PATCH /api/handoff/preview/{draft_id}` with `{ "session_id": "sess_123", ... , "patient_approved": true }` -> enforces matching `session_id`; patient edits any field (`symptom_history`, `screening_results`, `sleep_trends`, `functional_difficulties`, `notes`).
3. **Generate PDF:** `POST /api/handoff` with `{ "session_id": "sess_123", "draft_id": "..." }` (refuses with `403 CONSENT_REQUIRED` unless approved, or `403 SESSION_ACCESS_DENIED` on session mismatch) -> returns `page_count: 1` and `download_url: "/api/handoff/{handoff_id}/pdf?session_id=sess_123"`.
4. **Download PDF:** `GET /api/handoff/{handoff_id}/pdf?session_id=sess_123` (or `X-Session-ID: sess_123`) -> `application/pdf` (strictly 1 A4 page; unauthorized or missing sessions receive `403 SESSION_ACCESS_DENIED`).
