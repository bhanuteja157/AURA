# AURA Frontend (`frontend/`)

React + Vite + Tailwind CSS + Lucide + Web Speech API frontend for AURA on branch `feature/frontend`.

## Local Development & Production Build (Windows PowerShell)

```powershell
cd frontend
npm.cmd install

# Development server on http://127.0.0.1:5173
npm.cmd run dev

# Run frontend unit tests (Vitest)
npm.cmd test

# Production build -> frontend/dist/ (served by unified main.py at http://127.0.0.1:8000/)
npm.cmd run build
```

## Service Integration & Configurable Base URLs

The frontend automatically discovers whether the unified server (`http://127.0.0.1:8000/api/system/modules`) or standalone module servers (`8001` Desktop Agent, `8002` AI Engine, `8003` Healthcare & SafeBridge) are running, and allows manual overrides in **Settings & Privacy** or via `.env` (`VITE_UNIFIED_URL`, `VITE_DESKTOP_URL`, `VITE_AI_URL`, `VITE_HEALTHCARE_URL`, `VITE_API_MODE`).
