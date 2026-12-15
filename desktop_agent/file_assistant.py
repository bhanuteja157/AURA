"""Intelligent non-destructive file assistant scoped strictly to approved directories.

Supports PDF, DOCX, TXT, Markdown, CSV, JSON, and approved source code files
(.py, .java, .js, .ts, .jsx, .tsx, .c, .cpp, .sql, .yaml, .yml).
Never deletes or silently overwrites originals.
"""

from __future__ import annotations

import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from desktop_agent.config import DesktopAgentSettings, SUPPORTED_DOCUMENT_EXTENSIONS
from desktop_agent.intelligence import DesktopIntelligence
from desktop_agent.safety import (
    SafetyPolicyError,
    format_utc,
    is_sensitive_path,
    resolve_approved_path,
    sanitize_filename_stem,
)
from desktop_agent.screen_awareness import sanitize_untrusted_text

EXTENDED_CODE_EXTENSIONS: frozenset[str] = frozenset(
    {
        *SUPPORTED_DOCUMENT_EXTENSIONS,
        ".java",
        ".js",
        ".ts",
        ".jsx",
        ".tsx",
        ".c",
        ".cpp",
        ".h",
        ".sql",
        ".yaml",
        ".yml",
    }
)


def _iter_approved_roots(settings: DesktopAgentSettings) -> list[Path]:
    roots: list[Path] = []
    seen: set[str] = set()
    for p in [*settings.approved_dirs, settings.workspace_dir]:
        try:
            full = p.expanduser().resolve()
        except OSError:
            continue
        key = str(full).lower()
        if key not in seen and full.exists() and full.is_dir():
            seen.add(key)
            roots.append(full)
    return roots


def search_approved_files(
    settings: DesktopAgentSettings,
    *,
    query: str = "",
    folder: str | None = None,
    extensions: list[str] | None = None,
    recent_hours: int | None = None,
    limit: int = 25,
) -> dict[str, Any]:
    """Search approved folders by natural-language keywords, extensions, or modification recency."""
    roots = (
        [resolve_approved_path(folder, settings, expect_dir=True)]
        if folder
        else _iter_approved_roots(settings)
    )
    tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9_+#.-]+", query or "") if len(t) >= 2]
    # Ignore stop-words in natural queries like "find my java notes"
    stopwords = {"find", "my", "open", "the", "recent", "recently", "modified", "files", "file", "notes", "summarize", "this"}
    topic_tokens = [t for t in tokens if t not in stopwords] or tokens

    ext_filter = (
        {e.lower() if e.startswith(".") else f".{e.lower()}" for e in extensions}
        if extensions
        else None
    )
    cutoff = (
        datetime.now(timezone.utc) - timedelta(hours=max(1, recent_hours))
        if recent_hours
        else None
    )

    matches: list[dict[str, Any]] = []
    scanned = 0

    for root in roots:
        for item in root.rglob("*"):
            if scanned >= 2000:
                break
            if any(part.startswith(".") for part in item.relative_to(root).parts):
                continue
            if is_sensitive_path(item) or not item.is_file():
                continue
            scanned += 1
            ext = item.suffix.lower()
            if ext not in EXTENDED_CODE_EXTENSIONS:
                continue
            if ext_filter and ext not in ext_filter:
                continue

            try:
                stat = item.stat()
            except OSError:
                continue

            mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
            if cutoff and mtime < cutoff:
                continue

            name_l = item.name.lower()
            path_l = str(item).lower()
            score = 0
            if topic_tokens:
                hits = sum(1 for tok in topic_tokens if tok in name_l or tok in path_l)
                if hits == 0 and not recent_hours:
                    continue
                score += hits * 10
                if all(tok in name_l for tok in topic_tokens):
                    score += 15
            else:
                score += 1

            matches.append(
                {
                    "name": item.name,
                    "path": str(item),
                    "extension": ext,
                    "size_bytes": stat.st_size,
                    "modified_at": format_utc(mtime),
                    "score": score,
                    "_mtime": mtime.timestamp(),
                }
            )

    matches.sort(key=lambda m: (m["score"], m["_mtime"]), reverse=True)
    capped = matches[: max(1, min(limit, 100))]
    for m in capped:
        m.pop("_mtime", None)

    return {
        "query": query,
        "topic_tokens": topic_tokens,
        "count": len(capped),
        "files": capped,
    }


def _read_text_file_safe(path: Path, intelligence: DesktopIntelligence, max_chars: int = 8000) -> str:
    ext = path.suffix.lower()
    if ext in (".txt", ".md", ".csv", ".json", ".py", ".pdf", ".docx"):
        res = intelligence.read_document(str(path), {"max_chars": max_chars})
        return str(res.get("content") or "")
    if ext in EXTENDED_CODE_EXTENSIONS:
        raw = path.read_text(encoding="utf-8", errors="replace")
        return raw[:max_chars]
    raise SafetyPolicyError(
        f"Unsupported extension '{ext}'.",
        code="UNSUPPORTED_DOCUMENT_TYPE",
        status_code=400,
    )


def summarize_and_extract_topics(
    settings: DesktopAgentSettings,
    intelligence: DesktopIntelligence,
    *,
    file_path: str,
    create_revision_doc: bool = False,
    topic_label: str | None = None,
) -> dict[str, Any]:
    """Read an approved file non-destructively, sanitize against prompt injection, and summarize."""
    resolved = resolve_approved_path(file_path, settings, expect_file=True)
    raw_content = _read_text_file_safe(resolved, intelligence)
    sanitized = sanitize_untrusted_text(raw_content)
    lines = [ln.strip() for ln in sanitized["text"].splitlines() if ln.strip()]

    topics: list[str] = []
    for ln in lines:
        clean_ln = ln.lstrip("#*- ").strip()
        if 4 <= len(clean_ln) <= 90 and (ln.startswith("#") or ":" in ln or "class " in ln or "def " in ln):
            if clean_ln not in topics:
                topics.append(clean_ln)
        if len(topics) >= 8:
            break

    if not topics:
        topics = [ln[:80] for ln in lines[:5]]

    preview_points = lines[:6]
    summary_text = " ".join(preview_points)[:600] if preview_points else "Empty document."

    created_doc: dict[str, Any] | None = None
    if create_revision_doc:
        title = topic_label or f"Revision Guide - {resolved.stem}"
        stem = sanitize_filename_stem(title, "revision_guide")
        out_dir = settings.workspace_dir / "revision_guides"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{stem}.md"
        if out_path.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            out_path = out_dir / f"{stem}_{stamp}.md"

        md = "\n".join(
            [
                f"# {title}",
                "",
                f"- **Source (Read-Only):** `{resolved.name}`",
                "- **Originals Preserved:** Yes (source untouched)",
                "",
                "## Key Extracted Topics",
                *[f"- {t}" for t in topics],
                "",
                "## Revision Overview",
                summary_text,
                "",
            ]
        )
        out_path.write_text(md, encoding="utf-8")
        created_doc = {"file_path": str(out_path), "filename": out_path.name}

    return {
        "file_path": str(resolved),
        "filename": resolved.name,
        "summary": summary_text,
        "topics": topics,
        "prompt_injection_warning": sanitized["injection_detected"],
        "originals_preserved": True,
        "revision_document": created_doc,
    }


def organize_study_copies(
    settings: DesktopAgentSettings,
    *,
    source_folder: str | None,
    subject_label: str = "Study",
) -> dict[str, Any]:
    """Non-destructively copy approved study files into organized workspace subfolders."""
    search_res = search_approved_files(
        settings,
        query=subject_label,
        folder=source_folder,
        limit=12,
    )
    safe_subject = sanitize_filename_stem(subject_label, "study_bundle")
    dest_dir = (settings.workspace_dir / "organized_study" / safe_subject).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    copied: list[dict[str, str]] = []
    for item in search_res["files"]:
        src = Path(item["path"])
        target = dest_dir / src.name
        if target.exists():
            stamp = datetime.now(timezone.utc).strftime("%H%M%S")
            target = dest_dir / f"{src.stem}_{stamp}{src.suffix}"
        shutil.copy2(src, target)
        copied.append({"source": str(src), "organized_copy": str(target)})

    return {
        "destination_folder": str(dest_dir),
        "copied_count": len(copied),
        "copies": copied,
        "originals_preserved": True,
        "deleted_count": 0,
    }
