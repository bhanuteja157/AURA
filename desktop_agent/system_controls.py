"""Extended Windows system monitoring and accessibility-first automation controls.

Preserves safety boundaries:
  - CPU, RAM, battery, storage telemetry (read-only via psutil)
  - Reversible window management (Win32 / PyWinAuto UIA)
  - System volume adjustment via Windows multimedia commands (zero coordinate clicks)
  - Strictly allowlisted UIA / keyboard interactions on approved apps (no shell shortcuts)
"""

from __future__ import annotations

import ctypes
import re
from pathlib import Path
from typing import Any

import psutil

from desktop_agent.config import APPROVED_APPS
from desktop_agent.safety import SafetyPolicyError, resolve_app_key

try:
    import win32con
    import win32gui
    import win32process
except ImportError:  # pragma: no cover
    win32con = None
    win32gui = None
    win32process = None

try:
    from pywinauto import Desktop as UIADesktop
except ImportError:  # pragma: no cover
    UIADesktop = None


_BLOCKED_KEY_COMBOS = (
    "win+r",
    "alt+f4",
    "ctrl+alt+del",
    "ctrl+shift+esc",
    "win+x",
)
_SHELL_SHORTCUT_RE = re.compile(r"[;&|`$<>]")

# Windows WM_APPCOMMAND constants for system audio control
_HWND_BROADCAST = 0xFFFF
_WM_APPCOMMAND = 0x0319
_APPCOMMAND_VOLUME_MUTE = 0x80000
_APPCOMMAND_VOLUME_DOWN = 0x90000
_APPCOMMAND_VOLUME_UP = 0xA0000


def get_system_telemetry(target_path: Path | None = None) -> dict[str, Any]:
    """Return real CPU, RAM, battery, and storage metrics via psutil."""
    cpu_percent = psutil.cpu_percent(interval=0.05)
    vm = psutil.virtual_memory()
    disk_root = str((target_path or Path.cwd()).anchor or Path.cwd())
    disk = psutil.disk_usage(disk_root)

    battery_obj = None
    try:
        battery_obj = psutil.sensors_battery()
    except Exception:
        battery_obj = None

    battery_info = (
        {
            "available": True,
            "percent": round(float(battery_obj.percent), 1),
            "power_plugged": bool(battery_obj.power_plugged),
            "secs_left": (
                None if battery_obj.secsleft in (-1, -2, None) else int(battery_obj.secsleft)
            ),
        }
        if battery_obj is not None
        else {"available": False, "percent": None, "power_plugged": None, "secs_left": None}
    )

    return {
        "cpu_percent": round(float(cpu_percent), 1),
        "cpu_count_logical": psutil.cpu_count(logical=True),
        "memory": {
            "total_gb": round(vm.total / (1024**3), 2),
            "available_gb": round(vm.available / (1024**3), 2),
            "used_gb": round(vm.used / (1024**3), 2),
            "percent": round(float(vm.percent), 1),
        },
        "battery": battery_info,
        "storage": {
            "drive": disk_root,
            "total_gb": round(disk.total / (1024**3), 2),
            "free_gb": round(disk.free / (1024**3), 2),
            "percent": round(float(disk.percent), 1),
        },
    }


def adjust_volume(
    *,
    action: str = "step_down",
    steps: int = 2,
) -> dict[str, Any]:
    """Adjust system audio volume safely via Windows WM_APPCOMMAND without clicking."""
    steps = max(1, min(int(steps), 10))
    if action not in ("mute_toggle", "step_up", "step_down"):
        raise SafetyPolicyError(
            "Unsupported volume action. Use 'mute_toggle', 'step_up', or 'step_down'.",
            code="INVALID_VOLUME_ACTION",
            status_code=400,
        )

    if not hasattr(ctypes, "windll"):
        return {"applied": False, "reason": "Windows audio API unavailable on non-Windows host."}

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow() or _HWND_BROADCAST

    cmd = (
        _APPCOMMAND_VOLUME_MUTE
        if action == "mute_toggle"
        else (_APPCOMMAND_VOLUME_UP if action == "step_up" else _APPCOMMAND_VOLUME_DOWN)
    )
    count = 1 if action == "mute_toggle" else steps
    for _ in range(count):
        user32.SendMessageW(hwnd, _WM_APPCOMMAND, hwnd, cmd)

    return {
        "applied": True,
        "action": action,
        "steps": count,
        "method": "win32_wm_appcommand",
    }


def manage_window(
    target: str | None,
    *,
    operation: str = "maximize",
    hwnd: int | None = None,
) -> dict[str, Any]:
    """Perform safe Win32 window state transitions (maximize, restore, minimize, focus)."""
    if operation not in ("maximize", "restore", "minimize", "focus"):
        raise SafetyPolicyError(
            "Unsupported window operation. Use 'maximize', 'restore', 'minimize', or 'focus'.",
            code="INVALID_WINDOW_OPERATION",
            status_code=400,
        )
    if win32gui is None or win32con is None:
        return {"applied": False, "reason": "pywin32 window APIs unavailable."}

    matched_hwnd = hwnd
    matched_title = ""
    if matched_hwnd is None:
        if not target or not target.strip():
            matched_hwnd = win32gui.GetForegroundWindow()
            matched_title = win32gui.GetWindowText(matched_hwnd).strip() if matched_hwnd else ""
        else:
            needle = target.strip().lower()
            candidates: list[tuple[int, str]] = []

            def _enum_cb(h: int, _: Any) -> None:
                if win32gui.IsWindowVisible(h):
                    t = (win32gui.GetWindowText(h) or "").strip()
                    if t and needle in t.lower():
                        candidates.append((h, t))

            win32gui.EnumWindows(_enum_cb, None)
            if not candidates:
                raise SafetyPolicyError(
                    f"No open visible window matching '{target}' found.",
                    code="WINDOW_NOT_FOUND",
                    status_code=404,
                )
            matched_hwnd, matched_title = candidates[0]
    else:
        if not win32gui.IsWindow(matched_hwnd):
            raise SafetyPolicyError(
                f"Window handle {matched_hwnd} is not valid.",
                code="WINDOW_NOT_FOUND",
                status_code=404,
            )
        matched_title = (win32gui.GetWindowText(matched_hwnd) or "").strip()

    if operation == "maximize":
        win32gui.ShowWindow(matched_hwnd, win32con.SW_MAXIMIZE)
    elif operation == "minimize":
        win32gui.ShowWindow(matched_hwnd, win32con.SW_MINIMIZE)
    elif operation == "restore":
        win32gui.ShowWindow(matched_hwnd, win32con.SW_RESTORE)
    elif operation == "focus":
        win32gui.ShowWindow(matched_hwnd, win32con.SW_RESTORE)
        try:
            win32gui.SetForegroundWindow(matched_hwnd)
        except Exception:
            pass

    return {
        "applied": True,
        "operation": operation,
        "hwnd": int(matched_hwnd),
        "title": matched_title,
    }


def interact_approved_ui(
    *,
    app_name: str,
    control_name: str | None = None,
    type_text: str | None = None,
    key_combo: str | None = None,
) -> dict[str, Any]:
    """Accessibility-first UI interaction strictly restricted to approved apps.

    Prefers PyWinAuto UIA control invocation over coordinate clicking and
    blocks destructive shortcuts or shell characters.
    """
    canonical_app = resolve_app_key(app_name)
    if key_combo:
        lowered = key_combo.strip().lower().replace(" ", "")
        if any(bad in lowered for bad in _BLOCKED_KEY_COMBOS):
            raise SafetyPolicyError(
                f"Shortcut '{key_combo}' is blocked for desktop safety.",
                code="BLOCKED_SHORTCUT",
                status_code=403,
            )
    if type_text and _SHELL_SHORTCUT_RE.search(type_text):
        raise SafetyPolicyError(
            "Text input contains disallowed shell metacharacters.",
            code="UNSAFE_UI_INPUT",
            status_code=403,
        )

    proc_names = {p.lower() for p in APPROVED_APPS[canonical_app]["process_names"]}  # type: ignore[index]
    if UIADesktop is None or win32gui is None:
        return {
            "executed": False,
            "app": canonical_app,
            "method": "uia_unavailable",
            "reason": "PyWinAuto UIA backend is unavailable in this environment.",
        }

    # Find matching top-level window handle owned by approved process
    target_hwnd = None
    target_title = ""

    def _find_cb(h: int, _: Any) -> None:
        nonlocal target_hwnd, target_title
        if target_hwnd is not None or not win32gui.IsWindowVisible(h):
            return
        title = (win32gui.GetWindowText(h) or "").strip()
        if not title:
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(h)
            pname = psutil.Process(pid).name().lower()
        except Exception:
            pname = ""
        if pname in proc_names or canonical_app in title.lower():
            target_hwnd = h
            target_title = title

    win32gui.EnumWindows(_find_cb, None)
    if target_hwnd is None:
        raise SafetyPolicyError(
            f"Approved app '{canonical_app}' does not have an active visible window to interact with.",
            code="APP_WINDOW_NOT_OPEN",
            status_code=404,
        )

    desk = UIADesktop(backend="uia")
    win = desk.window(handle=target_hwnd)
    actions_taken: list[str] = []

    if control_name:
        ctrl = win.child_window(title_re=f".*{re.escape(control_name.strip())}.*")
        ctrl.wait("visible", timeout=2.5)
        ctrl.invoke()
        actions_taken.append(f"uia_invoke:{control_name}")

    if type_text is not None:
        # Type literal text safely using set_edit_text / type_keys with pause=0.01
        safe_txt = type_text[:500]
        try:
            edit = win.child_window(control_type="Edit")
            if edit.exists(timeout=1.0):
                edit.type_keys(safe_txt, with_spaces=True, pause=0.01)
            else:
                win.type_keys(safe_txt, with_spaces=True, pause=0.01)
        except Exception:
            win.type_keys(safe_txt, with_spaces=True, pause=0.01)
        actions_taken.append("uia_type_text")

    return {
        "executed": True,
        "app": canonical_app,
        "hwnd": int(target_hwnd),
        "title": target_title,
        "actions_taken": actions_taken,
        "method": "pywinauto_uia",
    }
