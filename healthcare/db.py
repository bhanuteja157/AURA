"""SQLite persistence and schema initialization for AURA Healthcare Backend."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from healthcare.config import get_db_path
from healthcare.services.seed_data import SEED_PROVIDERS

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS providers (
    provider_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    city TEXT NOT NULL,
    address TEXT NOT NULL,
    fee_inr INTEGER NOT NULL,
    fee_tier TEXT NOT NULL,
    next_available_days INTEGER NOT NULL,
    available_slots_json TEXT NOT NULL,
    consultation_modes_json TEXT NOT NULL,
    languages_json TEXT NOT NULL,
    specialties_json TEXT NOT NULL,
    emergency_capable INTEGER NOT NULL,
    accepting_new_patients INTEGER NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 1,
    simulated_disclaimer TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS appointments (
    appointment_id TEXT PRIMARY KEY,
    confirmation_code TEXT NOT NULL,
    session_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    consultation_mode TEXT NOT NULL,
    scheduled_date TEXT NOT NULL,
    waiting_period_days INTEGER NOT NULL,
    status TEXT NOT NULL,
    difficulty_trend TEXT NOT NULL,
    symptoms_summary TEXT NOT NULL,
    budget_max_inr INTEGER,
    safebridge_plan_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (provider_id) REFERENCES providers(provider_id)
);

CREATE TABLE IF NOT EXISTS safebridge_plans (
    plan_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    appointment_id TEXT,
    waiting_days INTEGER NOT NULL,
    cadence_label TEXT NOT NULL,
    difficulty_trend TEXT NOT NULL,
    plan_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS safebridge_activities (
    activity_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    day_index INTEGER NOT NULL,
    phase TEXT NOT NULL,
    activity_type TEXT NOT NULL,
    title TEXT NOT NULL,
    focus_theme TEXT NOT NULL,
    conversational_prompt TEXT NOT NULL,
    micro_routine_suggestion TEXT NOT NULL,
    sleep_or_grounding_cue TEXT NOT NULL,
    reminder_time TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'proposed',
    rescheduled_to TEXT,
    patient_feedback TEXT NOT NULL DEFAULT '',
    session_break_flag INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (plan_id) REFERENCES safebridge_plans(plan_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS safebridge_assessments (
    assessment_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    text_summary TEXT NOT NULL,
    risk_score REAL NOT NULL,
    language TEXT NOT NULL,
    severity TEXT NOT NULL,
    escalate INTEGER NOT NULL,
    urgency_basis_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checkins (
    checkin_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    checkin_date TEXT NOT NULL,
    mood_score INTEGER NOT NULL,
    sleep_hours REAL NOT NULL,
    sleep_quality INTEGER NOT NULL,
    functional_difficulty INTEGER NOT NULL,
    difficulty_trend TEXT NOT NULL,
    symptom_notes TEXT NOT NULL,
    conversational_summary TEXT NOT NULL,
    language TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS handoff_drafts (
    draft_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    patient_alias TEXT NOT NULL,
    recipient_clinician TEXT NOT NULL,
    patient_approved INTEGER NOT NULL DEFAULT 0,
    draft_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS handoffs (
    handoff_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    patient_id TEXT NOT NULL,
    patient_approved INTEGER NOT NULL,
    page_count INTEGER NOT NULL,
    pdf_path TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def init_db(db_path: Path | None = None) -> Path:
    """Create database directory, initialize tables, and seed simulated providers."""
    resolved = db_path or get_db_path()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(resolved) as conn:
        conn.executescript(SCHEMA_SQL)
        for item in SEED_PROVIDERS:
            conn.execute(
                """
                INSERT OR IGNORE INTO providers (
                    provider_id, name, category, city, address, fee_inr, fee_tier,
                    next_available_days, available_slots_json, consultation_modes_json,
                    languages_json, specialties_json, emergency_capable,
                    accepting_new_patients, is_simulated, simulated_disclaimer
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["provider_id"],
                    item["name"],
                    item["category"],
                    item["city"],
                    item["address"],
                    item["fee_inr"],
                    item["fee_tier"],
                    item["next_available_days"],
                    json.dumps(item["available_slots"]),
                    json.dumps(item["consultation_modes"]),
                    json.dumps(item["languages"]),
                    json.dumps(item["specialties"]),
                    1 if item["emergency_capable"] else 0,
                    1 if item["accepting_new_patients"] else 0,
                    1 if item["is_simulated"] else 0,
                    item["simulated_disclaimer"],
                ),
            )
        conn.commit()
    return resolved


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row mapping enabled."""
    resolved = db_path or get_db_path()
    if not resolved.exists():
        init_db(resolved)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


def check_db_health(db_path: Path | None = None) -> bool:
    """Verify SQLite connectivity and provider seed presence."""
    try:
        with get_connection(db_path) as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM providers").fetchone()
            return row is not None and int(row["cnt"]) > 0
    except sqlite3.Error:
        return False
