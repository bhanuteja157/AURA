# AURA Shared API Contract (`v0.1.0`)

This document defines the service ports, security boundaries, shared health check schema, and initial cross-service integration contracts for AURA.

> **Initialization Scope:** Only `desktop_agent` `GET /health` is implemented during repository initialization. All other endpoints below are shared integration contracts for parallel team development.

---

## 1. Service Registry & Ports

| Service | Owner | Module | Base URL | Host Binding |
| --- | --- | --- | --- | --- |
| Desktop Agent | Bhanu | `desktop_agent/` | `http://127.0.0.1:8001` | `127.0.0.1` (loopback only) |
| AI Engine | Manish | `ai_engine/` | `http://127.0.0.1:8002` | `127.0.0.1` |
| Healthcare Backend & SafeBridge | Tarun | `healthcare/` | `http://127.0.0.1:8003` | `127.0.0.1` |
| Frontend & Voice UI | Ananya | `frontend/` | `http://localhost:5173` | `localhost` (`5173`) |

---

## 2. Security, Binding & Privacy Rules

1. **Loopback Binding:** `desktop_agent` must bind strictly to `127.0.0.1:8001` (never `0.0.0.0`) so desktop control cannot be accessed from external network interfaces.
2. **Restricted CORS:** Backend services must allow CORS requests **only** from local frontend origins:
   - `http://localhost:5173`
   - `http://127.0.0.1:5173`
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

### 5.1 Desktop Agent (`http://127.0.0.1:8001` — Bhanu)

- `GET /health` — Service health verification (**implemented**).
- `GET /desktop/status` *(planned)* — Returns active window title, foreground app name, and basic `psutil` CPU/memory telemetry.
- `POST /desktop/action` *(planned)* — Executes a whitelisted desktop automation action (e.g., open app, focus window, type/hotkey with confirmation).
  - Request:
    ```json
    {
      "session_id": "sess_123",
      "action_type": "open_app",
      "target": "notepad",
      "params": {},
      "requires_confirmation": true
    }
    ```
  - Response (`200 OK`):
    ```json
    {
      "status": "completed",
      "action_type": "open_app",
      "detail": "Opened notepad",
      "timestamp": "2026-12-15T06:00:00Z"
    }
    ```

### 5.2 AI Engine (`http://127.0.0.1:8002` — Manish)

- `GET /health` — Service health verification *(planned)*.
- `POST /ai/respond` *(planned)* — Processes user message/transcript, evaluates emotional/mentoring context, and proposes optional desktop or healthcare actions.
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

### 5.3 Healthcare Backend & SafeBridge (`http://127.0.0.1:8003` — Tarun)

- `GET /health` — Service health verification *(planned)*.
- `POST /safebridge/assess` *(planned)* — Evaluates distress/crisis signals and returns SafeBridge intervention guidance.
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
- `POST /healthcare/checkin` *(planned)* — Stores local mood/wellness check-in metadata (PHI stays local and excluded from Git).

### 5.4 Frontend & Multilingual Voice (`http://localhost:5173` — Ananya)

- Calls `desktop_agent` (`8001`), `ai_engine` (`8002`), and `healthcare` (`8003`) directly over HTTP/JSON on loopback.
- Sends BCP-47 language tags (`en`, `hi`, etc.) and `session_id` consistently across requests.
