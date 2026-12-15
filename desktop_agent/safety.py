"""Permission, safety validation, and single-use approval token engine."""

from __future__ import annotations

import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from desktop_agent.config import (
    AI_ENGINE_PORT,
    APPROVED_APPS,
    APPROVED_WEBSITES,
    DEFAULT_PORT,
    DEFAULT_WINDDOWN_BRIGHTNESS,
    FRONTEND_PORT,
    HEALTHCARE_PORT,
    MAX_SEQUENCE_ACTIONS,
    MIN_SAFE_BRIGHTNESS,
    PROJECT_ROOT,
    SENSITIVE_EXTENSIONS,
    SENSITIVE_PATH_NAMES,
    SUPPORTED_DOCUMENT_EXTENSIONS,
    UNIFIED_PORT,
    DesktopAgentSettings,
)
from desktop_agent.schemas import (
    ActionSpec,
    ActionType,
    ProposedStepSummary,
    ProposeRequest,
    RiskLevel,
)

_ALLOWED_LOCALHOST_PORTS = frozenset(
    {UNIFIED_PORT, DEFAULT_PORT, AI_ENGINE_PORT, HEALTHCARE_PORT, FRONTEND_PORT}
)
_SHELL_METACHAR_RE = re.compile(r"[;&|`$<>]")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_-]+")


class SafetyPolicyError(Exception):
    """Raised when an action violates safety, path, URL, or approval rules."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "SAFETY_POLICY_VIOLATION",
        status_code: int = 403,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


def utc_now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


def format_utc(dt: datetime) -> str:
    """Format a UTC datetime as ISO-8601 Z string."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_app_key(raw_name: str | None) -> str:
    """Resolve an application name or alias into a canonical approved app key."""
    if not raw_name or not raw_name.strip():
        raise SafetyPolicyError(
            "Application name is required.",
            code="INVALID_APP_TARGET",
            status_code=400,
        )

    cleaned = raw_name.strip().lower().replace(".exe", "")
    if _SHELL_METACHAR_RE.search(cleaned):
        raise SafetyPolicyError(
            "Disallowed characters in application name.",
            code="UNSAFE_TARGET",
            status_code=403,
        )

    for app_key, spec in APPROVED_APPS.items():
        aliases = spec["aliases"]  # type: ignore[index]
        if cleaned == app_key or cleaned in aliases:  # type: ignore[operator]
            return app_key

    approved = ", ".join(sorted(APPROVED_APPS.keys()))
    raise SafetyPolicyError(
        f"Application '{raw_name}' is not in the approved applications list ({approved}).",
        code="UNAPPROVED_APPLICATION",
        status_code=403,
        details={"approved_apps": sorted(APPROVED_APPS.keys())},
    )


def validate_website_url(raw_url: str | None) -> str:
    """Validate and normalize an approved HTTP/HTTPS website URL."""
    if not raw_url or not raw_url.strip():
        raise SafetyPolicyError(
            "Website URL is required.",
            code="INVALID_URL",
            status_code=400,
        )

    candidate = raw_url.strip()
    if _SHELL_METACHAR_RE.search(candidate) or any(ch.isspace() for ch in candidate):
        raise SafetyPolicyError(
            "URL contains disallowed whitespace or shell characters.",
            code="UNSAFE_URL",
            status_code=403,
        )

    lowered = candidate.lower()
    if "://" not in candidate and ":" not in candidate.split("/")[0]:
        candidate = f"https://{candidate}"
    elif not (lowered.startswith("https://") or lowered.startswith("http://")):
        raise SafetyPolicyError(
            "Only http:// and https:// URLs are allowed.",
            code="UNAPPROVED_URL_SCHEME",
            status_code=403,
        )

    parsed = urlparse(candidate)
    if parsed.username or parsed.password:
        raise SafetyPolicyError(
            "URLs with embedded credentials are not allowed.",
            code="UNSAFE_URL",
            status_code=403,
        )

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        raise SafetyPolicyError(
            "URL must include a valid hostname.",
            code="INVALID_URL",
            status_code=400,
        )

    if hostname in ("localhost", "127.0.0.1"):
        port = parsed.port
        if port is not None and port not in _ALLOWED_LOCALHOST_PORTS:
            raise SafetyPolicyError(
                f"Localhost port {port} is not an approved AURA service port.",
                code="UNAPPROVED_PORT",
                status_code=403,
            )
        return candidate

    for allowed_domain in APPROVED_WEBSITES:
        if allowed_domain in ("localhost", "127.0.0.1"):
            continue
        if hostname == allowed_domain or hostname.endswith(f".{allowed_domain}"):
            return candidate

    raise SafetyPolicyError(
        f"Domain '{hostname}' is not in the approved websites allowlist.",
        code="UNAPPROVED_WEBSITE",
        status_code=403,
        details={"hostname": hostname, "approved_websites": list(APPROVED_WEBSITES)},
    )


def is_sensitive_path(path: Path) -> bool:
    """Return True if any path segment or suffix represents credentials or private data."""
    lower_parts = [part.lower() for part in path.parts]
    for part in lower_parts:
        if part in SENSITIVE_PATH_NAMES:
            return True
        if part == ".env" or part.startswith(".env."):
            return True
        if "secret" in part or "credential" in part or "token" in part or "passwd" in part:
            return True

    if path.suffix.lower() in SENSITIVE_EXTENSIONS:
        return True

    # Protect AURA healthcare data and git internals inside the repository.
    try:
        resolved = path.resolve(strict=False)
        for protected in (
            PROJECT_ROOT / "healthcare",
            PROJECT_ROOT / ".git",
            PROJECT_ROOT / ".env",
        ):
            protected_resolved = protected.resolve(strict=False)
            if resolved == protected_resolved or resolved.is_relative_to(protected_resolved):
                return True
    except OSError:
        return True

    return False


def resolve_approved_path(
    raw_path: str | None,
    settings: DesktopAgentSettings,
    *,
    expect_dir: bool = False,
    expect_file: bool = False,
) -> Path:
    """Resolve a path and enforce both approved-root containment and sensitive-path blocks."""
    if not raw_path or not raw_path.strip():
        if expect_dir and settings.approved_dirs:
            raw_path = str(settings.approved_dirs[0])
        else:
            raise SafetyPolicyError(
                "A target path is required.",
                code="INVALID_PATH",
                status_code=400,
            )

    cleaned = raw_path.strip()
    if _SHELL_METACHAR_RE.search(cleaned):
        raise SafetyPolicyError(
            "Path contains disallowed characters.",
            code="UNSAFE_PATH",
            status_code=403,
        )

    # Support friendly aliases for approved user folders (including OneDrive-redirected paths).
    def _first_existing(name: str, fallback: Path) -> Path:
        for root in settings.approved_dirs:
            if root.name.lower() == name and root.exists():
                return root
        return settings.approved_dirs[0] if settings.approved_dirs else fallback

    alias_map = {
        "documents": _first_existing("documents", Path.home() / "Documents"),
        "desktop": _first_existing("desktop", Path.home() / "Desktop"),
        "downloads": _first_existing("downloads", Path.home() / "Downloads"),
        "workspace": settings.workspace_dir,
        "aura": settings.workspace_dir,
    }
    lower_key = cleaned.lower()
    if lower_key in alias_map:
        candidate = alias_map[lower_key]
    else:
        candidate = Path(cleaned).expanduser()

    # Reject explicit traversal tokens before resolution as well.
    if ".." in candidate.parts:
        raise SafetyPolicyError(
            "Directory traversal ('..') is not permitted.",
            code="PATH_TRAVERSAL_BLOCKED",
            status_code=403,
        )

    try:
        resolved = candidate.resolve(strict=False)
    except OSError as exc:
        raise SafetyPolicyError(
            f"Unable to resolve path: {exc}",
            code="INVALID_PATH",
            status_code=400,
        ) from exc

    if is_sensitive_path(resolved):
        raise SafetyPolicyError(
            "Access to credentials, system directories, databases, or private patient data is blocked.",
            code="SENSITIVE_PATH_BLOCKED",
            status_code=403,
        )

    allowed_roots = [*settings.approved_dirs, settings.workspace_dir]
    in_approved = any(
        resolved == root or resolved.is_relative_to(root)
        for root in allowed_roots
    )
    if not in_approved:
        raise SafetyPolicyError(
            f"Path '{resolved}' is outside user-approved folders.",
            code="UNAPPROVED_FOLDER",
            status_code=403,
            details={"approved_folders": [str(p) for p in allowed_roots]},
        )

    if expect_dir:
        if not resolved.exists():
            raise SafetyPolicyError(
                f"Folder does not exist: {resolved}",
                code="FOLDER_NOT_FOUND",
                status_code=404,
            )
        if not resolved.is_dir():
            raise SafetyPolicyError(
                f"Target is not a directory: {resolved}",
                code="NOT_A_DIRECTORY",
                status_code=400,
            )

    if expect_file:
        if not resolved.exists():
            raise SafetyPolicyError(
                f"Document does not exist: {resolved}",
                code="DOCUMENT_NOT_FOUND",
                status_code=404,
            )
        if not resolved.is_file():
            raise SafetyPolicyError(
                f"Target is not a file: {resolved}",
                code="NOT_A_FILE",
                status_code=400,
            )
        if resolved.suffix.lower() not in SUPPORTED_DOCUMENT_EXTENSIONS:
            raise SafetyPolicyError(
                f"Unsupported document extension '{resolved.suffix}'. Supported: {', '.join(SUPPORTED_DOCUMENT_EXTENSIONS)}",
                code="UNSUPPORTED_DOCUMENT_TYPE",
                status_code=400,
            )

    return resolved


def sanitize_filename_stem(raw_name: str | None, fallback: str) -> str:
    """Return a filesystem-safe filename stem."""
    base = (raw_name or "").strip()
    if not base:
        return fallback
    stem = Path(base).stem
    safe = _SAFE_NAME_RE.sub("_", stem).strip("_-")
    return (safe[:64] or fallback)


def _describe_and_validate_step(
    step_index: int,
    spec: ActionSpec,
    settings: DesktopAgentSettings,
) -> ProposedStepSummary:
    """Validate one action step against safety policies and return a readable summary."""
    atype = spec.action_type

    if atype == ActionType.OPEN_APP:
        app_key = resolve_app_key(spec.target)
        display = APPROVED_APPS[app_key]["display_name"]
        optional_path = spec.params.get("path")
        if optional_path is not None:
            if not isinstance(optional_path, str):
                raise SafetyPolicyError(
                    "Optional 'path' parameter must be a string.",
                    code="INVALID_PARAM",
                    status_code=400,
                )
            resolved = resolve_approved_path(optional_path, settings)
            desc = f"Open {display} with approved target '{resolved.name}'"
        else:
            desc = f"Open {display}"
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=app_key,
            risk_level=RiskLevel.MEDIUM,
            description=desc,
        )

    if atype == ActionType.OPEN_WEBSITE:
        url = validate_website_url(spec.target)
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=url,
            risk_level=RiskLevel.MEDIUM,
            description=f"Open approved website {url}",
        )

    if atype == ActionType.LIST_RUNNING_APPS:
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=None,
            risk_level=RiskLevel.LOW,
            description="List currently running desktop applications and open windows",
        )

    if atype in (
        ActionType.SWITCH_WINDOW,
        ActionType.MINIMIZE_WINDOW,
        ActionType.RESTORE_WINDOW,
    ):
        if (not spec.target or not spec.target.strip()) and "hwnd" not in spec.params:
            raise SafetyPolicyError(
                "Window title, app name, or hwnd is required.",
                code="INVALID_WINDOW_TARGET",
                status_code=400,
            )
        if spec.target and _SHELL_METACHAR_RE.search(spec.target):
            raise SafetyPolicyError(
                "Window target contains disallowed characters.",
                code="UNSAFE_TARGET",
                status_code=403,
            )
        label = spec.target or f"hwnd={spec.params.get('hwnd')}"
        verb = {
            ActionType.SWITCH_WINDOW: "Switch focus to window",
            ActionType.MINIMIZE_WINDOW: "Minimize window",
            ActionType.RESTORE_WINDOW: "Restore window",
        }[atype]
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=label,
            risk_level=RiskLevel.MEDIUM,
            description=f"{verb} '{label}'",
        )

    if atype == ActionType.CAPTURE_SCREENSHOT:
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=str(settings.screenshots_dir),
            risk_level=RiskLevel.HIGH,
            description="Capture a screenshot of your current screen and save it locally",
        )

    if atype == ActionType.GET_ACTIVE_WINDOW:
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=None,
            risk_level=RiskLevel.LOW,
            description="Identify the currently active foreground window",
        )

    if atype == ActionType.INSPECT_FOLDER:
        folder = resolve_approved_path(spec.target, settings, expect_dir=True)
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=str(folder),
            risk_level=RiskLevel.LOW,
            description=f"Inspect contents of approved folder '{folder}'",
        )

    if atype == ActionType.READ_DOCUMENT:
        doc = resolve_approved_path(spec.target, settings, expect_file=True)
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=str(doc),
            risk_level=RiskLevel.HIGH,
            description=f"Read assignment document '{doc.name}' from approved folder '{doc.parent.name}'",
        )

    if atype in (
        ActionType.CREATE_NOTE,
        ActionType.CREATE_STUDY_SCHEDULE,
        ActionType.CREATE_ASSIGNMENT_PLAN,
    ):
        title = (spec.target or str(spec.params.get("title") or "")).strip()
        if not title:
            title = {
                ActionType.CREATE_NOTE: "AURA Note",
                ActionType.CREATE_STUDY_SCHEDULE: "Study Schedule",
                ActionType.CREATE_ASSIGNMENT_PLAN: "Assignment Plan",
            }[atype]
        label = {
            ActionType.CREATE_NOTE: "Create note",
            ActionType.CREATE_STUDY_SCHEDULE: "Create study schedule",
            ActionType.CREATE_ASSIGNMENT_PLAN: "Create assignment plan",
        }[atype]
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=title,
            risk_level=RiskLevel.MEDIUM,
            description=f"{label} '{title}' in AURA workspace ({settings.workspace_dir})",
        )

    if atype == ActionType.CALM_MINIMIZE:
        hwnds = spec.params.get("hwnds")
        if hwnds is not None and not (isinstance(hwnds, list) and all(isinstance(h, int) for h in hwnds)):
            raise SafetyPolicyError(
                "'hwnds' parameter must be a list of integer window handles.",
                code="INVALID_PARAM",
                status_code=400,
            )
        for key in ("keep_apps", "distracting_keywords"):
            vals = spec.params.get(key)
            if vals is not None:
                if not (isinstance(vals, list) and all(isinstance(v, str) for v in vals)):
                    raise SafetyPolicyError(
                        f"'{key}' parameter must be a list of strings.",
                        code="INVALID_PARAM",
                        status_code=400,
                    )
                if any(_SHELL_METACHAR_RE.search(v) for v in vals):
                    raise SafetyPolicyError(
                        f"'{key}' contains disallowed characters.",
                        code="UNSAFE_TARGET",
                        status_code=403,
                    )
        count_hint = f"{len(hwnds)} selected " if isinstance(hwnds, list) and hwnds else ""
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=spec.target or "distracting_windows",
            risk_level=RiskLevel.MEDIUM,
            description=f"Minimize {count_hint}distracting windows for Calm Workspace Mode (unsaved work stays safe)",
        )

    if atype == ActionType.CALM_RESTORE:
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target="previously_minimized_windows",
            risk_level=RiskLevel.LOW,
            description="Restore windows previously minimized by Calm Workspace Mode",
        )

    if atype == ActionType.COGNITIVE_OFFLOAD:
        files_param = spec.params.get("files")
        if files_param is not None:
            if not (isinstance(files_param, list) and files_param):
                raise SafetyPolicyError(
                    "'files' parameter must be a non-empty list of approved file paths.",
                    code="INVALID_PARAM",
                    status_code=400,
                )
            resolved_docs = [
                resolve_approved_path(str(f), settings, expect_file=True) for f in files_param
            ]
            target_label = f"{len(resolved_docs)} document(s)"
        else:
            resolved_target = resolve_approved_path(spec.target, settings)
            if not resolved_target.exists():
                raise SafetyPolicyError(
                    f"Path does not exist: {resolved_target}",
                    code="PATH_NOT_FOUND",
                    status_code=404,
                )
            if resolved_target.is_file():
                resolve_approved_path(str(resolved_target), settings, expect_file=True)
            target_label = resolved_target.name or str(resolved_target)
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=target_label,
            risk_level=RiskLevel.HIGH,
            description=(
                f"Analyze '{target_label}' read-only (without modifying originals) and build a 15-minute study plan"
            ),
        )

    if atype == ActionType.NIGHT_WINDDOWN:
        raw_brightness = spec.params.get("target_brightness", DEFAULT_WINDDOWN_BRIGHTNESS)
        try:
            brightness_val = int(raw_brightness)
        except (TypeError, ValueError) as exc:
            raise SafetyPolicyError(
                "'target_brightness' must be an integer.",
                code="INVALID_PARAM",
                status_code=400,
            ) from exc
        if not (MIN_SAFE_BRIGHTNESS <= brightness_val <= 100):
            raise SafetyPolicyError(
                f"'target_brightness' must be between {MIN_SAFE_BRIGHTNESS} and 100.",
                code="INVALID_PARAM",
                status_code=400,
            )
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target=f"brightness={brightness_val}%",
            risk_level=RiskLevel.MEDIUM,
            description=(
                f"Apply reversible Night Wind-Down (dim brightness to {brightness_val}% if supported and minimize distracting windows)"
            ),
        )

    if atype == ActionType.REVERT_NIGHT_WINDDOWN:
        return ProposedStepSummary(
            step_index=step_index,
            action_type=atype,
            target="revert_winddown",
            risk_level=RiskLevel.LOW,
            description="Revert Night Wind-Down brightness and restore minimized windows",
        )

    raise SafetyPolicyError(
        f"Unsupported action type: {atype}",
        code="UNSUPPORTED_ACTION",
        status_code=400,
    )


def validate_and_summarize_proposal(
    request: ProposeRequest,
    settings: DesktopAgentSettings,
) -> tuple[list[ActionSpec], list[ProposedStepSummary], RiskLevel, str]:
    """Validate all requested actions and produce human-readable proposal details."""
    actions = request.normalized_actions()
    if len(actions) > MAX_SEQUENCE_ACTIONS:
        raise SafetyPolicyError(
            f"Too many sequential actions ({len(actions)}). Maximum allowed per proposal is {MAX_SEQUENCE_ACTIONS}.",
            code="TOO_MANY_ACTIONS",
            status_code=400,
        )

    summaries = [
        _describe_and_validate_step(idx + 1, action, settings)
        for idx, action in enumerate(actions)
    ]

    risk_order = {RiskLevel.LOW: 0, RiskLevel.MEDIUM: 1, RiskLevel.HIGH: 2}
    overall_risk = max((s.risk_level for s in summaries), key=lambda r: risk_order[r])

    if len(summaries) == 1:
        human_summary = summaries[0].description
    else:
        step_text = "; ".join(f"{s.step_index}) {s.description}" for s in summaries)
        human_summary = f"Execute {len(summaries)} sequential actions: {step_text}"

    if request.goal:
        human_summary = f"{request.goal.strip()} — {human_summary}"

    return actions, summaries, overall_risk, human_summary


@dataclass
class StoredProposal:
    """In-memory single-use action proposal awaiting confirmation."""

    proposal_id: str
    approval_token: str
    session_id: str
    source: str
    actions: list[ActionSpec]
    steps: list[ProposedStepSummary]
    risk_level: RiskLevel
    human_summary: str
    created_at: datetime
    expires_at: datetime
    created_mono: float
    expires_mono: float
    status: str = "pending_approval"  # pending_approval | consumed | denied | expired | cancelled
    used: bool = False
    metadata: dict[str, object] = field(default_factory=dict)


class ProposalStore:
    """Thread-safe store for single-use 120-second approval tokens with idempotency support."""

    def __init__(
        self,
        ttl_seconds: int = 120,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._by_token: dict[str, StoredProposal] = {}
        self._by_id: dict[str, StoredProposal] = {}
        self._by_idempotency_key: dict[str, StoredProposal] = {}

    def create(
        self,
        *,
        session_id: str,
        source: str,
        actions: list[ActionSpec],
        steps: list[ProposedStepSummary],
        risk_level: RiskLevel,
        human_summary: str,
        idempotency_key: str | None = None,
    ) -> StoredProposal:
        """Create and store a new single-use proposal with 120s expiration."""
        now_utc = utc_now()
        now_mono = self._clock()
        clean_idem = idempotency_key.strip() if idempotency_key else None

        with self._lock:
            self._prune_expired_unlocked(now_mono)
            if clean_idem and clean_idem in self._by_idempotency_key:
                existing = self._by_idempotency_key[clean_idem]
                if not existing.used and existing.status == "pending_approval":
                    return existing
                if existing.status == "consumed":
                    raise SafetyPolicyError(
                        f"Request with idempotency_key '{clean_idem}' was already executed (duplicate prevented).",
                        code="DUPLICATE_EXECUTION_PREVENTED",
                        status_code=409,
                        details={"proposal_id": existing.proposal_id},
                    )

            proposal = StoredProposal(
                proposal_id=f"prop_{secrets.token_hex(8)}",
                approval_token=f"aura_tok_{secrets.token_urlsafe(24)}",
                session_id=session_id,
                source=source,
                actions=actions,
                steps=steps,
                risk_level=risk_level,
                human_summary=human_summary,
                created_at=now_utc,
                expires_at=now_utc + timedelta(seconds=self._ttl_seconds),
                created_mono=now_mono,
                expires_mono=now_mono + self._ttl_seconds,
            )
            self._by_token[proposal.approval_token] = proposal
            self._by_id[proposal.proposal_id] = proposal
            if clean_idem:
                self._by_idempotency_key[clean_idem] = proposal
        return proposal

    def _prune_expired_unlocked(self, now_mono: float) -> None:
        """Mark elapsed pending proposals as expired."""
        for proposal in self._by_token.values():
            if not proposal.used and proposal.status == "pending_approval":
                if now_mono > proposal.expires_mono:
                    proposal.status = "expired"

    def claim_for_decision(
        self,
        *,
        approval_token: str | None,
        approved: bool,
        proposal_id: str | None = None,
        approval_id: str | None = None,
    ) -> StoredProposal:
        """Atomically validate and consume a single-use approval token."""
        if proposal_id and approval_id and proposal_id != approval_id:
            raise SafetyPolicyError(
                "Provided proposal_id and approval_id do not match.",
                code="PROPOSAL_MISMATCH",
                status_code=400,
            )
        if not approval_token:
            raise SafetyPolicyError(
                "Single-use 'approval_token' is required for explicit confirmation.",
                code="MISSING_APPROVAL_TOKEN",
                status_code=400,
            )

        expected_id = proposal_id or approval_id
        now_mono = self._clock()
        with self._lock:
            proposal = self._by_token.get(approval_token)
            if proposal is None:
                raise SafetyPolicyError(
                    "Invalid or unknown approval token.",
                    code="INVALID_APPROVAL_TOKEN",
                    status_code=404,
                )

            if expected_id and proposal.proposal_id != expected_id:
                raise SafetyPolicyError(
                    "Approval token does not match the specified proposal_id / approval_id.",
                    code="PROPOSAL_MISMATCH",
                    status_code=400,
                )

            if proposal.used:
                raise SafetyPolicyError(
                    f"Approval token has already been used (status: {proposal.status}).",
                    code="TOKEN_ALREADY_USED",
                    status_code=409,
                )

            if proposal.status == "cancelled":
                raise SafetyPolicyError(
                    "Proposal was cancelled by a stop or escalation request.",
                    code="PROPOSAL_CANCELLED",
                    status_code=409,
                )

            if now_mono > proposal.expires_mono or proposal.status == "expired":
                proposal.status = "expired"
                proposal.used = True
                raise SafetyPolicyError(
                    f"Approval token expired after {self._ttl_seconds} seconds. Please propose the action again.",
                    code="APPROVAL_TOKEN_EXPIRED",
                    status_code=403,
                )

            proposal.used = True
            proposal.status = "consumed" if approved else "denied"
            return proposal

    def pending_count(self) -> int:
        """Return number of unexpired pending proposals."""
        now_mono = self._clock()
        with self._lock:
            self._prune_expired_unlocked(now_mono)
            return sum(
                1
                for p in self._by_token.values()
                if not p.used and p.status == "pending_approval"
            )

    def cancel_all_pending(self) -> int:
        """Cancel all currently pending proposals and return the count cancelled."""
        now_mono = self._clock()
        cancelled = 0
        with self._lock:
            self._prune_expired_unlocked(now_mono)
            for proposal in self._by_token.values():
                if not proposal.used and proposal.status == "pending_approval":
                    proposal.status = "cancelled"
                    proposal.used = True
                    cancelled += 1
        return cancelled
