# AURA 2.0 — Agentic Intelligence & Extended Automation API Contract

**Base URL:** `http://127.0.0.1:8000` (unified loopback-only FastAPI server)  
**Interactive Swagger / OpenAPI UI:** `http://127.0.0.1:8000/docs` (`GET /openapi.json`)  
**Backward Compatibility:** All original endpoints (`/health`, `/api/system/modules`, `/api/ai/*`, `/api/desktop/actions`, `/api/desktop/tools`, `/api/desktop/propose`, `/api/desktop/confirm`, `/api/providers`, `/api/appointments`, `/api/safebridge/*`, `/api/handoff`) and all **18 core desktop catalog actions** remain completely unchanged.

---

## 1. Safety & Privacy Guarantees

1. **Controlled Execution Cycle:** Every multi-step command follows `Understand -> Plan -> Propose -> Obtain Approval -> Execute -> Verify -> Report`.
2. **Single-Use Approval Tokens & Session Ownership:** `POST /api/agent/approve`, `reject`, `pause`, `resume`, `cancel` validate both `session_id` ownership and `approval_token` (`403` on mismatch/missing token).
3. **Human Safety Priority:** Explicit crisis or self-harm expressions immediately suspend productivity automation (`status: "escalated_for_safety"`), emit `waiting_for_user` to the avatar bus, and prioritize **Tele-MANAS (`14416`)** and **Emergency (`112`)**.
4. **Consent-Gated Screen Awareness:** `POST /api/desktop/screen/analyze` requires `explicit_consent: true` (`403 SCREEN_CONSENT_REQUIRED` otherwise). Captures happen one-shot on demand only — never continuously — and never send screenshots or local files to external AI providers.
5. **Prompt Injection Defense:** Text extracted from screenshots/UIA, study files, and public educational webpages is tagged `trust_level: "untrusted_data_only"` and sanitized (`[filtered_untrusted_directive]`, `prompt_injection_warning: true`).
6. **Non-Destructive File Operations:** Original study files are never overwritten or deleted; revisions and organized folders are written into AURA's workspace directory inside allowlisted paths.
7. **Assistant Memory Separation:** SQLite assistant memory (`ai_engine/data/aura_assistant.db`) stores only user-approved preferences, study subjects, saved routines, and non-sensitive task history — strictly separate from Healthcare PHI/clinical databases (`400` if keys contain `password`, `secret`, `token`, `api_key`, `diagnosis`, `prescription`, `medication`, etc.).
8. **Honest Model Provenance:** Responses explicitly distinguish LLM-backed outputs from rule-based offline fallback (`llm_used`, `provider_name`, `model`, `fallback_reason`).

---

## 2. AI Model Configuration & Diagnostics

### `GET /api/ai/models`
Inspect Gemini, optional local Ollama, and rule-based fallback status without leaking secrets.

**Response (`200 OK`):**
```json
{
  "active_preferred": "rule_based_fallback",
  "gemini": {
    "configured": false,
    "model": "gemini-2.5-flash",
    "last_fallback_reason": "missing_api_key",
    "last_latency_ms": null
  },
  "ollama": {
    "enabled": false,
    "reachable": false,
    "base_url": "http://127.0.0.1:11434",
    "model": "llama3.2"
  }
}
```

---

## 3. Avatar Event API (3D Avatar Synchronization)

Synchronizes the existing frontend 3D avatar with backend intelligence states.

**Canonical States (`11`):**
`"idle"`, `"listening"`, `"thinking"`, `"planning"`, `"awaiting_approval"`, `"executing"`, `"speaking"`, `"completed"`, `"failed"`, `"paused"`, `"waiting_for_user"`

### `GET /api/avatar/state?session_id=sess_123`
Returns the latest avatar event for the session (or `"idle"` default).

**Response (`200 OK`):**
```json
{
  "event_id": "avt_a1b2c3d4e5",
  "session_id": "sess_123",
  "state": "awaiting_approval",
  "status_message": "Approval needed: Search Java notes, create revision schedule, calm workspace, start 35m timer",
  "progress_percent": 0,
  "task_id": "plan_9f8e7d6c5b4a",
  "step_index": 0,
  "total_steps": 4,
  "execution_result": null,
  "timestamp": "2026-12-15T12:30:00Z"
}
```

### `POST /api/avatar/state`
Allows the frontend voice/UI pipeline (e.g., Web Speech API start/end) to publish client-side avatar transitions.

**Request:**
```json
{
  "session_id": "sess_123",
  "state": "listening",
  "status_message": "Listening to user voice input",
  "progress_percent": 0
}
```

### `GET /api/avatar/events?session_id=sess_123&limit=30`
Returns recent avatar events (`{ "count": 5, "events": [...] }`) for polling fallbacks.

### `GET /api/avatar/events/stream?session_id=sess_123`
**Server-Sent Events (`text/event-stream`)** pushing `event: avatar_state` frames live as backend state changes, with 15-second keepalive pings (`: keepalive`).

**Frontend JavaScript (`EventSource`) Example:**
```javascript
const avatarStream = new EventSource(`/api/avatar/events/stream?session_id=${encodeURIComponent(sessionId)}`);
avatarStream.addEventListener("avatar_state", (ev) => {
  const payload = JSON.parse(ev.data);
  // payload.state -> one of the 11 canonical states
  setAvatarAnimationState(payload.state);
  setAgentStatusBanner(payload.status_message, payload.progress_percent);
});
```

---

## 4. Live Agent Activity & Controlled Planning API

Exposes user-facing goals, action plans, pending approval prompts, execution progress, and verified results (never internal model CoT).

### `POST /api/agent/plan`
Understands natural language commands (exam prep, file search/summarize/organize, screen diagnosis, educational web lookup, system telemetry/volume, routines) and creates an approval-gated multi-step plan.

**Request:**
```json
{
  "session_id": "sess_123",
  "command": "AURA, I have a Java exam tomorrow. Help me prepare.",
  "language": "en",
  "approved_folder": null
}
```

**Response (`200 OK`):**
```json
{
  "plan_id": "plan_1a2b3c4d5e6f",
  "session_id": "sess_123",
  "current_goal": "AURA, I have a Java exam tomorrow. Help me prepare.",
  "language": "en",
  "status": "awaiting_approval",
  "proposed_plan": [
    {
      "step_index": 1,
      "kind": "file_search",
      "description": "Search approved folders for Java study notes",
      "requires_approval": true,
      "params": { "query": "Java", "folder": null }
    },
    {
      "step_index": 2,
      "kind": "desktop_action",
      "description": "Create non-destructive Java revision schedule (15m chunks)",
      "requires_approval": true,
      "params": { "action_type": "create_study_schedule", "target": "Java Exam Revision", "params": { "subjects": ["Java"], "focus_minutes": 25, "break_minutes": 5 } }
    },
    {
      "step_index": 3,
      "kind": "desktop_action",
      "description": "Minimize distracting windows non-destructively (Calm Workspace)",
      "requires_approval": true,
      "params": { "action_type": "calm_minimize", "target": null, "params": {} }
    },
    {
      "step_index": 4,
      "kind": "session_timer_start",
      "description": "Start a gentle focus timer (35 min focus / 5 min break)",
      "requires_approval": true,
      "params": { "recommend_break_after_minutes": 35, "break_duration_minutes": 5 }
    }
  ],
  "current_step": 0,
  "total_steps": 4,
  "progress_percent": 0,
  "pending_permissions": {
    "approval_id": "perm_...",
    "approval_token": "tok_...",
    "proposal_id": null,
    "risk_level": "medium",
    "expires_in_seconds": 120,
    "human_summary": "Approve 4 step(s): Search approved folders for Java study notes; ..."
  },
  "completed_actions": [],
  "errors": [],
  "execution_results": [],
  "verification_passed": false,
  "model_used": "rule_based_fallback",
  "llm_used": false,
  "created_at": "2026-12-15T12:30:00Z",
  "updated_at": "2026-12-15T12:30:00Z"
}
```

### `POST /api/agent/approve`
Executes all proposed steps sequentially after verifying `session_id` and `approval_token`, checking disk artifacts/outcomes for each step before marking `verification_passed: true`.

**Request:**
```json
{
  "plan_id": "plan_1a2b3c4d5e6f",
  "session_id": "sess_123",
  "approval_token": "tok_..."
}
```

### `POST /api/agent/reject`
Declines a pending plan without running any action (`status: "rejected"`).

### `POST /api/agent/pause` | `POST /api/agent/resume` | `POST /api/agent/cancel`
Take `{ "plan_id": "...", "session_id": "...", "approval_token": "...", "reason": "..." }`.

### `POST /api/agent/stop?session_id=sess_123`
Emergency stop across both active agent plans and `DesktopAutomationEngine.stop()`.

### `GET /api/agent/activity?session_id=sess_123`
Returns `{ "active_plan": { ... } | null, "recent_plans": [...] }` to render the Agent Activity side panel.

**Frontend JavaScript Plan + Approve Example:**
```javascript
export async function runAgentCommand(sessionId, command) {
  const planRes = await fetch("/api/agent/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, command })
  });
  const plan = await planRes.json();
  // Display plan.proposed_plan & plan.pending_permissions.human_summary in confirmation modal.
  return plan;
}

export async function approveAgentPlan(plan) {
  const res = await fetch("/api/agent/approve", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      plan_id: plan.plan_id,
      session_id: plan.session_id,
      approval_token: plan.pending_permissions.approval_token
    })
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}
```

---

## 5. Extended Desktop, Screen, File & Browser APIs

| Method & Path | Purpose | Consent / Security Gate |
| --- | --- | --- |
| `GET /api/desktop/system/telemetry` | Live CPU, RAM, battery, and disk stats (`psutil`) | Read-only local telemetry |
| `POST /api/desktop/system/volume` | `mute`, `step_up`, `step_down` via Windows `WM_APPCOMMAND` | Requires `explicit_consent: true` (`403` otherwise) |
| `POST /api/desktop/system/window` | `maximize`, `minimize`, `restore`, `focus` | Requires `explicit_consent: true` (`403` otherwise) |
| `POST /api/desktop/system/ui` | UIA accessibility interaction inside `APPROVED_APPS` | Requires `explicit_consent: true`, blocks shell combos |
| `POST /api/desktop/screen/analyze` | One-shot window screenshot + OpenCV/UIA/OCR + error explainer | Requires `explicit_consent: true` (`403 SCREEN_CONSENT_REQUIRED`), disabled during active crisis escalation (`409`) |
| `GET /api/desktop/files/search` | Search approved folders by query `q`, `folder`, `extensions`, `recent_hours` | Approved folders only; blocks `.env`/secrets/AppData |
| `POST /api/desktop/files/summarize` | Extract topics + optional workspace `.md` revision guide | Approved folders only; preserves originals; filters injections |
| `POST /api/desktop/files/organize` | Copy matched files into organized workspace folder | Requires `explicit_consent: true`; zero deletions (`deleted_count: 0`) |
| `GET /api/desktop/browser/search-url` | Build allowlisted search URL (`wikipedia`, `scholar`, `khanacademy`, `python_docs`, `mdn`) | `APPROVED_WEBSITES` allowlist enforced |
| `POST /api/desktop/browser/summarize` | Fetch & summarize allowlisted public educational URL | Rejects unapproved domains (`403`); halts on login/CAPTCHA/payment gates (`blocked_for_safety: true`) |

---

## 6. Assistant Memory API (Local SQLite)

- `GET /api/memory?profile_id=default` — Returns `{ profile_id, preferred_language, frequently_used_apps, study_subjects, preferences, recent_task_history, storage_type: "local_sqlite", separate_from_healthcare_db: true }`.
- `PUT /api/memory` — Updates `preferred_language`, `frequently_used_apps`, `study_subjects`, `preferences` (`400` if forbidden secret/clinical key detected).
- `DELETE /api/memory/{key}?profile_id=default` — Deletes one preference key.
- `POST /api/memory/clear?profile_id=default` — Clears assistant preferences and task history without touching Healthcare records.

---

## 7. Personal Automation Routines API

Built-in presets: `good_morning`, `study_mode`, `focus_mode`, `night_mode`.

- `GET /api/routines` — Lists `{ presets, custom_routines, scheduler_running }`.
- `POST /api/routines` — Creates or updates a custom routine `{ name, description, steps, schedule_cron }` (optional APScheduler cron syntax e.g. `"0 19 * * *"`).
- `POST /api/routines/{routine_id}/run` — Converts a routine into an explicit approval-gated plan (`{ routine_briefing, agent_plan }`); never auto-executes side effects silently.
- `POST /api/routines/{routine_id}/pause` | `POST /api/routines/{routine_id}/resume` | `DELETE /api/routines/{routine_id}`.

---

## 8. Standard Error Codes

- `400 BAD_REQUEST` — Invalid parameters, malformed cron expression, or forbidden secret/medical key in `/api/memory`.
- `403 FORBIDDEN` (`SCREEN_CONSENT_REQUIRED`, `CONSENT_REQUIRED`, session mismatch, invalid/missing `approval_token`, unapproved path/app/domain).
- `404 NOT_FOUND` — Unknown `plan_id`, `routine_id`, or file inside approved dirs.
- `409 CONFLICT` — Desktop automation paused during urgent human-care escalation (`ESCALATION_ACTIVE`).
- `502 / 503` — External educational page unreachable or routine manager unavailable (always reported honestly).
