"""Configuration constants and runtime settings for AURA Healthcare Backend."""

from __future__ import annotations

import os
from pathlib import Path

SERVICE_NAME = "healthcare"
SERVICE_VERSION = "0.1.0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8003
DEFAULT_ALLOWED_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)

HEALTHCARE_DIR = Path(__file__).resolve().parent
DATA_DIR = HEALTHCARE_DIR / "data"
HANDOFF_DIR = DATA_DIR / "handoffs"
DEFAULT_DB_PATH = DATA_DIR / "aura_local.db"

SIMULATED_DATA_DISCLAIMER = (
    "SIMULATED PROTOTYPE DATA: Hospital fees, availability slots, and bookings are "
    "simulated for the AURA MVP demonstration and are not real clinical bookings."
)

# Verified official Government of India mental health and emergency helplines
TELE_MANAS_RESOURCES = [
    {
        "name": "Tele-MANAS (MoHFW Government of India 24x7 National Mental Health Helpline)",
        "phone": "14416",
        "alternate_phone": "1800-891-4416",
        "availability": "24/7 toll-free, 20+ Indian languages",
        "type": "government_helpline",
        "cost": "Free",
        "official_source": "https://telemanas.mohfw.gov.in/",
        "verified": True,
    },
    {
        "name": "Emergency Services (Immediate Physical Danger / Medical Crisis)",
        "phone": "112",
        "alternate_phone": "108",
        "availability": "24/7 national emergency response",
        "type": "emergency",
        "cost": "Free",
        "official_source": "https://112.gov.in/",
        "verified": True,
    },
    {
        "name": "KIRAN (MSJE Government of India Mental Health Rehabilitation Helpline)",
        "phone": "1800-599-0019",
        "alternate_phone": None,
        "availability": "24/7 toll-free, 13 Indian languages",
        "type": "government_helpline",
        "cost": "Free",
        "official_source": "https://www.mohfw.gov.in/",
        "verified": True,
    },
]


def get_allowed_origins() -> list[str]:
    """Return non-wildcard local frontend origins for CORS."""
    raw = os.getenv("CORS_ALLOWED_ORIGINS", "")
    if not raw.strip():
        return list(DEFAULT_ALLOWED_ORIGINS)

    origins = [
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip() and origin.strip() != "*"
    ]
    return origins or list(DEFAULT_ALLOWED_ORIGINS)


def get_host() -> str:
    """Return loopback host binding for the healthcare backend."""
    configured = os.getenv("HEALTHCARE_HOST", DEFAULT_HOST).strip()
    if configured not in ("127.0.0.1", "localhost"):
        return DEFAULT_HOST
    return configured


def get_port() -> int:
    """Return configured TCP port for the healthcare backend."""
    raw_port = os.getenv("HEALTHCARE_PORT", str(DEFAULT_PORT)).strip()
    try:
        return int(raw_port)
    except ValueError:
        return DEFAULT_PORT


def get_db_path() -> Path:
    """Resolve SQLite database file path from DATABASE_URL or default local storage."""
    raw_url = os.getenv("DATABASE_URL", "").strip()
    if raw_url.startswith("sqlite:///"):
        target = raw_url[len("sqlite:///") :]
        candidate = Path(target)
        if not candidate.is_absolute():
            repo_root = HEALTHCARE_DIR.parent
            candidate = (repo_root / candidate).resolve()
        return candidate
    return DEFAULT_DB_PATH
