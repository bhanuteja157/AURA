# AURA — Adaptive Understanding and Responsive Assistant

An agentic AI-powered mental healthcare and personal assistance platform running on a **single unified FastAPI server at `http://127.0.0.1:8000`**.

## Unified Architecture & Team Responsibilities

| Member | Module | Responsibility | Unified Mount / Path |
| --- | --- | --- | --- |
| Bhanu | `main.py`, `desktop_agent/` | Desktop automation, digital de-escalation, and unified integration | `/api/desktop/*`, `/health`, `/api/system/modules` |
| Manish | `ai_engine/` | AI intelligence and mentoring | `/api/ai/*` (auto-mounted when present) |
| Tarun | `healthcare/` | Healthcare backend and SafeBridge | `/api/healthcare/*` (auto-mounted when present) |
| Ananya | `frontend/` | Frontend and multilingual voice interaction | `/` (static production build from `frontend/dist/`) |

## Repository Structure

```text
AURA/
├── main.py             # Unified FastAPI entrypoint on http://127.0.0.1:8000
├── start-aura.ps1      # Single-command PowerShell launcher (builds frontend if present + runs Uvicorn)
├── desktop_agent/      # Windows desktop automation, Calm Workspace, timers, SafeBridge interrupt
├── ai_engine/          # Agentic AI reasoning & mentoring router/module
├── healthcare/         # Healthcare backend, SafeBridge & DB lifecycle module
├── frontend/           # React frontend (built into frontend/dist/ and served by main.py)
├── contracts/          # Shared API & integration contracts
│   ├── api-contract.md
│   └── desktop-integration.md
├── .env.example        # Unified environment configuration template
├── .gitignore          # Excludes keys, venvs, node_modules, screenshots, and patient data
└── README.md
```

## Quick Start (Unified Server on `127.0.0.1:8000`)

1. Copy `.env.example` to `.env` if customizing local settings.
2. Start the entire AURA server with one Uvicorn process:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-aura.ps1
```

3. Verify the unified application:
   - App / Landing / Static UI: `http://127.0.0.1:8000/`
   - Health Check: `http://127.0.0.1:8000/health`
   - Module Compatibility Status: `http://127.0.0.1:8000/api/system/modules`
   - Swagger API Docs: `http://127.0.0.1:8000/docs`

> **Windows PowerShell note:** If PowerShell blocks `.ps1` scripts (such as `npm` or `Activate.ps1`), use `powershell -ExecutionPolicy Bypass -File .\start-aura.ps1`, invoke `npm.cmd`, or run `.\desktop_agent\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000`.

## Shared Contract & Security Rules

- See [contracts/api-contract.md](contracts/api-contract.md) and [contracts/desktop-integration.md](contracts/desktop-integration.md) for endpoint schemas, relative API paths, and internal Python integration hooks.
- The unified server binds strictly to `127.0.0.1:8000` (never `0.0.0.0`) and enforces single-use 120s approval tokens and SafeBridge urgent escalation interruption.
- Never commit `.env` files, API keys, virtual environments, desktop screenshots, or patient data.
