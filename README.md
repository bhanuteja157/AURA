# AURA — Adaptive Understanding and Responsive Assistant

An agentic AI-powered mental healthcare and personal assistance platform.

## Team Responsibilities

| Member | Module | Responsibility | Service Port |
| --- | --- | --- | --- |
| Bhanu | `desktop_agent/` | Desktop automation and final integration | `8001` (`127.0.0.1`) |
| Manish | `ai_engine/` | AI intelligence and mentoring | `8002` |
| Tarun | `healthcare/` | Healthcare backend and SafeBridge | `8003` |
| Ananya | `frontend/` | Frontend and multilingual voice interaction | `5173` |

## Repository Structure

```text
AURA/
├── desktop_agent/      # Local Windows desktop automation FastAPI service (port 8001)
├── ai_engine/          # Agentic AI reasoning & mentoring service (port 8002)
├── healthcare/         # Healthcare backend & SafeBridge safety layer (port 8003)
├── frontend/           # Web UI & multilingual voice interface (port 5173)
├── contracts/          # Shared API contracts across services
│   └── api-contract.md
├── .env.example        # Environment & port configuration template
├── .gitignore          # Excludes keys, venvs, screenshots, and patient data
└── README.md
```

## Quick Start (Desktop Agent)

1. Copy `.env.example` to `.env` if customizing local settings.
2. Run the Desktop Agent from the project root using its virtual environment:

```powershell
.\desktop_agent\.venv\Scripts\python.exe -m uvicorn desktop_agent.main:app --host 127.0.0.1 --port 8001
```

3. Verify the health endpoint:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8001/health
```

> **Windows PowerShell note:** If PowerShell blocks `.ps1` scripts (such as `npm` or `Activate.ps1`), use `npm.cmd` for Node/npm commands and invoke `.\desktop_agent\.venv\Scripts\python.exe` directly (or run inside `cmd.exe`).

## Shared Contract & Security Rules

- See [contracts/api-contract.md](contracts/api-contract.md) for cross-service ports, health checks, and payload schemas.
- `desktop_agent` binds exclusively to `127.0.0.1` and restricts CORS to the local frontend (`http://localhost:5173`, `http://127.0.0.1:5173`).
- Never commit `.env` files, API keys, virtual environments, desktop screenshots, or patient data.
