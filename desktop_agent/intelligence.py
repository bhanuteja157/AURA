"""Desktop intelligence capabilities: screenshots, active window, folder inspection, and study artifacts."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil
import pyautogui

from desktop_agent.app_control import AppController, _get_process_name
from desktop_agent.config import (
    MAX_DOCUMENT_BYTES,
    MAX_DOCUMENT_CHARS,
    MAX_FOLDER_ENTRIES,
    SUPPORTED_DOCUMENT_EXTENSIONS,
    DesktopAgentSettings,
)
from desktop_agent.safety import (
    SafetyPolicyError,
    format_utc,
    is_sensitive_path,
    resolve_approved_path,
    sanitize_filename_stem,
    utc_now,
)

try:
    import win32gui
    import win32process
except ImportError:  # pragma: no cover
    win32gui = None
    win32process = None


def _unique_workspace_file(directory: Path, stem: str, overwrite: bool = False) -> Path:
    """Create target directory and return a non-destructive .md file path."""
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / f"{stem}.md"
    if overwrite or not candidate.exists():
        return candidate
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return directory / f"{stem}_{stamp}.md"


class DesktopIntelligence:
    """Implements safe screen, window, folder, document, and study planning tools."""

    def __init__(self, settings: DesktopAgentSettings, app_controller: AppController) -> None:
        self._settings = settings
        self._app_controller = app_controller

    def capture_screenshot(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Capture a local PNG screenshot inside the gitignored screenshots folder."""
        params = params or {}
        self._settings.screenshots_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
        label = sanitize_filename_stem(
            str(params.get("label")) if params.get("label") else None,
            "aura_screenshot",
        )
        filename = f"{label}_{stamp}.png"
        target_path = (self._settings.screenshots_dir / filename).resolve()

        image = pyautogui.screenshot()
        image.save(str(target_path), format="PNG")
        width, height = image.size
        size_bytes = target_path.stat().st_size

        return {
            "file_path": str(target_path),
            "filename": filename,
            "width": width,
            "height": height,
            "size_bytes": size_bytes,
            "captured_at": format_utc(utc_now()),
        }

    def get_active_window(self) -> dict[str, Any]:
        """Identify the currently active foreground window on Windows."""
        if win32gui is None or win32process is None:
            return {"available": False, "title": None, "process_name": None}

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return {"available": True, "hwnd": None, "title": None, "process_name": None}

        title = win32gui.GetWindowText(hwnd).strip()
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        rect = win32gui.GetWindowRect(hwnd)
        return {
            "available": True,
            "hwnd": int(hwnd),
            "title": title,
            "pid": int(pid),
            "process_name": _get_process_name(int(pid)),
            "is_minimized": bool(win32gui.IsIconic(hwnd)),
            "bounds": {
                "left": rect[0],
                "top": rect[1],
                "right": rect[2],
                "bottom": rect[3],
            },
        }

    def inspect_folder(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """List non-sensitive entries inside an approved folder."""
        params = params or {}
        folder = resolve_approved_path(target, self._settings, expect_dir=True)
        include_hidden = bool(params.get("include_hidden", False))
        limit = min(int(params.get("limit", MAX_FOLDER_ENTRIES)), MAX_FOLDER_ENTRIES)

        entries: list[dict[str, Any]] = []
        skipped_sensitive = 0
        truncated = False

        for child in sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if not include_hidden and child.name.startswith("."):
                continue
            if is_sensitive_path(child):
                skipped_sensitive += 1
                continue
            if len(entries) >= limit:
                truncated = True
                break

            try:
                stat = child.stat()
                size_bytes = stat.st_size if child.is_file() else None
                modified_at = format_utc(datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc))
            except OSError:
                size_bytes = None
                modified_at = None

            ext = child.suffix.lower() if child.is_file() else ""
            entries.append(
                {
                    "name": child.name,
                    "path": str(child),
                    "type": "directory" if child.is_dir() else "file",
                    "extension": ext,
                    "supported_document": child.is_file() and ext in SUPPORTED_DOCUMENT_EXTENSIONS,
                    "size_bytes": size_bytes,
                    "modified_at": modified_at,
                }
            )

        return {
            "folder": str(folder),
            "entry_count": len(entries),
            "skipped_sensitive": skipped_sensitive,
            "truncated": truncated,
            "entries": entries,
        }

    def read_document(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Read text from a supported assignment document in an approved folder."""
        params = params or {}
        doc_path = resolve_approved_path(target, self._settings, expect_file=True)
        size_bytes = doc_path.stat().st_size
        if size_bytes > MAX_DOCUMENT_BYTES:
            raise SafetyPolicyError(
                f"Document exceeds maximum allowed size ({MAX_DOCUMENT_BYTES} bytes).",
                code="DOCUMENT_TOO_LARGE",
                status_code=413,
            )

        max_chars = min(int(params.get("max_chars", MAX_DOCUMENT_CHARS)), MAX_DOCUMENT_CHARS)
        ext = doc_path.suffix.lower()

        if ext in (".txt", ".md", ".csv", ".json", ".py"):
            content = doc_path.read_text(encoding="utf-8", errors="replace")
            page_count = None
        elif ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(doc_path))
            pages = [page.extract_text() or "" for page in reader.pages]
            content = "\n\n".join(pages).strip()
            page_count = len(reader.pages)
        elif ext == ".docx":
            from docx import Document

            document = Document(str(doc_path))
            content = "\n".join(p.text for p in document.paragraphs if p.text).strip()
            page_count = None
        else:
            raise SafetyPolicyError(
                f"Unsupported document format: {ext}",
                code="UNSUPPORTED_DOCUMENT_TYPE",
                status_code=400,
            )

        truncated = len(content) > max_chars
        excerpt = content[:max_chars]

        return {
            "file_path": str(doc_path),
            "filename": doc_path.name,
            "extension": ext,
            "size_bytes": size_bytes,
            "page_count": page_count,
            "character_count": len(content),
            "truncated": truncated,
            "content": excerpt,
        }

    def create_note(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Create a structured Markdown note inside the AURA workspace."""
        params = params or {}
        title = (target or str(params.get("title") or "AURA Note")).strip() or "AURA Note"
        body = str(params.get("content") or params.get("body") or "").strip()
        tags = params.get("tags") or []
        overwrite = bool(params.get("overwrite", False))

        stem = sanitize_filename_stem(title, "aura_note")
        file_path = _unique_workspace_file(self._settings.workspace_dir / "notes", stem, overwrite=overwrite)

        lines = [
            f"# {title}",
            "",
            f"- **Created:** {format_utc(utc_now())}",
        ]
        if isinstance(tags, list) and tags:
            lines.append(f"- **Tags:** {', '.join(str(t) for t in tags)}")
        lines.extend(["", "## Notes", "", body or "_No content provided._", ""])

        file_path.write_text("\n".join(lines), encoding="utf-8")

        opened = False
        if bool(params.get("open_in_notepad", False)):
            self._app_controller.open_app("notepad", {"path": str(file_path)})
            opened = True

        return {
            "artifact_type": "note",
            "title": title,
            "file_path": str(file_path),
            "opened_in_notepad": opened,
        }

    def create_study_schedule(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Generate a supportive, break-paced Markdown study schedule."""
        params = params or {}
        title = (target or str(params.get("title") or "Daily Study Schedule")).strip() or "Daily Study Schedule"
        raw_subjects = params.get("subjects") or params.get("topics") or ["Core Review", "Practice Problems"]
        if isinstance(raw_subjects, str):
            subjects = [s.strip() for s in raw_subjects.split(",") if s.strip()]
        elif isinstance(raw_subjects, list):
            subjects = [str(s).strip() for s in raw_subjects if str(s).strip()]
        else:
            subjects = ["Core Review"]

        focus_minutes = int(params.get("focus_minutes", 45))
        break_minutes = int(params.get("break_minutes", 10))
        start_time = str(params.get("start_time", "09:00"))
        wellness_note = str(
            params.get(
                "wellness_note",
                "Take short hydration and breathing breaks between blocks.",
            )
        )
        overwrite = bool(params.get("overwrite", False))

        stem = sanitize_filename_stem(title, "study_schedule")
        file_path = _unique_workspace_file(self._settings.workspace_dir / "schedules", stem, overwrite=overwrite)

        lines = [
            f"# {title}",
            "",
            f"- **Generated:** {format_utc(utc_now())}",
            f"- **Start Time:** {start_time}",
            f"- **Focus Block:** {focus_minutes} min | **Break:** {break_minutes} min",
            f"- **Wellness Reminder:** {wellness_note}",
            "",
            "## Study Blocks",
            "",
            "| Block | Topic / Subject | Focus | Rest |",
            "| --- | --- | --- | --- |",
        ]
        for idx, subject in enumerate(subjects, start=1):
            lines.append(f"| {idx} | {subject} | {focus_minutes} min | {break_minutes} min |")
        lines.append("")

        file_path.write_text("\n".join(lines), encoding="utf-8")

        opened = False
        if bool(params.get("open_in_notepad", False)):
            self._app_controller.open_app("notepad", {"path": str(file_path)})
            opened = True

        return {
            "artifact_type": "study_schedule",
            "title": title,
            "file_path": str(file_path),
            "block_count": len(subjects),
            "opened_in_notepad": opened,
        }

    def create_assignment_plan(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Generate a structured milestone-based Markdown assignment plan."""
        params = params or {}
        title = (target or str(params.get("title") or "Assignment Plan")).strip() or "Assignment Plan"
        course = str(params.get("course", "General")).strip()
        due_date = str(params.get("due_date", "TBD")).strip()
        raw_tasks = params.get("tasks") or params.get("milestones") or [
            "Read prompt & break down rubric requirements",
            "Gather references and outline sections",
            "Draft main solution / implementation",
            "Review, proofread, and verify submission format",
        ]
        if isinstance(raw_tasks, str):
            tasks = [t.strip() for t in raw_tasks.split(",") if t.strip()]
        elif isinstance(raw_tasks, list):
            tasks = [str(t).strip() for t in raw_tasks if str(t).strip()]
        else:
            tasks = ["Review requirements", "Complete draft", "Final check"]

        overwrite = bool(params.get("overwrite", False))
        stem = sanitize_filename_stem(title, "assignment_plan")
        file_path = _unique_workspace_file(self._settings.workspace_dir / "plans", stem, overwrite=overwrite)

        lines = [
            f"# {title}",
            "",
            f"- **Course:** {course}",
            f"- **Due Date:** {due_date}",
            f"- **Created:** {format_utc(utc_now())}",
            "",
            "## Actionable Checklist",
            "",
        ]
        for idx, task in enumerate(tasks, start=1):
            lines.append(f"- [ ] Step {idx}: {task}")

        notes = str(params.get("notes") or "").strip()
        if notes:
            lines.extend(["", "## Additional Notes", "", notes])
        lines.append("")

        file_path.write_text("\n".join(lines), encoding="utf-8")

        opened = False
        if bool(params.get("open_in_notepad", False)):
            self._app_controller.open_app("notepad", {"path": str(file_path)})
            opened = True

        return {
            "artifact_type": "assignment_plan",
            "title": title,
            "file_path": str(file_path),
            "task_count": len(tasks),
            "opened_in_notepad": opened,
        }

    def system_metrics(self) -> dict[str, Any]:
        """Return lightweight local CPU/memory telemetry via psutil."""
        mem = psutil.virtual_memory()
        return {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "memory_percent": mem.percent,
            "memory_available_mb": round(mem.available / (1024 * 1024), 1),
        }
