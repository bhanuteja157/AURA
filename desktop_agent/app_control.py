"""Windows application and window control module for AURA Desktop Agent."""

from __future__ import annotations

import os
import shutil
import subprocess
import webbrowser
from pathlib import Path
from typing import Any

import psutil

from desktop_agent.config import APPROVED_APPS, DesktopAgentSettings
from desktop_agent.safety import SafetyPolicyError, resolve_app_key, resolve_approved_path, validate_website_url

try:
    import win32con
    import win32gui
    import win32process
except ImportError:  # pragma: no cover - Windows-specific dependencies
    win32con = None
    win32gui = None
    win32process = None


def _find_app_executable(app_key: str) -> list[str]:
    """Resolve safe executable invocation argv for an approved Windows application."""
    if app_key == "calculator":
        calc = shutil.which("calc.exe") or r"C:\Windows\System32\calc.exe"
        if Path(calc).exists():
            return [calc]
        raise SafetyPolicyError("Calculator executable not found.", code="APP_NOT_FOUND", status_code=404)

    if app_key == "notepad":
        notepad = shutil.which("notepad.exe") or r"C:\Windows\System32\notepad.exe"
        if Path(notepad).exists():
            return [notepad]
        raise SafetyPolicyError("Notepad executable not found.", code="APP_NOT_FOUND", status_code=404)

    if app_key == "explorer":
        explorer = shutil.which("explorer.exe") or r"C:\Windows\explorer.exe"
        if Path(explorer).exists():
            return [explorer]
        raise SafetyPolicyError("File Explorer executable not found.", code="APP_NOT_FOUND", status_code=404)

    if app_key == "chrome":
        candidates = [
            shutil.which("chrome"),
            shutil.which("chrome.exe"),
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        ]
        for candidate in candidates:
            if candidate and Path(candidate).exists():
                return [candidate]
        raise SafetyPolicyError(
            "Google Chrome executable was not found in standard Windows locations.",
            code="APP_NOT_FOUND",
            status_code=404,
        )

    if app_key == "vscode":
        candidates = [
            os.path.expandvars(r"%LocalAppData%\Programs\Microsoft VS Code\Code.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft VS Code\Code.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft VS Code\Code.exe"),
            shutil.which("Code.exe"),
            shutil.which("code"),
        ]
        for candidate in candidates:
            if candidate and Path(candidate).exists():
                return [candidate]
        raise SafetyPolicyError(
            "Visual Studio Code executable was not found in standard Windows locations.",
            code="APP_NOT_FOUND",
            status_code=404,
        )

    raise SafetyPolicyError(f"Unsupported app: {app_key}", code="UNAPPROVED_APPLICATION", status_code=403)


def _get_process_name(pid: int) -> str:
    """Safely look up process name by PID."""
    if pid <= 0:
        return "unknown"
    try:
        return psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return "unknown"


def enumerate_visible_windows() -> list[dict[str, Any]]:
    """Return metadata for visible top-level Windows desktop windows."""
    if win32gui is None or win32process is None:
        return []

    foreground_hwnd = win32gui.GetForegroundWindow()
    windows: list[dict[str, Any]] = []

    def _callback(hwnd: int, _extra: object) -> bool:
        if not win32gui.IsWindowVisible(hwnd):
            return True
        title = win32gui.GetWindowText(hwnd).strip()
        if not title:
            return True
        # Skip tool windows or Program Manager desktop shell noise.
        if title == "Program Manager":
            return True
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            rect = win32gui.GetWindowRect(hwnd)
            minimized = bool(win32gui.IsIconic(hwnd))
        except Exception:
            return True

        windows.append(
            {
                "hwnd": int(hwnd),
                "title": title,
                "pid": int(pid),
                "process_name": _get_process_name(int(pid)),
                "is_active": hwnd == foreground_hwnd,
                "is_minimized": minimized,
                "bounds": {
                    "left": rect[0],
                    "top": rect[1],
                    "right": rect[2],
                    "bottom": rect[3],
                },
            }
        )
        return True

    win32gui.EnumWindows(_callback, None)
    return windows


def _match_windows(target: str | None, hwnd: int | None = None) -> list[dict[str, Any]]:
    """Find matching visible windows by hwnd, process name, or title substring."""
    windows = enumerate_visible_windows()
    if hwnd is not None:
        return [w for w in windows if w["hwnd"] == hwnd]

    query = (target or "").strip().lower()
    if not query:
        return []

    # Check if query corresponds to an approved app alias.
    candidate_processes: set[str] = {query, f"{query}.exe"}
    for app_key, spec in APPROVED_APPS.items():
        aliases = spec["aliases"]  # type: ignore[index]
        if query == app_key or query in aliases:  # type: ignore[operator]
            for proc_name in spec["process_names"]:  # type: ignore[index]
                candidate_processes.add(str(proc_name).lower())

    exact_or_proc = [
        w
        for w in windows
        if w["process_name"].lower() in candidate_processes or w["title"].lower() == query
    ]
    if exact_or_proc:
        return exact_or_proc

    return [w for w in windows if query in w["title"].lower()]


class AppController:
    """Executes safe Windows application and window control actions."""

    def __init__(self, settings: DesktopAgentSettings) -> None:
        self._settings = settings

    def open_app(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Launch an approved Windows application."""
        app_key = resolve_app_key(target)
        argv = _find_app_executable(app_key)
        params = params or {}

        opened_target: str | None = None
        if "path" in params and params["path"] is not None:
            resolved_path = resolve_approved_path(str(params["path"]), self._settings)
            if app_key in ("notepad", "vscode", "explorer"):
                argv.append(str(resolved_path))
                opened_target = str(resolved_path)

        proc = subprocess.Popen(
            argv,
            shell=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {
            "app": app_key,
            "display_name": APPROVED_APPS[app_key]["display_name"],
            "executable": argv[0],
            "pid": proc.pid,
            "opened_target": opened_target,
        }

    def open_website(self, target: str | None) -> dict[str, Any]:
        """Open an approved HTTPS/HTTP URL in Chrome or the default browser."""
        url = validate_website_url(target)
        try:
            chrome_argv = _find_app_executable("chrome")
            proc = subprocess.Popen(
                [*chrome_argv, url],
                shell=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return {"url": url, "browser": "chrome", "pid": proc.pid}
        except SafetyPolicyError:
            opened = webbrowser.open(url, new=2)
            return {"url": url, "browser": "default", "opened": bool(opened)}

    def list_running_apps(self) -> dict[str, Any]:
        """Identify running desktop applications and visible windows."""
        windows = enumerate_visible_windows()
        approved_proc_map: dict[str, str] = {}
        for app_key, spec in APPROVED_APPS.items():
            for proc_name in spec["process_names"]:  # type: ignore[index]
                approved_proc_map[str(proc_name).lower()] = app_key

        running_approved: dict[str, dict[str, Any]] = {}
        active_processes: set[str] = set()
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = proc.info.get("name") or ""
                pid = proc.info.get("pid")
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
            if not name:
                continue
            active_processes.add(name)
            app_key = approved_proc_map.get(name.lower())
            if app_key:
                entry = running_approved.setdefault(
                    app_key,
                    {
                        "app": app_key,
                        "display_name": APPROVED_APPS[app_key]["display_name"],
                        "pids": [],
                    },
                )
                entry["pids"].append(pid)

        return {
            "window_count": len(windows),
            "windows": windows,
            "running_approved_apps": list(running_approved.values()),
            "total_process_count": len(active_processes),
        }

    def switch_window(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Focus/activate a running window by title, app name, or hwnd."""
        if win32gui is None or win32con is None:
            raise SafetyPolicyError("Win32 GUI automation unavailable.", code="PLATFORM_UNSUPPORTED", status_code=501)

        hwnd_param = (params or {}).get("hwnd")
        hwnd_val = int(hwnd_param) if hwnd_param is not None else None
        matches = _match_windows(target, hwnd=hwnd_val)
        if not matches:
            raise SafetyPolicyError(
                f"No visible window matched '{target or hwnd_val}'.",
                code="WINDOW_NOT_FOUND",
                status_code=404,
            )

        win = matches[0]
        hwnd = int(win["hwnd"])
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)

        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            # Fallback via SW_SHOW + BringWindowToTop when foreground lock prevents SetForegroundWindow.
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
            win32gui.BringWindowToTop(hwnd)

        return {"action": "switched", "window": win}

    def minimize_window(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Minimize a selected visible window."""
        if win32gui is None or win32con is None:
            raise SafetyPolicyError("Win32 GUI automation unavailable.", code="PLATFORM_UNSUPPORTED", status_code=501)

        hwnd_param = (params or {}).get("hwnd")
        hwnd_val = int(hwnd_param) if hwnd_param is not None else None
        matches = _match_windows(target, hwnd=hwnd_val)
        if not matches:
            raise SafetyPolicyError(
                f"No visible window matched '{target or hwnd_val}'.",
                code="WINDOW_NOT_FOUND",
                status_code=404,
            )

        win = matches[0]
        win32gui.ShowWindow(int(win["hwnd"]), win32con.SW_MINIMIZE)
        return {"action": "minimized", "window": win}

    def restore_window(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Restore a minimized or background window."""
        if win32gui is None or win32con is None:
            raise SafetyPolicyError("Win32 GUI automation unavailable.", code="PLATFORM_UNSUPPORTED", status_code=501)

        hwnd_param = (params or {}).get("hwnd")
        hwnd_val = int(hwnd_param) if hwnd_param is not None else None
        matches = _match_windows(target, hwnd=hwnd_val)
        if not matches:
            raise SafetyPolicyError(
                f"No visible window matched '{target or hwnd_val}'.",
                code="WINDOW_NOT_FOUND",
                status_code=404,
            )

        win = matches[0]
        hwnd = int(win["hwnd"])
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
        return {"action": "restored", "window": win}
