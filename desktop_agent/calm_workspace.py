"""Calm Workspace Mode: non-destructive distraction detection, minimization, and restoration."""

from __future__ import annotations

import threading
from typing import Any

from desktop_agent.app_control import enumerate_visible_windows
from desktop_agent.config import (
    DISTRACTING_PROCESS_NAMES,
    DISTRACTING_TITLE_KEYWORDS,
    PROTECTED_SYSTEM_PROCESSES,
)
from desktop_agent.events import EventBus
from desktop_agent.safety import format_utc, utc_now
from desktop_agent.schemas import CalmAnalyzeResponse, DistractingWindowItem

try:
    import win32con
    import win32gui
except ImportError:  # pragma: no cover
    win32con = None
    win32gui = None


class CalmWorkspaceManager:
    """Identifies distracting windows, minimizes them safely (never closing), and restores them."""

    def __init__(self, event_bus: EventBus) -> None:
        self._event_bus = event_bus
        self._lock = threading.Lock()
        self._minimized_windows: list[dict[str, Any]] = []

    def analyze_distractions(
        self,
        *,
        keep_apps: list[str] | None = None,
        extra_keywords: list[str] | None = None,
    ) -> CalmAnalyzeResponse:
        """Scan open windows for distractions and suggest minimizing without closing unsaved work."""
        keep_set = {item.strip().lower() for item in (keep_apps or []) if item.strip()}
        keywords = list(DISTRACTING_TITLE_KEYWORDS) + [
            kw.strip().lower() for kw in (extra_keywords or []) if kw.strip()
        ]

        distracting: list[DistractingWindowItem] = []
        for win in enumerate_visible_windows():
            if win.get("is_minimized"):
                continue
            proc = str(win.get("process_name") or "").lower()
            title = str(win.get("title") or "")
            title_lower = title.lower()

            if proc in PROTECTED_SYSTEM_PROCESSES:
                continue
            if any(k in proc or k in title_lower for k in keep_set):
                continue

            reason: str | None = None
            if proc in DISTRACTING_PROCESS_NAMES:
                reason = f"Distracting application ({win.get('process_name')})"
            else:
                for kw in keywords:
                    if kw and kw in title_lower:
                        reason = f"Window title matches '{kw}'"
                        break

            if reason:
                distracting.append(
                    DistractingWindowItem(
                        hwnd=int(win["hwnd"]),
                        title=title,
                        process_name=str(win.get("process_name") or "unknown"),
                        reason=reason,
                        is_minimized=False,
                    )
                )

        with self._lock:
            prev_count = len(self._minimized_windows)

        if distracting:
            names = ", ".join(item.title for item in distracting[:3])
            if len(distracting) > 3:
                names += f", and {len(distracting) - 3} more"
            suggestion = (
                f"Found {len(distracting)} potentially distracting window(s): {names}. "
                "I can minimize them while keeping all unsaved work safe."
            )
            voice_prompt = (
                f"I noticed {len(distracting)} distracting windows open, including {distracting[0].title}. "
                "Would you like me to minimize them for you? Your unsaved work will stay completely safe."
            )
            recommended_action = {
                "action_type": "calm_minimize",
                "params": {"hwnds": [item.hwnd for item in distracting]},
            }
        else:
            suggestion = "Your workspace already looks calm and focused."
            voice_prompt = "Your workspace already looks calm, with no distracting windows open."
            recommended_action = None

        return CalmAnalyzeResponse(
            distracting_count=len(distracting),
            distracting_windows=distracting,
            previously_minimized_count=prev_count,
            unsaved_work_preserved=True,
            suggestion=suggestion,
            voice_prompt=voice_prompt,
            recommended_action=recommended_action,
            timestamp=format_utc(utc_now()),
        )

    def minimize_approved(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Minimize approved distracting windows using SW_MINIMIZE only (preserves unsaved work)."""
        params = params or {}
        if win32gui is None or win32con is None:
            return {
                "minimized_count": 0,
                "minimized_windows": [],
                "unsaved_work_preserved": True,
                "message": "Win32 window minimization is unavailable on this platform.",
            }

        raw_hwnds = params.get("hwnds")
        keep_apps = params.get("keep_apps")
        extra_keywords = params.get("distracting_keywords")

        if isinstance(raw_hwnds, list) and raw_hwnds:
            requested_hwnds = {int(h) for h in raw_hwnds}
            visible_by_hwnd = {int(w["hwnd"]): w for w in enumerate_visible_windows()}
            targets = [
                visible_by_hwnd[h]
                for h in requested_hwnds
                if h in visible_by_hwnd
                and str(visible_by_hwnd[h].get("process_name") or "").lower() not in PROTECTED_SYSTEM_PROCESSES
                and not visible_by_hwnd[h].get("is_minimized")
            ]
        else:
            analysis = self.analyze_distractions(
                keep_apps=keep_apps if isinstance(keep_apps, list) else None,
                extra_keywords=extra_keywords if isinstance(extra_keywords, list) else None,
            )
            targets = [item.model_dump() for item in analysis.distracting_windows]

        minimized_now: list[dict[str, Any]] = []
        for win in targets:
            hwnd = int(win["hwnd"])
            if not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
                continue
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
            entry = {
                "hwnd": hwnd,
                "title": win["title"],
                "process_name": win["process_name"],
                "minimized_at": format_utc(utc_now()),
            }
            minimized_now.append(entry)

        if minimized_now:
            with self._lock:
                existing_hwnds = {int(w["hwnd"]) for w in self._minimized_windows}
                for item in minimized_now:
                    if int(item["hwnd"]) not in existing_hwnds:
                        self._minimized_windows.append(item)

        voice_msg = (
            f"Minimized {len(minimized_now)} distracting window(s). Your unsaved work is preserved."
            if minimized_now
            else "No distracting windows needed minimizing. Your workspace is calm."
        )
        self._event_bus.emit(
            event_type="calm_minimized",
            category="calm_workspace",
            message=voice_msg,
            voice_text=voice_msg,
            data={"minimized_count": len(minimized_now)},
        )

        return {
            "minimized_count": len(minimized_now),
            "minimized_windows": minimized_now,
            "unsaved_work_preserved": True,
            "voice_prompt": voice_msg,
        }

    def restore_previous(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Restore windows previously minimized by Calm Workspace Mode."""
        params = params or {}
        if win32gui is None or win32con is None:
            return {
                "restored_count": 0,
                "restored_windows": [],
                "message": "Win32 window restoration is unavailable on this platform.",
            }

        requested_hwnds = params.get("hwnds")
        filter_set = {int(h) for h in requested_hwnds} if isinstance(requested_hwnds, list) and requested_hwnds else None

        with self._lock:
            to_restore = [
                w for w in self._minimized_windows
                if filter_set is None or int(w["hwnd"]) in filter_set
            ]
            remaining = [
                w for w in self._minimized_windows
                if filter_set is not None and int(w["hwnd"]) not in filter_set
            ]
            self._minimized_windows = remaining

        restored: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for entry in to_restore:
            hwnd = int(entry["hwnd"])
            if not win32gui.IsWindow(hwnd):
                skipped.append(entry)
                continue
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            restored.append(entry)

        voice_msg = (
            f"Restored {len(restored)} previously minimized window(s)."
            if restored
            else "There were no previously minimized Calm Workspace windows to restore."
        )
        self._event_bus.emit(
            event_type="calm_restored",
            category="calm_workspace",
            message=voice_msg,
            voice_text=voice_msg,
            data={"restored_count": len(restored), "skipped_count": len(skipped)},
        )

        return {
            "restored_count": len(restored),
            "restored_windows": restored,
            "skipped_closed_count": len(skipped),
            "voice_prompt": voice_msg,
        }

    def state_summary(self) -> dict[str, Any]:
        """Return summary of tracked Calm Workspace state."""
        with self._lock:
            tracked = list(self._minimized_windows)
        return {
            "minimized_count": len(tracked),
            "minimized_titles": [w["title"] for w in tracked],
            "unsaved_work_preserved": True,
        }
