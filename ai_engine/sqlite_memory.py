"""Optional local SQLite assistant memory for user-approved preferences, routines, and task history.

Stored strictly under ai_engine/data/aura_assistant.db (separate from healthcare PHI/PII DBs).
Never stores passwords, API keys, tokens, or sensitive clinical/diagnostic records.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_ASSISTANT_DB_PATH = PACKAGE_DIR / "data" / "aura_assistant.db"

_FORBIDDEN_KEY_PATTERN = re.compile(
    r"(?:password|passwd|secret|token|api_?key|credential|auth|cookie|ssn|aadhaar|diagnosis|prescription|medication)",
    re.IGNORECASE,
)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_forbidden_memory_key(key: str) -> bool:
    """Reject keys that suggest secrets, credentials, or protected medical records."""
    return bool(_FORBIDDEN_KEY_PATTERN.search(key or ""))


def _assert_no_forbidden_keys(obj: Any) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if is_forbidden_memory_key(str(k)):
                raise ValueError(
                    f"Memory key '{k}' is blocked: passwords, API keys, and clinical records cannot be stored in assistant memory."
                )
            _assert_no_forbidden_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_forbidden_keys(item)


class AssistantMemoryStore:
    """Thread-safe SQLite store for user-approved preferences, routines, and non-sensitive task logs."""

    def __init__(self, db_path: Path = DEFAULT_ASSISTANT_DB_PATH) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS assistant_preferences (
                        profile_id TEXT PRIMARY KEY,
                        preferred_language TEXT NOT NULL DEFAULT 'en',
                        frequently_used_apps_json TEXT NOT NULL DEFAULT '[]',
                        study_subjects_json TEXT NOT NULL DEFAULT '[]',
                        preferences_json TEXT NOT NULL DEFAULT '{}',
                        updated_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS saved_routines (
                        routine_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        preset_type TEXT NOT NULL DEFAULT 'custom',
                        description TEXT NOT NULL DEFAULT '',
                        steps_json TEXT NOT NULL DEFAULT '[]',
                        schedule_cron TEXT,
                        paused INTEGER NOT NULL DEFAULT 0,
                        enabled INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS assistant_task_history (
                        entry_id TEXT PRIMARY KEY,
                        session_id TEXT NOT NULL,
                        goal TEXT NOT NULL,
                        status TEXT NOT NULL,
                        summary TEXT NOT NULL DEFAULT '',
                        actions_count INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL
                    );
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def _ensure_profile(self, conn: sqlite3.Connection, profile_id: str) -> None:
        row = conn.execute(
            "SELECT profile_id FROM assistant_preferences WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO assistant_preferences (
                    profile_id, preferred_language, frequently_used_apps_json,
                    study_subjects_json, preferences_json, updated_at
                ) VALUES (?, 'en', '[]', '[]', '{}', ?)
                """,
                (profile_id, _utc_iso()),
            )

    def get_memory(self, profile_id: str = "default") -> dict[str, Any]:
        """Return stored preferences, routines count, and recent task history."""
        with self._lock:
            conn = self._connect()
            try:
                self._ensure_profile(conn, profile_id)
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM assistant_preferences WHERE profile_id = ?",
                    (profile_id,),
                ).fetchone()
                history_rows = conn.execute(
                    "SELECT * FROM assistant_task_history ORDER BY created_at DESC LIMIT 20"
                ).fetchall()
                return {
                    "profile_id": row["profile_id"],
                    "preferred_language": row["preferred_language"],
                    "frequently_used_apps": json.loads(row["frequently_used_apps_json"]),
                    "study_subjects": json.loads(row["study_subjects_json"]),
                    "preferences": json.loads(row["preferences_json"]),
                    "updated_at": row["updated_at"],
                    "task_history": [dict(h) for h in history_rows],
                }
            finally:
                conn.close()

    def update_memory(
        self,
        *,
        profile_id: str = "default",
        preferred_language: str | None = None,
        frequently_used_apps: list[str] | None = None,
        study_subjects: list[str] | None = None,
        preferences: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Merge user-approved preference fields after filtering forbidden/secret keys."""
        if preferences:
            _assert_no_forbidden_keys(preferences)

        with self._lock:
            conn = self._connect()
            try:
                self._ensure_profile(conn, profile_id)
                row = conn.execute(
                    "SELECT * FROM assistant_preferences WHERE profile_id = ?",
                    (profile_id,),
                ).fetchone()
                lang = preferred_language or row["preferred_language"]
                apps = (
                    [str(a).strip() for a in frequently_used_apps if str(a).strip()]
                    if frequently_used_apps is not None
                    else json.loads(row["frequently_used_apps_json"])
                )
                subjects = (
                    [str(s).strip() for s in study_subjects if str(s).strip()]
                    if study_subjects is not None
                    else json.loads(row["study_subjects_json"])
                )
                merged_prefs = json.loads(row["preferences_json"])
                if preferences:
                    for k, v in preferences.items():
                        merged_prefs[str(k)] = v

                conn.execute(
                    """
                    UPDATE assistant_preferences
                    SET preferred_language = ?,
                        frequently_used_apps_json = ?,
                        study_subjects_json = ?,
                        preferences_json = ?,
                        updated_at = ?
                    WHERE profile_id = ?
                    """,
                    (
                        lang,
                        json.dumps(apps),
                        json.dumps(subjects),
                        json.dumps(merged_prefs),
                        _utc_iso(),
                        profile_id,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_memory(profile_id)

    def delete_preference_key(self, key: str, profile_id: str = "default") -> dict[str, Any]:
        """Remove a specific custom preference key or reset one top-level category."""
        with self._lock:
            conn = self._connect()
            try:
                self._ensure_profile(conn, profile_id)
                row = conn.execute(
                    "SELECT * FROM assistant_preferences WHERE profile_id = ?",
                    (profile_id,),
                ).fetchone()
                lang = row["preferred_language"]
                apps = json.loads(row["frequently_used_apps_json"])
                subjects = json.loads(row["study_subjects_json"])
                prefs = json.loads(row["preferences_json"])

                if key == "preferred_language":
                    lang = "en"
                elif key == "frequently_used_apps":
                    apps = []
                elif key == "study_subjects":
                    subjects = []
                else:
                    prefs.pop(key, None)

                conn.execute(
                    """
                    UPDATE assistant_preferences
                    SET preferred_language = ?,
                        frequently_used_apps_json = ?,
                        study_subjects_json = ?,
                        preferences_json = ?,
                        updated_at = ?
                    WHERE profile_id = ?
                    """,
                    (
                        lang,
                        json.dumps(apps),
                        json.dumps(subjects),
                        json.dumps(prefs),
                        _utc_iso(),
                        profile_id,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_memory(profile_id)

    def clear_memory(self, profile_id: str = "default") -> dict[str, Any]:
        """Wipe assistant preferences and task history cleanly."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM assistant_preferences WHERE profile_id = ?", (profile_id,))
                conn.execute("DELETE FROM assistant_task_history")
                conn.commit()
            finally:
                conn.close()
        return self.get_memory(profile_id)

    def record_task_history(
        self,
        *,
        session_id: str,
        goal: str,
        status: str,
        summary: str,
        actions_count: int = 0,
    ) -> str:
        """Store a non-sensitive task execution record."""
        entry_id = f"hist_{secrets.token_hex(6)}"
        safe_goal = goal[:240]
        safe_summary = summary[:400]
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO assistant_task_history (
                        entry_id, session_id, goal, status, summary, actions_count, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (entry_id, session_id, safe_goal, status, safe_summary, actions_count, _utc_iso()),
                )
                conn.commit()
            finally:
                conn.close()
        return entry_id

    # --- Saved Automation Routines ---
    def save_routine(
        self,
        *,
        routine_id: str | None = None,
        name: str,
        preset_type: str = "custom",
        description: str = "",
        steps: list[dict[str, Any]] | None = None,
        schedule_cron: str | None = None,
        paused: bool = False,
        enabled: bool = True,
    ) -> dict[str, Any]:
        rid = routine_id or f"rtn_{secrets.token_hex(5)}"
        now = _utc_iso()
        with self._lock:
            conn = self._connect()
            try:
                existing = conn.execute(
                    "SELECT created_at FROM saved_routines WHERE routine_id = ?", (rid,)
                ).fetchone()
                created_at = existing["created_at"] if existing else now
                conn.execute(
                    """
                    INSERT OR REPLACE INTO saved_routines (
                        routine_id, name, preset_type, description, steps_json,
                        schedule_cron, paused, enabled, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rid,
                        name[:120],
                        preset_type[:40],
                        description[:400],
                        json.dumps(steps or []),
                        schedule_cron,
                        1 if paused else 0,
                        1 if enabled else 0,
                        created_at,
                        now,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_routine(rid)  # type: ignore[return-value]

    def get_routine(self, routine_id: str) -> dict[str, Any] | None:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM saved_routines WHERE routine_id = ?", (routine_id,)
                ).fetchone()
                return self._row_to_routine(row) if row else None
            finally:
                conn.close()

    def list_routines(self) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT * FROM saved_routines ORDER BY updated_at DESC"
                ).fetchall()
                return [self._row_to_routine(r) for r in rows]
            finally:
                conn.close()

    def set_routine_paused(self, routine_id: str, paused: bool) -> dict[str, Any] | None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE saved_routines SET paused = ?, updated_at = ? WHERE routine_id = ?",
                    (1 if paused else 0, _utc_iso(), routine_id),
                )
                conn.commit()
            finally:
                conn.close()
        return self.get_routine(routine_id)

    def delete_routine(self, routine_id: str) -> bool:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM saved_routines WHERE routine_id = ?", (routine_id,))
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    @staticmethod
    def _row_to_routine(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "routine_id": row["routine_id"],
            "name": row["name"],
            "preset_type": row["preset_type"],
            "description": row["description"],
            "steps": json.loads(row["steps_json"]),
            "schedule_cron": row["schedule_cron"],
            "paused": bool(row["paused"]),
            "enabled": bool(row["enabled"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
