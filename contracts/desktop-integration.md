# AURA Unified Integration Guide (`http://127.0.0.1:8000`)

This integration contract is the single reference for integrating **Manish's AI Engine (`ai_engine/`)**, **Tarun's Healthcare & SafeBridge (`healthcare/`)**, **Ananya's Frontend (`frontend/`)**, and **Bhanu's Desktop Agent (`desktop_agent/`)** inside **ONE unified FastAPI server on `http://127.0.0.1:8000`**.

---

## 1. Unified Architecture, Security & Consent Rules

| Module | Owner | Unified Mount / Path | Integration Mechanism |
| --- | --- | --- | --- |
| Unified Core | Bhanu | `/`, `/health`, `/api/system/modules` | Root `main.py` (`127.0.0.1:8000` loopback only) |
| Desktop Agent | Bhanu | `/api/desktop/*` | Mounted `APIRouter` (`desktop_agent.router`) |
| AI Engine | Manish | `/api/ai/*` | Auto-discovered `APIRouter` + `bind_desktop_engine(engine, task_manager)` |
| Healthcare & SafeBridge | Tarun | `/api/healthcare/*` | Auto-discovered `APIRouter` + `init_db()` + `handle_desktop_activity` |
| Frontend & Voice UI | Ananya | `/` (`frontend/dist/`) | Static production files served by FastAPI + relative `/api/*` paths |

### Security & Consent Guarantees
- **Loopback-only binding:** The unified server binds strictly to `127.0.0.1:8000` (`0.0.0.0` is overridden to `127.0.0.1`).
- **Same-Origin Static UI & Strict CORS:** Because the React production bundle is served from `http://127.0.0.1:8000/`, frontend API calls use **relative paths** (`/api/desktop/...`) without cross-port requests. CORS remains restricted to local origins (`http://127.0.0.1:8000`, `http://localhost:8000`, and optional Vite dev origins `http://localhost:5173`, `http://127.0.0.1:5173`).
- **Explicit consent:** No action executes on `/propose` or `/tasks/propose`. Execution requires explicit user approval via `/confirm` or `/tasks/{task_id}/respond`.
- **Single-use 120s tokens (`approval_token` vs `approval_id`):**
  - Every proposal returns both `approval_id` (equal to `proposal_id`, e.g. `"prop_a1b2c3d4e5f6a7b8"`) and `approval_token` (`"aura_tok_..."`).
  - Pass `approval_token` when confirming (`POST /api/desktop/confirm` or `POST /api/desktop/tasks/{task_id}/respond`). You may also pass `approval_id` or `proposal_id` for strict cross-checking (`400 PROPOSAL_MISMATCH` if mismatched; `400 MISSING_APPROVAL_TOKEN` if token omitted).
  - Tokens expire after **120 seconds** (`403 APPROVAL_TOKEN_EXPIRED`) and are atomically single-use (`409 TOKEN_ALREADY_USED` on replay or concurrent double-click).
- **Duplicate Execution Prevention:** Supply an optional `idempotency_key` on `/propose` or `/tasks/propose`. Retrying while pending returns the same proposal; retrying after execution returns `409 DUPLICATE_EXECUTION_PREVENTED`.

---

## 2. Complete Endpoint & Action Directory

### 2.1 Core, System & Integration Endpoints
- `GET /health` — Unified server health, host/port (`127.0.0.1:8000`), module availability, and database status
- `GET /api/system/modules` — Detailed compatibility report for `desktop_agent`, `ai_engine`, `healthcare`, `frontend`, and `database`
- `GET /api/desktop/actions` — Action catalog (`18` actions), approved apps/websites/folders, TTL (`120s`)
- `GET /api/desktop/tools` — JSON Schema tool definitions using relative paths (`/api/desktop/*`, `/api/ai`, `/api/healthcare`)
- `POST /api/desktop/propose` — Validate action(s) and issue `approval_id` + single-use `approval_token`
- `POST /api/desktop/confirm` — Consume `approval_token` to deny (`approved: false`) or run (`approved: true`)
- `GET /api/desktop/status` — Live state, active window, `psutil` stats, session, escalation, history, events
- `POST /api/desktop/stop` — Emergency stop (aborts active task + clears pending proposals)

### 2.2 Digital De-Escalation, Timers & Conversational Tasks
- `GET /api/desktop/calm/analyze` — Identify distracting windows safely (unsaved work preserved)
- `GET /api/desktop/winddown/check` — Check local time, bedtime guidance, and WMI brightness support
- `GET /api/desktop/session` — Focus elapsed time, `30–45` min break advice, break timer, anti-spam reminder flags
- `POST /api/desktop/session/start` — Start focus timer (`recommend_break_after_minutes`: `30..45`, `break_duration_minutes`: `5`)
- `POST /api/desktop/session/timer` — Control timers: `start_break`, `pause`, `resume`, `cancel`
- `POST /api/desktop/session/respond` — Explicit patient response required after break ends to resume conversation
- `POST /api/desktop/tasks/propose` — Create conversational task (`proposed`) for AI engine / frontend
- `GET /api/desktop/tasks` & `GET /api/desktop/tasks/{task_id}` — List/inspect task across 7 states (`proposed`, `approved`, `running`, `paused`, `completed`, `declined`, `cancelled`)
- `POST /api/desktop/tasks/{task_id}/respond` — Approve, decline, pause, resume, or cancel via natural `utterance` or `decision` (no checkboxes)
- `POST /api/desktop/tasks/{task_id}/append` — Dynamically append validated steps (requires fresh approval)
- `GET /api/desktop/events` — Poll voice prompts & task/timer/SafeBridge events

### 2.3 SafeBridge & Healthcare Endpoints (In-Process / `/api/healthcare` integration)
- `GET /api/desktop/safebridge/activity` — Return PHI-free wellness/activity snapshot (`?push=true` calls `healthcare` handler in-process when mounted)
- `POST /api/desktop/safebridge/reminder` — Surface PHI-free appointment reminder + voice event
- `POST /api/desktop/safebridge/escalate` — Urgent human-care escalation interrupting nonessential desktop tasks & pausing timers
- `POST /api/desktop/safebridge/resolve` — Clear active escalation lock when safe to resume

### 2.4 Exact Action Names (`ActionType`)
1. Application Control: `open_app` (`calculator`, `notepad`, `explorer`, `chrome`, `vscode`), `open_website`, `list_running_apps`, `switch_window`, `minimize_window`, `restore_window`
2. Desktop Intelligence: `capture_screenshot`, `get_active_window`, `inspect_folder`, `read_document`, `create_note`, `create_study_schedule`, `create_assignment_plan`
3. Digital De-Escalation: `calm_minimize`, `calm_restore`, `cognitive_offload`, `night_winddown`, `revert_night_winddown`

---

## 3. Manish (`ai_engine/`) Integration

### Discover Tool Schemas or Call In-Process
Inside the unified server (`main.py`), if `ai_engine/main.py` defines `bind_desktop_engine(engine, task_manager)`, `main.py` passes the live Python `DesktopAutomationEngine` and `ConversationalTaskManager` directly at startup so `ai_engine` can invoke `task_manager.propose_task(...)` in Python without HTTP port calls.

Over relative HTTP (`GET /api/desktop/tools`):
```json
{
  "service": "desktop_agent",
  "version": "0.1.0",
  "base_url": "",
  "ai_engine_url": "/api/ai",
  "healthcare_url": "/api/healthcare",
  "tools": [
    {
      "name": "desktop_cognitive_offload",
      "action_type": "cognitive_offload",
      "category": "digital_deescalation",
      "risk_level": "high",
      "requires_approval": true,
      "description": "Analyze approved assignment documents read-only and create 15-minute study plans, schedules, and notes.",
      "parameters": {
        "type": "object",
        "properties": {
          "target": { "type": "string" },
          "params": { "type": "object" },
          "delay_seconds": { "type": "number" }
        }
      }
    }
  ]
}
```

### Propose a Multi-Step AI Plan (`POST /api/desktop/tasks/propose`)
**Request:**
```json
{
  "session_id": "sess_manish_01",
  "source": "ai_engine",
  "goal": "Help student focus calmly on CS assignment",
  "idempotency_key": "ai-req-9842",
  "actions": [
    { "action_type": "calm_minimize", "params": {} },
    { "action_type": "cognitive_offload", "target": "documents", "params": { "course": "CS202" } }
  ]
}
```

**Response (`200 OK`):**
```json
{
  "task_id": "task_3f8c1a2b9012",
  "proposal_id": "prop_4e1a9d0b7c221100",
  "approval_id": "prop_4e1a9d0b7c221100",
  "approval_token": "aura_tok_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
  "session_id": "sess_manish_01",
  "source": "ai_engine",
  "state": "proposed",
  "requires_approval": true,
  "risk_level": "high",
  "human_summary": "Help student focus calmly on CS assignment — Execute 2 sequential actions: 1) Minimize distracting windows for Calm Workspace Mode (unsaved work stays safe); 2) Analyze 'Documents' read-only (without modifying originals) and build a 15-minute study plan",
  "voice_prompt": "I have a plan ready: ... Say yes to go ahead, or no to skip.",
  "display_text": "Proposed (2 step(s)): ...",
  "progress": {
    "current_step": 0,
    "total_steps": 2,
    "completed_steps": 0,
    "percent": 0,
    "current_action_label": null
  },
  "steps": [],
  "results": [],
  "expires_in_seconds": 120,
  "created_at": "2026-12-15T07:00:00Z",
  "updated_at": "2026-12-15T07:00:00Z",
  "expires_at": "2026-12-15T07:02:00Z"
}
```

---

## 4. Ananya (`frontend/`) Integration — Relative API Paths

### JavaScript API Integration Examples (ES Module `fetch`)
Because `frontend/dist/` is served from the same `http://127.0.0.1:8000` FastAPI process, use empty/relative API base paths:
```javascript
const DESKTOP_API = ""; // Relative to http://127.0.0.1:8000

// 1. Conversational task approval/decline/pause/resume (NO checkboxes required)
export async function respondToTaskByVoice(taskId, utterance, approvalToken = null, approvalId = null) {
  const res = await fetch(`${DESKTOP_API}/api/desktop/tasks/${taskId}/respond`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      utterance, // e.g. "yes, go ahead", "no thanks", "pause", "resume", "cancel"
      approval_token: approvalToken,
      approval_id: approvalId,
    }),
  });
  return res.json();
}

// 2. Direct propose + confirm with compatibility check
export async function proposeAndConfirm(actionType, target, approved) {
  const propRes = await fetch(`${DESKTOP_API}/api/desktop/propose`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: "frontend_session",
      source: "frontend",
      action_type: actionType,
      target,
    }),
  });
  const proposal = await propRes.json();

  const confRes = await fetch(`${DESKTOP_API}/api/desktop/confirm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      approval_token: proposal.approval_token,
      approval_id: proposal.approval_id,
      approved,
    }),
  });
  return confRes.json();
}

// 3. Break timer lifecycle & resuming conversation after break end
export async function controlBreakTimer(action, durationSeconds = 300) {
  const res = await fetch(`${DESKTOP_API}/api/desktop/session/timer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, duration_seconds: durationSeconds }),
  });
  return res.json();
}

export async function resumeAfterBreak(patientReplyText) {
  const res = await fetch(`${DESKTOP_API}/api/desktop/session/respond`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      action: "resume_conversation",
      response_text: patientReplyText,
    }),
  });
  return res.json();
}

// 4. Voice event polling for Web Speech API (TTS)
const seenEventIds = new Set();
export async function pollVoiceEvents(onSpeak) {
  const res = await fetch(`${DESKTOP_API}/api/desktop/events?limit=20`);
  const { events } = await res.json();
  for (const evt of [...events].reverse()) {
    if (seenEventIds.has(evt.event_id)) continue;
    seenEventIds.add(evt.event_id);
    if (evt.voice_text) {
      onSpeak(evt.voice_text, evt);
    }
  }
}
```

### Event Types Emitted on `GET /api/desktop/events`
| Category | Event Types | Frontend Action |
| --- | --- | --- |
| `task_lifecycle` | `task_proposed`, `task_approved`, `task_running`, `task_step_completed`, `task_paused`, `task_steps_appended`, `task_completed`, `task_declined`, `task_cancelled`, `automation_stopped` | Speak `voice_text`, update conversational progress |
| `session_timer` | `session_started`, `break_recommended`, `break_started`, `break_paused`, `break_resumed`, `break_cancelled`, `session_paused`, `session_resumed`, `session_cancelled`, `break_ended_audible`, `conversation_resumed`, `session_paused_for_escalation` | Show countdown; pause conversation on `break_ended_audible` until patient responds |
| `calm_workspace` / `night_winddown` / `cognitive_offloading` | `calm_minimized`, `calm_restored`, `winddown_applied`, `winddown_reverted`, `cognitive_offload_completed` | Confirm reversible workspace changes |
| `safebridge` | `appointment_reminder`, `urgent_care_escalation`, `escalation_resolved` | Surface reminder or display helpline support immediately |

---

## 5. Tarun (`healthcare/` & SafeBridge) Integration

### 5.1 Sanitized Activity Bridge (`GET /api/desktop/safebridge/activity`)
Returns PHI-free wellness metrics (`phi_included: false`): session focus/break adherence, Calm Workspace status, Night Wind-Down status, active reminders, and recent task status counts. When `healthcare` defines `handle_desktop_activity(snapshot)`, passing `?push=true` calls it directly in Python inside the unified process (`mode: "internal_python"`).

### 5.2 Appointment Reminder (`POST /api/desktop/safebridge/reminder`)
**Request:**
```json
{
  "session_id": "sess_tarun_01",
  "source": "healthcare",
  "title": "Counseling Check-In",
  "appointment_time": "4:00 PM",
  "minutes_until": 15,
  "provider_label": "Dr. Rao",
  "audible": true
}
```
**Response (`200 OK`):**
```json
{
  "reminder_id": "rem_a1b2c3d4e5f6",
  "title": "Counseling Check-In",
  "appointment_time": "4:00 PM",
  "minutes_until": 15,
  "provider_label": "Dr. Rao",
  "audible_played": true,
  "voice_prompt": "Gentle reminder: you have Counseling Check-In with Dr. Rao coming up in 15 minutes (4:00 PM).",
  "display_text": "Appointment reminder: Counseling Check-In with Dr. Rao in 15 minutes (4:00 PM).",
  "timestamp": "2026-12-15T07:05:00Z"
}
```

### 5.3 Urgent Human-Care Escalation (`POST /api/desktop/safebridge/escalate`)
Immediately interrupts running nonessential desktop tasks, cancels pending approval tokens/tasks, freezes focus/break timers, emits `urgent_care_escalation`, and locks nonessential automation (`409 ESCALATION_ACTIVE`) while still permitting approved helpline links (`988lifeline.org`, `nimhans.ac.in`, `who.int`) and workspace restoration (`calm_restore`, `revert_night_winddown`) with patient consent.

**Request:**
```json
{
  "session_id": "sess_tarun_01",
  "source": "safebridge",
  "severity": "crisis",
  "reason": "High distress detected during SafeBridge screening",
  "pause_timers": true,
  "minimize_distractions": false
}
```
**Response (`200 OK`):**
```json
{
  "status": "escalated",
  "escalation_active": true,
  "severity": "crisis",
  "reason": "High distress detected during SafeBridge screening",
  "interrupted_task_id": "task_3f8c1a2b9012",
  "cancelled_pending_proposals": 1,
  "timers_paused": true,
  "helpline_info": "If you need immediate support, reach out to a trusted person or call 988 (US) / 14416 (Tele-MANAS India).",
  "voice_prompt": "I've paused your desktop tasks and timers right away so we can focus on your safety. ...",
  "display_text": "Urgent human-care escalation active (crisis): High distress detected during SafeBridge screening",
  "timestamp": "2026-12-15T07:06:00Z"
}
```
Clear escalation when safe via `POST /api/desktop/safebridge/resolve`:
```json
{ "session_id": "sess_tarun_01", "resolved_by": "safebridge", "note": "Human counselor connected" }
```

---

## 6. Standard Error Envelope
All errors return:
```json
{
  "error": {
    "code": "ESCALATION_ACTIVE",
    "message": "Urgent human-care escalation is active. Nonessential desktop activities are paused until escalation is resolved.",
    "details": {}
  },
  "request_id": "req_a1b2c3d4e5f6",
  "timestamp": "2026-12-15T07:06:01Z"
}
```

Common error codes: `VALIDATION_ERROR` (`422`), `MISSING_APPROVAL_TOKEN` (`400`), `PROPOSAL_MISMATCH` (`400`), `INVALID_APPROVAL_TOKEN` (`404`), `APPROVAL_TOKEN_EXPIRED` (`403`), `TOKEN_ALREADY_USED` (`409`), `DUPLICATE_EXECUTION_PREVENTED` (`409`), `ESCALATION_ACTIVE` (`409`), `UNAPPROVED_APPLICATION` (`403`), `UNAPPROVED_WEBSITE` (`403`), `SENSITIVE_PATH_BLOCKED` (`403`).
