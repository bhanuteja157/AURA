# AURA Shared API Contract (`v0.1.0`)

This document defines the service ports, security boundaries, shared health check schema, and initial cross-service integration contracts for AURA.

> **Architecture Update (Unified Single Server):** AURA now runs as **one unified FastAPI application on `http://127.0.0.1:8000`** (`main.py`), mounting module `APIRouter`s under relative paths (`/api/desktop/*`, `/api/ai/*`, `/api/healthcare/*`), serving the React production build (`frontend/dist/`) at `/`, and routing cross-module calls internally in Python.

---

## 1. Unified Module Registry (`http://127.0.0.1:8000`)

| Module | Owner | Path Prefix | Integration Method |
| --- | --- | --- | --- |
| Unified Core | Bhanu | `/`, `/health`, `/api/system/modules` | `main.py` (`127.0.0.1:8000` loopback only) |
| Desktop Agent | Bhanu | `/api/desktop/*` | `desktop_agent.router.create_desktop_router` (`APIRouter`) |
| AI Engine | Manish | `/api/ai/*` | Auto-discovered `router` / `app` + `bind_desktop_engine(engine)` |
| Healthcare Backend & SafeBridge | Tarun | `/api/healthcare/*` | Auto-discovered `router` / `app` + `init_db()` + `handle_desktop_activity` |
| Frontend & Voice UI | Ananya | `/` (`frontend/dist/`) | Built static files served by FastAPI (`StaticFiles` + SPA fallback) |

---

## 2. Security, Binding & Privacy Rules

1. **Loopback Binding:** The unified server must bind strictly to `127.0.0.1:8000` (never `0.0.0.0`) so desktop control cannot be accessed from external network interfaces.
2. **Restricted CORS & Same-Origin Static UI:** Frontend static files are served from `http://127.0.0.1:8000/` using relative `/api/...` paths. CORS is restricted strictly to local origins (`http://127.0.0.1:8000`, `http://localhost:8000`, and optional local Vite dev origins `http://localhost:5173`, `http://127.0.0.1:5173`).
3. **No Sensitive Data in Git:** API keys, `.env` files, virtual environments, desktop screenshots, audio recordings, and patient data (PHI/PII) must remain local and excluded by `.gitignore`.
4. **Safe Automation Gate:** Any state-changing desktop action triggered from AI Engine or Frontend must carry an explicit `session_id` and `requires_confirmation` flag.

---

## 3. Standard Health Check (`GET /health`)

Every backend service (`8001`, `8002`, `8003`) exposes `GET /health` for startup checks and integration monitoring.

### Response (`200 OK`, `application/json`)

```json
{
  "status": "ok",
  "service": "desktop_agent",
  "version": "0.1.0",
  "host": "127.0.0.1",
  "port": 8001,
  "timestamp": "2026-12-15T06:00:00Z"
}
```

| Field | Type | Description |
| --- | --- | --- |
| `status` | `string` | `"ok"` when healthy, `"degraded"` if a sub-dependency is unavailable |
| `service` | `string` | One of `"desktop_agent"`, `"ai_engine"`, `"healthcare"` |
| `version` | `string` | Semantic version of the service |
| `host` | `string` | Bound host address |
| `port` | `integer` | Bound TCP port |
| `timestamp` | `string` | ISO-8601 UTC timestamp |

---

## 4. Standard Error Envelope

All non-2xx API responses across services should follow:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable description of the error",
    "details": {}
  },
  "request_id": "req_01J...",
  "timestamp": "2026-12-15T06:00:00Z"
}
```

---

## 5. Service Interface Contracts (Integration Draft)

### 5.1 Desktop Agent (`/api/desktop/*` on `http://127.0.0.1:8000` — Bhanu)

> Full integration schemas, AI Engine tool definitions, SafeBridge escalation contracts, and Frontend JavaScript examples are documented in [contracts/desktop-integration.md](desktop-integration.md).

All endpoints below are mounted on `http://127.0.0.1:8000` (preserving compatibility if `desktop_agent.main:app` is also tested directly).

- `GET /health` — Service health verification (**implemented**; schema in Section 3).
- `GET /api/desktop/actions` — Returns supported action catalog, approved apps (`calculator`, `notepad`, `explorer`, `chrome`, `vscode`), approved websites, user-approved folders, workspace directory, supported document formats (`.txt`, `.md`, `.csv`, `.json`, `.py`, `.pdf`, `.docx`), token TTL (`120s`), and max sequential actions (`10`).
- `POST /api/desktop/propose` — Validates one or more structured actions against safety allowlists, generates a human-readable proposal, and issues a single-use 120-second `approval_token`.
  - Supported request shapes (use **one** of `actions`, `action`, or flat `action_type`):
    ```json
    {
      "session_id": "sess_123",
      "source": "ai_engine",
      "goal": "Prepare study environment",
      "actions": [
        { "action_type": "open_app", "target": "notepad", "params": {}, "delay_seconds": 0.0 },
        { "action_type": "open_website", "target": "https://khanacademy.org" }
      ],
      "requires_confirmation": true
    }
    ```
    Flat single-action shorthand (compatible with initial contract):
    ```json
    {
      "session_id": "sess_123",
      "action_type": "open_app",
      "target": "notepad",
      "params": {},
      "requires_confirmation": true
    }
    ```
  - Optional parameters: `source` (`"ai_engine" | "frontend" | "user" | "system"`), `goal`, `delay_seconds` (`0.0..10.0` per step), `params` (action-specific, e.g., `path`, `hwnd`, `label`, `include_hidden`, `limit`, `max_chars`, `content`, `tags`, `subjects`, `focus_minutes`, `break_minutes`, `course`, `due_date`, `tasks`, `overwrite`, `open_in_notepad`).
  - Response (`200 OK`):
    ```json
    {
      "proposal_id": "prop_a1b2c3d4e5f6a7b8",
      "approval_token": "aura_tok_...",
      "session_id": "sess_123",
      "source": "ai_engine",
      "status": "pending_approval",
      "requires_approval": true,
      "risk_level": "medium",
      "human_summary": "Prepare study environment — Execute 2 sequential actions: 1) Open Notepad; 2) Open approved website https://khanacademy.org",
      "steps": [],
      "expires_in_seconds": 120,
      "created_at": "2026-12-15T06:00:00Z",
      "expires_at": "2026-12-15T06:02:00Z"
    }
    ```
- `POST /api/desktop/confirm` — Consumes a single-use `approval_token` and either denies (`approved: false`) or sequentially executes (`approved: true`) the proposed actions.
  - Request:
    ```json
    {
      "approval_token": "aura_tok_...",
      "approved": true,
      "proposal_id": "prop_a1b2c3d4e5f6a7b8",
      "reason": "Optional patient/user note when approving or denying"
    }
    ```
    (`proposal_id` and `reason` are optional.)
  - Response (`200 OK`):
    ```json
    {
      "proposal_id": "prop_a1b2c3d4e5f6a7b8",
      "session_id": "sess_123",
      "status": "completed",
      "executed": true,
      "human_summary": "...",
      "results": [
        {
          "step_index": 1,
          "action_type": "open_app",
          "status": "completed",
          "message": "Opened Notepad",
          "data": { "app": "notepad", "pid": 12345 }
        }
      ],
      "started_at": "2026-12-15T06:00:05Z",
      "completed_at": "2026-12-15T06:00:06Z"
    }
    ```
  - Error status codes: `403 APPROVAL_TOKEN_EXPIRED` (past 120s), `404 INVALID_APPROVAL_TOKEN`, `409 TOKEN_ALREADY_USED`, `409 PROPOSAL_CANCELLED`, `400 PROPOSAL_MISMATCH`.
- `GET /api/desktop/status` — Returns live execution state (`idle` | `running` | `stopping`), `active_task_id`, `pending_proposals_count`, active foreground window metadata, `psutil` system CPU/memory metrics, and recent action history.
- `POST /api/desktop/stop` — Immediately cancels any running sequential automation between/during steps and invalidates all pending unconsumed proposals.
  - Response (`200 OK`):
    ```json
    {
      "status": "stopped",
      "cancelled_active_task": false,
      "active_task_id": null,
      "cancelled_pending_proposals": 1,
      "message": "No active automation task running; pending proposals cleared.",
      "voice_prompt": "Everything is stopped and pending requests have been cleared.",
      "timestamp": "2026-12-15T06:00:10Z"
    }
    ```

#### 5.1.1 Digital De-Escalation Actions (via `propose` / `tasks/propose`)

Added `ActionType` values (preserve existing 13 actions unchanged):
- `calm_minimize` — Minimize distracting windows (`SW_MINIMIZE` only, never closes unsaved work). Optional `params`: `hwnds`, `keep_apps`, `distracting_keywords`.
- `calm_restore` — Restore windows previously minimized by Calm Workspace Mode. Optional `params`: `hwnds`.
- `cognitive_offload` — Read approved assignment folder/documents non-destructively (originals untouched), extract pending work & deadlines, break tasks into **15-minute activities**, and create a study plan, schedule, and note in `~/Documents/AURA/`. Optional `params`: `files`, `title`, `course`, `due_date`, `open_in_notepad`.
- `night_winddown` — Apply reversible Night Wind-Down (dim brightness via WMI where supported + minimize distracting windows). Optional `params`: `target_brightness` (`10..100`, default `30`), `minimize_distractions` (`bool`), `hwnds`, `keep_apps`.
- `revert_night_winddown` — Restore original brightness (if changed) and previously minimized windows.

#### 5.1.2 Calm Workspace, Night Wind-Down & Session Timer Endpoints (Additive)

- `GET /api/desktop/calm/analyze` — Read-only scan returning `distracting_count`, `distracting_windows`, `previously_minimized_count`, `unsaved_work_preserved: true`, `suggestion`, `voice_prompt`, and optional `recommended_action`. Optional query params: `keep_apps`, `distracting_keywords`.
- `GET /api/desktop/winddown/check` — Detects local system time (`is_night_time`), display brightness capability (`brightness_supported`, `current_brightness`), `bedtime_recommendations`, and distracting windows. Optional query params: `night_start_hour` (`0..23`, default `21`), `night_end_hour` (`0..23`, default `5`).
- `GET /api/desktop/session` — Returns active focus duration, `recommend_break_after_minutes` (`30..45`), `break_recommended`, `break_remaining_seconds`, `conversation_paused`, `awaiting_patient_response`, `audible_reminder_played`, `reminder_count`, `reminder_suppressed_no_response`, `voice_prompt`, `display_text`, and `recent_events`.
- `POST /api/desktop/session/start` — Body: `{ "session_id": "sess_123", "recommend_break_after_minutes": 35, "break_duration_minutes": 5 }` (all optional with defaults).
- `POST /api/desktop/session/timer` — Body: `{ "action": "start_break" | "pause" | "resume" | "cancel", "duration_seconds": 300 }` (`duration_seconds` optional).
- `POST /api/desktop/session/respond` — Required after a break ends before conversation resumes: `{ "action": "resume_conversation" | "start_break" | "acknowledge", "response_text": "Ready to continue" }`.

#### 5.1.3 Conversational Task Mode & Frontend Events (Additive)

- `POST /api/desktop/tasks/propose` — Accepts AI engine or frontend proposals (`actions`, `action`, or flat `action_type` + optional `goal`, `source`, `session_id`), creating a task in state `proposed` with a single-use 120s `approval_token`, `voice_prompt`, `display_text`, and `progress`.
- `GET /api/desktop/tasks` — Lists recent tasks (`limit` query param `1..100`).
- `GET /api/desktop/tasks/{task_id}` — Returns full task state across the 7 lifecycle states: `proposed`, `approved`, `running`, `paused`, `completed`, `declined`, `cancelled`.
- `POST /api/desktop/tasks/{task_id}/respond` — Accepts natural conversational replies (`utterance`: `"yes, go ahead"`, `"no"`, `"pause"`, `"resume"`, `"cancel"`) or explicit `decision` (`"approve" | "decline" | "pause" | "resume" | "cancel"`), optional `approval_token`, and `reason` (no checkboxes required).
- `POST /api/desktop/tasks/{task_id}/append` — Dynamically appends validated `actions` to a `proposed`, `approved`, or `paused` task; issues a fresh 120s `approval_token` and requires explicit approval before running new steps.
- `GET /api/desktop/events` — Returns chronological `EventRecord` items (`event_id`, `event_type`, `category`, `message`, `voice_text`, `task_id`, `session_id`, `data`, `timestamp`) for Ananya's frontend (optional query params: `limit`, `category`).
  - **Timer events** (`category: "session_timer"`): `session_started`, `break_recommended`, `break_started`, `break_paused`, `break_resumed`, `break_cancelled`, `session_paused`, `session_resumed`, `session_cancelled`, `break_ended_audible` (emitted once when break ends; suppressed if no patient response), `conversation_resumed`.
  - **Task lifecycle events** (`category: "task_lifecycle"`): `task_proposed`, `task_approved`, `task_running`, `task_step_completed`, `task_paused`, `task_steps_appended`, `task_completed`, `task_declined`, `task_cancelled`, `automation_stopped`.
  - **De-escalation events** (`category: "calm_workspace" | "night_winddown" | "cognitive_offloading"`): `calm_minimized`, `calm_restored`, `winddown_applied`, `winddown_reverted`, `cognitive_offload_completed`.

### 5.2 AI Engine (`/api/ai/*` — Manish)

- Auto-mounted by root `main.py` when `ai_engine/` contains `router` (`APIRouter`) or `app` (`FastAPI`).
- Internal Python hook: expose `bind_desktop_engine(engine, task_manager)` in `ai_engine/main.py` to propose desktop tasks directly in Python without HTTP port calls.
- `POST /api/ai/respond` *(integration contract)* — Processes user message/transcript, evaluates emotional/mentoring context, and proposes optional desktop or healthcare actions.
  - Request:
    ```json
    {
      "session_id": "sess_123",
      "user_text": "I feel overwhelmed with tasks today.",
      "language": "en",
      "context": {}
    }
    ```
  - Response (`200 OK`):
    ```json
    {
      "reply_text": "Let's take one small step together.",
      "language": "en",
      "intent": "mentoring_support",
      "risk_level": "low",
      "suggested_actions": []
    }
    ```

### 5.3 Healthcare Backend & SafeBridge (`/api/healthcare/*` — Tarun)

- Auto-mounted by root `main.py` when `healthcare/` contains `router` (`APIRouter`) or `app` (`FastAPI`).
- Startup DB & internal hooks: expose `init_db()` / `check_db_health()` for FastAPI `lifespan`, and `handle_desktop_activity(snapshot)` to receive PHI-free desktop activity directly in Python.
- `POST /api/healthcare/safebridge/assess` *(integration contract)* — Evaluates distress/crisis signals and returns SafeBridge intervention guidance.
  - Request:
    ```json
    {
      "session_id": "sess_123",
      "text": "User utterance or summarized risk signal",
      "risk_score": 0.2,
      "language": "en"
    }
    ```
  - Response (`200 OK`):
    ```json
    {
      "escalate": false,
      "severity": "low",
      "guidance": "Continue supportive check-in.",
      "helpline_resources": []
    }
    ```
- `POST /api/healthcare/checkin` *(integration contract)* — Stores local mood/wellness check-in metadata (PHI stays local and excluded from Git).

### 5.4 Frontend & Multilingual Voice (`/` served from `frontend/dist/` — Ananya)

- Built into `frontend/dist/` and served at `http://127.0.0.1:8000/` by the same Uvicorn process.
- Uses **relative API paths** (`/api/desktop/*`, `/api/ai/*`, `/api/healthcare/*`, `/api/system/modules`, `/health`) with no hardcoded localhost service ports.
- Sends BCP-47 language tags (`en`, `hi`, etc.) and `session_id` consistently across requests.
