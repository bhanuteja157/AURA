"""Night Wind-Down: local-time bedtime recommendations, safe brightness dimming, and reversibility."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Callable, Protocol

from desktop_agent.calm_workspace import CalmWorkspaceManager
from desktop_agent.config import (
    DEFAULT_NIGHT_END_HOUR,
    DEFAULT_NIGHT_START_HOUR,
    DEFAULT_WINDDOWN_BRIGHTNESS,
    MIN_SAFE_BRIGHTNESS,
)
from desktop_agent.events import EventBus
from desktop_agent.safety import format_utc, utc_now
from desktop_agent.schemas import WindDownCheckResponse


class BrightnessBackend(Protocol):
    """Protocol allowing clean testing or WMI monitor brightness access."""

    def get_brightness(self) -> tuple[bool, int | None, str | None]:
        ...

    def set_brightness(self, level: int) -> tuple[bool, str | None]:
        ...


class WindowsWmiBrightnessBackend:
    """Pure-Python WMI monitor brightness reader/setter via pywin32 COM."""

    def get_brightness(self) -> tuple[bool, int | None, str | None]:
        try:
            import pythoncom
            import win32com.client
        except ImportError:
            return False, None, "pywin32 COM support unavailable."

        pythoncom.CoInitialize()
        wmi = None
        instances = None
        try:
            wmi = win32com.client.GetObject(r"winmgmts:\\.\root\WMI")
            instances = list(wmi.InstancesOf("WmiMonitorBrightness"))
            if not instances:
                return False, None, "Display does not expose WmiMonitorBrightness."
            brightness_val = int(instances[0].CurrentBrightness)
            return True, brightness_val, None
        except Exception as exc:
            return False, None, str(exc)
        finally:
            instances = None
            wmi = None
            pythoncom.CoUninitialize()

    def set_brightness(self, level: int) -> tuple[bool, str | None]:
        try:
            import pythoncom
            import win32com.client
        except ImportError:
            return False, "pywin32 COM support unavailable."

        bounded = max(MIN_SAFE_BRIGHTNESS, min(100, int(level)))
        pythoncom.CoInitialize()
        wmi = None
        methods = None
        try:
            wmi = win32com.client.GetObject(r"winmgmts:\\.\root\WMI")
            methods = list(wmi.InstancesOf("WmiMonitorBrightnessMethods"))
            if not methods:
                return False, "Display does not expose WmiMonitorBrightnessMethods."
            methods[0].WmiSetBrightness(1, bounded)
            return True, None
        except Exception as exc:
            return False, str(exc)
        finally:
            methods = None
            wmi = None
            pythoncom.CoUninitialize()


class NightWindDownManager:
    """Manages local-time detection, bedtime guidance, and reversible wind-down changes."""

    def __init__(
        self,
        calm_manager: CalmWorkspaceManager,
        event_bus: EventBus,
        *,
        local_now_fn: Callable[[], datetime] | None = None,
        brightness_backend: BrightnessBackend | None = None,
    ) -> None:
        self._calm = calm_manager
        self._event_bus = event_bus
        self._local_now_fn = local_now_fn or (lambda: datetime.now().astimezone())
        self._brightness = brightness_backend or WindowsWmiBrightnessBackend()
        self._lock = threading.Lock()
        self._previous_brightness: int | None = None
        self._brightness_modified = False
        self._minimized_during_winddown = False
        self._winddown_active = False

    def is_night_hour(
        self,
        hour: int,
        *,
        night_start_hour: int = DEFAULT_NIGHT_START_HOUR,
        night_end_hour: int = DEFAULT_NIGHT_END_HOUR,
    ) -> bool:
        """Return True if local hour falls in the evening/night wind-down window."""
        if night_start_hour > night_end_hour:
            return hour >= night_start_hour or hour < night_end_hour
        return night_start_hour <= hour < night_end_hour

    def check_winddown(
        self,
        *,
        night_start_hour: int = DEFAULT_NIGHT_START_HOUR,
        night_end_hour: int = DEFAULT_NIGHT_END_HOUR,
    ) -> WindDownCheckResponse:
        """Check local time, brightness support, and distracting windows without changing anything."""
        local_dt = self._local_now_fn()
        hour = local_dt.hour
        is_night = self.is_night_hour(
            hour,
            night_start_hour=night_start_hour,
            night_end_hour=night_end_hour,
        )
        supported, current_brightness, _ = self._brightness.get_brightness()
        calm_analysis = self._calm.analyze_distractions()

        recommendations = [
            "Wrap up active study tasks and capture tomorrow's top priority in a short note.",
            "Minimize stimulating chat, video, or social media windows (unsaved work stays safe).",
            "Take a screen-free 10-minute breathing or hydration break before sleep.",
        ]
        if supported and current_brightness is not None and current_brightness > DEFAULT_WINDDOWN_BRIGHTNESS:
            recommendations.insert(
                0,
                f"Lower display brightness from {current_brightness}% to {DEFAULT_WINDDOWN_BRIGHTNESS}% (fully reversible).",
            )

        if is_night:
            display_text = (
                f"It's {local_dt.strftime('%I:%M %p').lstrip('0')} locally — a gentle time to wind down for rest."
            )
            voice_prompt = (
                f"It is {local_dt.strftime('%I:%M %p').lstrip('0')}. "
                "Would you like to start Night Wind-Down? I can safely minimize distracting windows"
                + (
                    f" and dim your screen from {current_brightness}% to {DEFAULT_WINDDOWN_BRIGHTNESS}%."
                    if supported and current_brightness is not None
                    else "."
                )
            )
        else:
            display_text = (
                f"Local time is {local_dt.strftime('%I:%M %p').lstrip('0')}. "
                "Night Wind-Down is ready anytime you want a calmer screen."
            )
            voice_prompt = (
                f"It is {local_dt.strftime('%I:%M %p').lstrip('0')}. "
                "Night Wind-Down is optional right now, or I can apply it whenever you ask."
            )

        with self._lock:
            active = self._winddown_active

        return WindDownCheckResponse(
            local_time=local_dt.strftime("%Y-%m-%d %H:%M:%S"),
            local_hour=hour,
            is_night_time=is_night,
            brightness_supported=supported,
            current_brightness=current_brightness,
            recommended_brightness=DEFAULT_WINDDOWN_BRIGHTNESS if supported else None,
            distracting_windows=calm_analysis.distracting_windows,
            bedtime_recommendations=recommendations,
            reversible=True,
            consent_required=True,
            voice_prompt=voice_prompt,
            display_text=display_text,
            winddown_active=active,
            timestamp=format_utc(utc_now()),
        )

    def apply_winddown(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Apply consent-based, reversible Night Wind-Down (brightness + optional distraction minimize)."""
        params = params or {}
        target_brightness = int(params.get("target_brightness", DEFAULT_WINDDOWN_BRIGHTNESS))
        target_brightness = max(MIN_SAFE_BRIGHTNESS, min(100, target_brightness))
        minimize_distractions = bool(params.get("minimize_distractions", True))

        supported, current_brightness, err = self._brightness.get_brightness()
        brightness_adjusted = False
        brightness_message = "Brightness adjustment skipped."

        if supported:
            with self._lock:
                if not self._brightness_modified and current_brightness is not None:
                    self._previous_brightness = current_brightness
            ok, set_err = self._brightness.set_brightness(target_brightness)
            if ok:
                brightness_adjusted = True
                with self._lock:
                    self._brightness_modified = True
                brightness_message = f"Dimmed brightness to {target_brightness}%."
            else:
                brightness_message = f"Brightness adjustment not supported ({set_err})."
        else:
            brightness_message = f"Brightness control unavailable on this display ({err})."

        minimize_result: dict[str, Any] = {"minimized_count": 0, "minimized_windows": []}
        if minimize_distractions:
            minimize_result = self._calm.minimize_approved(params)
            if minimize_result.get("minimized_count", 0) > 0:
                with self._lock:
                    self._minimized_during_winddown = True

        with self._lock:
            self._winddown_active = True
            prev_brightness = self._previous_brightness

        voice_msg = (
            f"Night Wind-Down is active. {brightness_message} "
            f"Minimized {minimize_result.get('minimized_count', 0)} distracting window(s) while keeping your work safe."
        )
        self._event_bus.emit(
            event_type="winddown_applied",
            category="night_winddown",
            message=voice_msg,
            voice_text=voice_msg,
            data={
                "brightness_supported": supported,
                "brightness_adjusted": brightness_adjusted,
                "previous_brightness": prev_brightness,
                "target_brightness": target_brightness if brightness_adjusted else None,
                "minimized_count": minimize_result.get("minimized_count", 0),
            },
        )

        return {
            "winddown_active": True,
            "reversible": True,
            "brightness_supported": supported,
            "brightness_adjusted": brightness_adjusted,
            "previous_brightness": prev_brightness,
            "new_brightness": target_brightness if brightness_adjusted else current_brightness,
            "brightness_note": brightness_message,
            "minimized_count": minimize_result.get("minimized_count", 0),
            "minimized_windows": minimize_result.get("minimized_windows", []),
            "unsaved_work_preserved": True,
            "voice_prompt": voice_msg,
        }

    def revert_winddown(self) -> dict[str, Any]:
        """Revert previous Night Wind-Down brightness and restore minimized windows."""
        with self._lock:
            prev_brightness = self._previous_brightness
            was_brightness_modified = self._brightness_modified
            had_minimized = self._minimized_during_winddown

        brightness_restored = False
        brightness_note = "No brightness change to revert."
        if was_brightness_modified and prev_brightness is not None:
            ok, err = self._brightness.set_brightness(prev_brightness)
            if ok:
                brightness_restored = True
                brightness_note = f"Restored brightness to {prev_brightness}%."
            else:
                brightness_note = f"Could not restore brightness ({err})."

        restore_result: dict[str, Any] = {"restored_count": 0, "restored_windows": []}
        if had_minimized:
            restore_result = self._calm.restore_previous()

        with self._lock:
            self._previous_brightness = None
            self._brightness_modified = False
            self._minimized_during_winddown = False
            self._winddown_active = False

        voice_msg = (
            f"Night Wind-Down reverted. {brightness_note} "
            f"Restored {restore_result.get('restored_count', 0)} window(s)."
        )
        self._event_bus.emit(
            event_type="winddown_reverted",
            category="night_winddown",
            message=voice_msg,
            voice_text=voice_msg,
            data={
                "brightness_restored": brightness_restored,
                "restored_windows_count": restore_result.get("restored_count", 0),
            },
        )

        return {
            "winddown_active": False,
            "brightness_restored": brightness_restored,
            "restored_brightness": prev_brightness if brightness_restored else None,
            "brightness_note": brightness_note,
            "restored_windows_count": restore_result.get("restored_count", 0),
            "restored_windows": restore_result.get("restored_windows", []),
            "voice_prompt": voice_msg,
        }

    def state_summary(self) -> dict[str, Any]:
        """Return Night Wind-Down summary for /api/desktop/status."""
        with self._lock:
            return {
                "winddown_active": self._winddown_active,
                "brightness_modified": self._brightness_modified,
                "previous_brightness": self._previous_brightness,
            }
