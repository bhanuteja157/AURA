"""Configurable personal automation routines with APScheduler and explicit approval gating."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Callable

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from desktop_agent.safety import SafetyPolicyError, format_utc, utc_now
from desktop_agent.schemas import ActionType

logger = logging.getLogger("aura.desktop_agent.routines")

PRESET_ROUTINES: dict[str, dict[str, Any]] = {
    "good_morning": {
        "routine_id": "preset_good_morning",
        "name": "Good Morning",
        "preset_type": "good_morning",
        "description": "Share current date/time, review study subjects, and propose launching approved morning tools.",
        "steps": [
            {"action_type": "list_running_apps", "target": None, "params": {}},
            {"action_type": "open_app", "target": "notepad", "params": {}},
        ],
    },
    "study_mode": {
        "routine_id": "preset_study_mode",
        "name": "Study Mode",
        "preset_type": "study_mode",
        "description": "Minimize distractions, prepare study schedule notes, and start a 35m focus session timer.",
        "steps": [
            {"action_type": "calm_minimize", "target": None, "params": {}},
            {
                "action_type": "create_study_schedule",
                "target": "Focused Study Session",
                "params": {"focus_minutes": 25, "break_minutes": 5},
            },
        ],
    },
    "focus_mode": {
        "routine_id": "preset_focus_mode",
        "name": "Focus Mode",
        "preset_type": "focus_mode",
        "description": "Calm workspace distractions and initiate a gentle break-paced focus timer.",
        "steps": [
            {"action_type": "calm_minimize", "target": None, "params": {}},
            {"action_type": "get_active_window", "target": None, "params": {}},
        ],
    },
    "night_mode": {
        "routine_id": "preset_night_mode",
        "name": "Night Mode",
        "preset_type": "night_mode",
        "description": "Offer reversible screen brightness reduction, minimize distracting apps, and start bedtime wind-down.",
        "steps": [
            {
                "action_type": "night_winddown",
                "target": None,
                "params": {"target_brightness": 30, "minimize_distractions": True},
            }
        ],
    },
}


class RoutineManager:
    """Manages preset & custom personal routines backed by SQLite + APScheduler."""

    def __init__(
        self,
        memory_store: Any,
        *,
        on_scheduled_trigger: Callable[[dict[str, Any]], None] | None = None,
        enable_scheduler: bool = True,
    ) -> None:
        self._memory = memory_store
        self._on_trigger = on_scheduled_trigger
        self._scheduler: BackgroundScheduler | None = None
        if enable_scheduler:
            try:
                self._scheduler = BackgroundScheduler(daemon=True)
                self._scheduler.start()
            except Exception as exc:  # pragma: no cover
                logger.warning("APScheduler init skipped: %s", exc)
                self._scheduler = None

    def shutdown(self) -> None:
        if self._scheduler is not None and self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    def list_routines(self) -> dict[str, Any]:
        custom = self._memory.list_routines()
        return {
            "presets": list(PRESET_ROUTINES.values()),
            "custom_routines": custom,
            "scheduler_running": bool(self._scheduler and self._scheduler.running),
        }

    def get_routine(self, routine_id: str) -> dict[str, Any]:
        if routine_id in PRESET_ROUTINES:
            return dict(PRESET_ROUTINES[routine_id])
        for p in PRESET_ROUTINES.values():
            if p["preset_type"] == routine_id:
                return dict(p)
        found = self._memory.get_routine(routine_id)
        if not found:
            raise SafetyPolicyError(
                f"Routine '{routine_id}' was not found.",
                code="ROUTINE_NOT_FOUND",
                status_code=404,
            )
        return found

    def create_or_update_custom(
        self,
        *,
        routine_id: str | None = None,
        name: str,
        description: str = "",
        steps: list[dict[str, Any]],
        schedule_cron: str | None = None,
    ) -> dict[str, Any]:
        if not steps:
            raise SafetyPolicyError(
                "Routine must include at least one validated action step.",
                code="EMPTY_ROUTINE",
                status_code=400,
            )
        for st in steps:
            raw_act = str((st or {}).get("action_type") or "")
            try:
                ActionType(raw_act)
            except ValueError as exc:
                raise SafetyPolicyError(
                    f"Routine contains unsupported action_type '{raw_act}'.",
                    code="INVALID_ROUTINE_ACTION",
                    status_code=400,
                ) from exc
        saved = self._memory.save_routine(
            routine_id=routine_id,
            name=name,
            preset_type="custom",
            description=description,
            steps=steps,
            schedule_cron=schedule_cron,
            paused=False,
            enabled=True,
        )
        if schedule_cron and self._scheduler is not None:
            self._register_schedule(saved["routine_id"], schedule_cron, saved)
        return saved

    def _register_schedule(self, routine_id: str, cron_expr: str, routine_doc: dict[str, Any]) -> None:
        if self._scheduler is None:
            return
        try:
            trigger = CronTrigger.from_crontab(cron_expr)
        except Exception as exc:
            raise SafetyPolicyError(
                f"Invalid cron expression '{cron_expr}': {exc}",
                code="INVALID_CRON",
                status_code=422,
            ) from exc

        def _job() -> None:
            current = self._memory.get_routine(routine_id)
            if current and not current.get("paused") and current.get("enabled", True):
                if self._on_trigger:
                    self._on_trigger(current)

        self._scheduler.add_job(
            _job,
            trigger=trigger,
            id=f"aura_rtn_{routine_id}",
            replace_existing=True,
        )

    def pause_routine(self, routine_id: str) -> dict[str, Any]:
        if routine_id in PRESET_ROUTINES or any(
            p["preset_type"] == routine_id for p in PRESET_ROUTINES.values()
        ):
            raise SafetyPolicyError(
                "Built-in presets cannot be paused persistently; clone as a custom routine.",
                code="PRESET_IMMUTABLE",
                status_code=400,
            )
        updated = self._memory.set_routine_paused(routine_id, True)
        if not updated:
            raise SafetyPolicyError(f"Routine '{routine_id}' not found.", code="ROUTINE_NOT_FOUND", status_code=404)
        return updated

    def resume_routine(self, routine_id: str) -> dict[str, Any]:
        updated = self._memory.set_routine_paused(routine_id, False)
        if not updated:
            raise SafetyPolicyError(f"Routine '{routine_id}' not found.", code="ROUTINE_NOT_FOUND", status_code=404)
        return updated

    def cancel_or_delete(self, routine_id: str) -> dict[str, Any]:
        if self._scheduler is not None:
            try:
                self._scheduler.remove_job(f"aura_rtn_{routine_id}")
            except Exception:
                pass
        deleted = self._memory.delete_routine(routine_id)
        if not deleted:
            raise SafetyPolicyError(f"Routine '{routine_id}' not found.", code="ROUTINE_NOT_FOUND", status_code=404)
        return {"routine_id": routine_id, "deleted": True}

    def build_routine_briefing(self, routine: dict[str, Any]) -> dict[str, Any]:
        """Generate dynamic contextual briefing (e.g. Good Morning time/subjects/preferences)."""
        mem = self._memory.get_memory()
        now_local = datetime.now()
        briefing: dict[str, Any] = {
            "routine_id": routine["routine_id"],
            "name": routine["name"],
            "local_time": now_local.strftime("%I:%M %p"),
            "local_date": now_local.strftime("%A, %B %d, %Y"),
            "preferred_language": mem.get("preferred_language", "en"),
            "study_subjects": mem.get("study_subjects", []),
            "frequently_used_apps": mem.get("frequently_used_apps", []),
        }
        if routine.get("preset_type") == "night_mode":
            briefing["winddown_guidance"] = (
                "Dim screen brightness gently, minimize distracting windows, and follow a slow 4-6 exhale."
            )
        elif routine.get("preset_type") in ("study_mode", "focus_mode"):
            briefing["focus_recommendation"] = "Start a 25–35 minute focus block with 5-minute break recovery."
        return briefing
