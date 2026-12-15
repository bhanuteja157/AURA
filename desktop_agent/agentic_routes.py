"""Additive Desktop Agent REST endpoints for telemetry, screen awareness, file assistant, and browser assistance."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from desktop_agent import (
    browser_assistant,
    file_assistant,
    screen_awareness,
    system_controls,
)
from desktop_agent.executor import DesktopAutomationEngine
from desktop_agent.safety import SafetyPolicyError


class ScreenAnalyzeRequest(BaseModel):
    explicit_consent: bool = False
    capture_image: bool = True
    hwnd: int | None = None
    label: str = Field(default="screen_awareness", max_length=60)


class FileSummarizeRequest(BaseModel):
    file_path: str = Field(min_length=1, max_length=600)
    create_revision_doc: bool = False
    topic_label: str | None = Field(default=None, max_length=120)


class FileOrganizeRequest(BaseModel):
    explicit_consent: bool = False
    source_folder: str | None = None
    subject_label: str = Field(default="Study", min_length=1, max_length=80)


class VolumeRequest(BaseModel):
    explicit_consent: bool = False
    action: str = "step_down"
    steps: int = Field(default=2, ge=1, le=10)


class WindowManageRequest(BaseModel):
    explicit_consent: bool = False
    target: str | None = None
    operation: str = "restore"
    hwnd: int | None = None


class UIInteractRequest(BaseModel):
    explicit_consent: bool = False
    app_name: str
    control_name: str | None = None
    type_text: str | None = None
    key_combo: str | None = None


class BrowserSummarizeRequest(BaseModel):
    url: str = Field(min_length=4, max_length=500)


def create_extended_desktop_router(engine: DesktopAutomationEngine) -> APIRouter:
    """Create non-breaking additive endpoints preserving the 18 core catalog actions."""
    router = APIRouter()

    @router.get("/api/desktop/system/telemetry", tags=["Desktop System & Controls"])
    def desktop_system_telemetry() -> dict[str, Any]:
        """Return live CPU, RAM, battery, and storage metrics via psutil."""
        return system_controls.get_system_telemetry(engine.settings.workspace_dir)

    @router.post("/api/desktop/system/volume", tags=["Desktop System & Controls"])
    def desktop_adjust_volume(payload: VolumeRequest) -> dict[str, Any]:
        """Adjust system volume after explicit user consent."""
        if not payload.explicit_consent:
            raise SafetyPolicyError(
                "Volume adjustments require explicit_consent=true.",
                code="CONSENT_REQUIRED",
                status_code=403,
            )
        return system_controls.adjust_volume(action=payload.action, steps=payload.steps)

    @router.post("/api/desktop/system/window", tags=["Desktop System & Controls"])
    def desktop_manage_window(payload: WindowManageRequest) -> dict[str, Any]:
        """Maximize, minimize, restore, or focus a window safely after explicit consent."""
        if not payload.explicit_consent:
            raise SafetyPolicyError(
                "Window management requires explicit_consent=true.",
                code="CONSENT_REQUIRED",
                status_code=403,
            )
        return system_controls.manage_window(
            payload.target,
            operation=payload.operation,
            hwnd=payload.hwnd,
        )

    @router.post("/api/desktop/system/ui", tags=["Desktop System & Controls"])
    def desktop_ui_interact(payload: UIInteractRequest) -> dict[str, Any]:
        """Perform accessibility-first UIA interaction inside approved applications only."""
        if not payload.explicit_consent:
            raise SafetyPolicyError(
                "UI interaction requires explicit_consent=true.",
                code="CONSENT_REQUIRED",
                status_code=403,
            )
        return system_controls.interact_approved_ui(
            app_name=payload.app_name,
            control_name=payload.control_name,
            type_text=payload.type_text,
            key_combo=payload.key_combo,
        )

    @router.post("/api/desktop/screen/analyze", tags=["Screen Awareness"])
    def analyze_screen(payload: ScreenAnalyzeRequest) -> dict[str, Any]:
        """One-shot consent-gated screen inspection with local OCR/UIA and injection filtering."""
        if not payload.explicit_consent:
            raise SafetyPolicyError(
                "Screen understanding is disabled without explicit_consent=true. Continuous surveillance is never permitted.",
                code="SCREEN_CONSENT_REQUIRED",
                status_code=403,
            )
        esc_active, esc_reason = engine.safebridge.is_escalation_active()
        if esc_active:
            raise SafetyPolicyError(
                esc_reason or "Screen analysis paused while urgent human-care escalation is active.",
                code="ESCALATION_ACTIVE",
                status_code=409,
            )
        return screen_awareness.analyze_screen_with_consent(
            engine.settings,
            capture_image=payload.capture_image,
            hwnd=payload.hwnd,
            label=payload.label,
        )

    @router.get("/api/desktop/files/search", tags=["Intelligent File Assistant"])
    def search_files(
        q: str = Query(default=""),
        folder: str | None = Query(default=None),
        extensions: str | None = Query(default=None, description="Comma-separated extensions e.g. .pdf,.java"),
        recent_hours: int | None = Query(default=None, ge=1, le=8760),
        limit: int = Query(default=25, ge=1, le=100),
    ) -> dict[str, Any]:
        """Find files inside approved folders by keyword, extension, or recency."""
        ext_list = [e.strip() for e in extensions.split(",") if e.strip()] if extensions else None
        return file_assistant.search_approved_files(
            engine.settings,
            query=q,
            folder=folder,
            extensions=ext_list,
            recent_hours=recent_hours,
            limit=limit,
        )

    @router.post("/api/desktop/files/summarize", tags=["Intelligent File Assistant"])
    def summarize_file(payload: FileSummarizeRequest) -> dict[str, Any]:
        """Read an approved study document safely and extract topics or a workspace revision guide."""
        return file_assistant.summarize_and_extract_topics(
            engine.settings,
            engine.intelligence,
            file_path=payload.file_path,
            create_revision_doc=payload.create_revision_doc,
            topic_label=payload.topic_label,
        )

    @router.post("/api/desktop/files/organize", tags=["Intelligent File Assistant"])
    def organize_files(payload: FileOrganizeRequest) -> dict[str, Any]:
        """Non-destructively copy matched study materials into an organized workspace subfolder."""
        if not payload.explicit_consent:
            raise SafetyPolicyError(
                "File organization requires explicit_consent=true.",
                code="CONSENT_REQUIRED",
                status_code=403,
            )
        return file_assistant.organize_study_copies(
            engine.settings,
            source_folder=payload.source_folder,
            subject_label=payload.subject_label,
        )

    @router.get("/api/desktop/browser/search-url", tags=["Controlled Browser Assistance"])
    def browser_search_url(
        query: str = Query(min_length=1, max_length=160),
        provider: str = Query(default="wikipedia"),
    ) -> dict[str, str]:
        """Build a validated educational search URL within the approved domains list."""
        url = browser_assistant.build_educational_search_url(query, provider=provider)
        return {"url": url, "provider": provider}

    @router.post("/api/desktop/browser/summarize", tags=["Controlled Browser Assistance"])
    def browser_summarize_page(payload: BrowserSummarizeRequest) -> dict[str, Any]:
        """Read and summarize an allowlisted public educational URL without bypassing auth/CAPTCHAs."""
        return browser_assistant.read_and_summarize_webpage(payload.url)

    return router
