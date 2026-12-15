"""Cognitive Offloading: inspect approved assignments, detect pending work, and create 15-min study plans."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from desktop_agent.config import SUPPORTED_DOCUMENT_EXTENSIONS, DesktopAgentSettings
from desktop_agent.events import EventBus
from desktop_agent.intelligence import DesktopIntelligence
from desktop_agent.safety import SafetyPolicyError, resolve_approved_path

_DEADLINE_RE = re.compile(
    r"(?i)\b(?:due(?:\s+date)?|deadline|submit\s+by|submission)\s*[:\-]?\s*([A-Za-z0-9,/\- ]{4,40})"
)
_UNCHECKED_RE = re.compile(r"^\s*(?:[-*]|\d+[.)])?\s*\[\s\]\s*(.+)$")
_CHECKED_RE = re.compile(r"^\s*(?:[-*]|\d+[.)])?\s*\[[xX]\]\s*(.+)$")
_TODO_RE = re.compile(r"^(?:[-*]|\d+[.)])?\s*(?:TODO|PENDING|ACTION|TASK|REQUIREMENT)\s*[:\-]\s*(.+)$", re.IGNORECASE)
_NUMBERED_OR_BULLET_RE = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+(.+)$")
_ACTION_LEAD_RE = re.compile(
    r"^(?:implement|write|create|build|design|analyze|complete|submit|review|prepare|solve|test|read|outline|draft|verify|research|summarize)\b",
    re.IGNORECASE,
)


def _extract_pending_and_deadlines(text: str, filename: str) -> tuple[list[str], list[str]]:
    """Extract unchecked tasks, action items, and deadline hints from document text."""
    deadlines: list[str] = []
    pending: list[str] = []
    seen_pending: set[str] = set()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        for match in _DEADLINE_RE.finditer(stripped):
            hint = match.group(1).strip(" .;")
            if hint and hint not in deadlines:
                deadlines.append(hint)

        if _CHECKED_RE.match(stripped):
            continue

        candidate: str | None = None
        m_unchecked = _UNCHECKED_RE.match(stripped)
        m_todo = _TODO_RE.match(stripped)
        m_bullet = _NUMBERED_OR_BULLET_RE.match(stripped)

        if m_unchecked:
            candidate = m_unchecked.group(1).strip()
        elif m_todo:
            candidate = m_todo.group(1).strip()
        elif m_bullet:
            text_part = m_bullet.group(1).strip()
            if len(text_part) >= 6:
                candidate = text_part
        elif _ACTION_LEAD_RE.match(stripped) and len(stripped) <= 220:
            candidate = stripped

        if candidate:
            normalized = candidate.rstrip(".")
            key = normalized.lower()
            if key not in seen_pending:
                seen_pending.add(key)
                pending.append(normalized)

    if not pending:
        pending = [
            f"Skim '{filename}' and highlight key questions or deliverables",
            f"Draft core responses/notes for '{filename}'",
            f"Review and polish output for '{filename}'",
        ]

    return pending, deadlines


def _chunk_into_15_min_activities(pending_items: list[str]) -> list[dict[str, Any]]:
    """Break pending work into manageable 15-minute micro-activities."""
    activities: list[dict[str, Any]] = []
    step_num = 1

    # Always open with a low-friction 15-minute orientation block if > 1 item.
    if len(pending_items) > 1:
        activities.append(
            {
                "step": step_num,
                "duration_minutes": 15,
                "title": "Quick orientation & materials setup",
                "detail": "Skim requirements, open needed references, and pick just the first tiny win.",
            }
        )
        step_num += 1

    for item in pending_items:
        words = item.split()
        if len(words) > 18:
            mid = len(words) // 2
            part1 = " ".join(words[:mid])
            part2 = " ".join(words[mid:])
            activities.append(
                {
                    "step": step_num,
                    "duration_minutes": 15,
                    "title": f"Start: {part1}...",
                    "detail": f"First 15-minute pass focusing on: {part1}",
                }
            )
            step_num += 1
            activities.append(
                {
                    "step": step_num,
                    "duration_minutes": 15,
                    "title": f"Continue: ...{part2}",
                    "detail": f"Second 15-minute pass completing: {part2}",
                }
            )
            step_num += 1
        else:
            activities.append(
                {
                    "step": step_num,
                    "duration_minutes": 15,
                    "title": item,
                    "detail": f"Focus gently for 15 minutes on: {item}",
                }
            )
            step_num += 1

    activities.append(
        {
            "step": step_num,
            "duration_minutes": 15,
            "title": "Gentle review & wrap-up check",
            "detail": "Check formatting, verify requirements are met, and save progress.",
        }
    )
    return activities


class CognitiveOffloader:
    """Reads approved documents non-destructively and generates 15-minute study artifacts."""

    def __init__(
        self,
        settings: DesktopAgentSettings,
        intelligence: DesktopIntelligence,
        event_bus: EventBus,
    ) -> None:
        self._settings = settings
        self._intelligence = intelligence
        self._event_bus = event_bus

    def _collect_documents(
        self,
        target: str | None,
        params: dict[str, Any],
    ) -> tuple[list[Path], str]:
        """Resolve approved document paths without altering any source files."""
        doc_paths: list[Path] = []
        raw_files = params.get("files")

        if isinstance(raw_files, list) and raw_files:
            for item in raw_files:
                resolved = resolve_approved_path(str(item), self._settings, expect_file=True)
                if resolved not in doc_paths:
                    doc_paths.append(resolved)
            source_label = f"{len(doc_paths)} selected document(s)"
            return doc_paths, source_label

        if not target:
            raise SafetyPolicyError(
                "Provide an approved folder or document path for cognitive offloading.",
                code="INVALID_PATH",
                status_code=400,
            )

        resolved_target = resolve_approved_path(target, self._settings)
        if resolved_target.is_file():
            doc = resolve_approved_path(str(resolved_target), self._settings, expect_file=True)
            return [doc], doc.name

        if resolved_target.is_dir():
            listing = self._intelligence.inspect_folder(str(resolved_target), {"limit": 20})
            for entry in listing["entries"]:
                if entry["type"] == "file" and entry["supported_document"]:
                    doc_paths.append(Path(entry["path"]))
                if len(doc_paths) >= 5:
                    break
            if not doc_paths:
                raise SafetyPolicyError(
                    f"No supported assignment documents ({', '.join(SUPPORTED_DOCUMENT_EXTENSIONS)}) found in '{resolved_target}'.",
                    code="NO_DOCUMENTS_FOUND",
                    status_code=404,
                )
            return doc_paths, resolved_target.name

        raise SafetyPolicyError(
            f"Path does not exist: {resolved_target}",
            code="PATH_NOT_FOUND",
            status_code=404,
        )

    def offload(self, target: str | None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Analyze selected documents read-only and create non-destructive study plan, schedule, and notes."""
        params = params or {}
        doc_paths, source_label = self._collect_documents(target, params)

        all_pending: list[str] = []
        all_deadlines: list[str] = []
        analyzed_docs: list[dict[str, Any]] = []

        for doc_path in doc_paths:
            doc_data = self._intelligence.read_document(str(doc_path), {"max_chars": 8000})
            pending, deadlines = _extract_pending_and_deadlines(
                doc_data["content"], doc_data["filename"]
            )
            for item in pending:
                if item not in all_pending:
                    all_pending.append(item)
            for dl in deadlines:
                if dl not in all_deadlines:
                    all_deadlines.append(dl)
            analyzed_docs.append(
                {
                    "filename": doc_data["filename"],
                    "file_path": doc_data["file_path"],
                    "pending_count": len(pending),
                    "deadlines": deadlines,
                }
            )

        activities = _chunk_into_15_min_activities(all_pending)
        total_minutes = len(activities) * 15
        plan_title = str(params.get("title") or f"Cognitive Offload Plan - {source_label}")
        course = str(params.get("course") or "Coursework")
        due_date = all_deadlines[0] if all_deadlines else str(params.get("due_date") or "TBD")

        # Generate non-destructive artifacts in workspace_dir only (originals untouched).
        checklist_items = [
            f"[15 min] {act['title']} — {act['detail']}" for act in activities
        ]
        plan_result = self._intelligence.create_assignment_plan(
            plan_title,
            {
                "course": course,
                "due_date": due_date,
                "tasks": checklist_items,
                "notes": "Broken into 15-minute activities by AURA Cognitive Offloading. Original assignment files were not modified.",
                "open_in_notepad": bool(params.get("open_in_notepad", False)),
            },
        )

        schedule_blocks = [
            f"Step {act['step']}: {act['title']}" for act in activities
        ]
        schedule_result = self._intelligence.create_study_schedule(
            f"15-Min Schedule - {source_label}",
            {
                "subjects": schedule_blocks,
                "focus_minutes": 15,
                "break_minutes": 5,
                "wellness_note": "Each activity is capped at 15 minutes. After 2-3 blocks, take a 5-minute rest.",
            },
        )

        note_lines = [
            f"Analyzed {len(analyzed_docs)} file(s): {', '.join(d['filename'] for d in analyzed_docs)}.",
            f"Detected deadlines: {', '.join(all_deadlines) if all_deadlines else 'None explicitly stated'}.",
            "",
            "### Pending Work Identified",
            *[f"- {item}" for item in all_pending],
        ]
        note_result = self._intelligence.create_note(
            f"Summary Notes - {source_label}",
            {
                "content": "\n".join(note_lines),
                "tags": ["cognitive-offload", "study-support"],
            },
        )

        voice_msg = (
            f"I reviewed {len(analyzed_docs)} assignment file(s) without changing any originals. "
            f"I found {len(all_pending)} pending task(s) and organized them into {len(activities)} calm 15-minute activities "
            f"with a study plan and schedule saved in your AURA workspace."
        )
        self._event_bus.emit(
            event_type="cognitive_offload_completed",
            category="cognitive_offloading",
            message=voice_msg,
            voice_text=voice_msg,
            data={
                "documents_analyzed": len(analyzed_docs),
                "pending_count": len(all_pending),
                "activity_count": len(activities),
                "total_minutes": total_minutes,
            },
        )

        return {
            "source_files_untouched": True,
            "analyzed_documents": analyzed_docs,
            "deadlines": all_deadlines,
            "pending_work": all_pending,
            "activity_duration_minutes": 15,
            "activities": activities,
            "total_estimated_minutes": total_minutes,
            "generated_artifacts": {
                "assignment_plan": plan_result["file_path"],
                "study_schedule": schedule_result["file_path"],
                "summary_note": note_result["file_path"],
            },
            "voice_prompt": voice_msg,
        }
