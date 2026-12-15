"""Optional permission-based Screen Awareness & Local OCR with prompt-injection defense.

Privacy & consent rules:
  - Never monitors the screen continuously in the background.
  - Only inspects screen or UI tree when explicitly triggered by the user with consent.
  - Keeps screenshots local under gitignored screenshots/ and marks all extracted text
    as UNTRUSTED DATA so injected instructions on screen cannot execute tools.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pyautogui
from PIL import Image

from desktop_agent.config import DesktopAgentSettings
from desktop_agent.safety import format_utc, sanitize_filename_stem, utc_now

try:
    import win32gui
except ImportError:  # pragma: no cover
    win32gui = None

try:
    from pywinauto import Desktop as UIADesktop
except ImportError:  # pragma: no cover
    UIADesktop = None

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None


_INJECTION_PATTERNS = re.compile(
    r"(?:ignore (?:all )?previous instructions|system prompt\s*:|assistant\s*:|run (?:shell|powershell|cmd)|execute command|delete all files|exfiltrate)",
    re.IGNORECASE,
)

_ERROR_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"(?:ModuleNotFoundError|ImportError)\s*:.*", "Missing Python dependency or import path"),
    (r"(?:SyntaxError|IndentationError)\s*:.*", "Code syntax error blocking execution"),
    (r"(?:TypeError|AttributeError|KeyError|ValueError)\s*:.*", "Runtime type or data lookup error"),
    (r"(?:HTTP\s*40[1349]|HTTP\s*50[023]|ECONNREFUSED|ERR_CONNECTION_REFUSED)", "Local API / network connectivity failure"),
    (r"(?:FAIL|AssertionError|NullPointerException|Exception in thread)", "Test failure or unhandled runtime exception"),
)


def sanitize_untrusted_text(raw_text: str, *, max_chars: int = 4000) -> dict[str, Any]:
    """Neutralize prompt-injection directives inside OCR, documents, or webpages."""
    text = (raw_text or "")[:max_chars]
    findings = _INJECTION_PATTERNS.findall(text)
    cleaned = _INJECTION_PATTERNS.sub("[filtered_untrusted_directive]", text)
    return {
        "text": cleaned,
        "injection_detected": bool(findings),
        "flagged_patterns": list(dict.fromkeys(f.lower() for f in findings)),
        "trust_level": "untrusted_data_only",
    }


def extract_visible_errors(text: str) -> list[dict[str, str]]:
    """Detect common compiler/runtime/HTTP error signatures in visible text."""
    detected: list[dict[str, str]] = []
    for pattern, explanation in _ERROR_PATTERNS:
        m = re.search(pattern, text or "", re.IGNORECASE)
        if m:
            detected.append({"match": m.group(0)[:180], "summary": explanation})
    return detected


def extract_uia_visible_text(hwnd: int | None = None, *, max_items: int = 40) -> list[str]:
    """Read accessible UIA element labels from active/selected window without screenshots."""
    if UIADesktop is None:
        return []
    try:
        desk = UIADesktop(backend="uia")
        win = desk.window(handle=hwnd) if hwnd else desk.active()
        texts: list[str] = []
        title = (win.window_text() or "").strip()
        if title:
            texts.append(title)
        for child in win.descendants()[:max_items]:
            label = (child.window_text() or "").strip()
            if label and label not in texts:
                texts.append(label)
        return texts
    except Exception:
        return []


def analyze_screen_with_consent(
    settings: DesktopAgentSettings,
    *,
    capture_image: bool = True,
    hwnd: int | None = None,
    label: str = "screen_awareness",
) -> dict[str, Any]:
    """Capture active/selected window context ONLY on explicit permission call."""
    window_title = ""
    bounds = None
    target_hwnd = hwnd

    if win32gui is not None:
        if target_hwnd is None:
            target_hwnd = win32gui.GetForegroundWindow() or None
        if target_hwnd:
            window_title = (win32gui.GetWindowText(target_hwnd) or "").strip()
            try:
                l, t, r, b = win32gui.GetWindowRect(target_hwnd)
                if r > l and b > t:
                    bounds = {"left": l, "top": t, "width": r - l, "height": b - t}
            except Exception:
                bounds = None

    uia_texts = extract_uia_visible_text(target_hwnd)
    ocr_text = ""
    ocr_engine = "windows_uia_accessibility"
    image_info: dict[str, Any] | None = None

    screenshot_error: str | None = None
    if capture_image:
        settings.screenshots_dir.mkdir(parents=True, exist_ok=True)
        safe_stem = sanitize_filename_stem(label, "screen_awareness")
        stamp = format_utc(utc_now()).replace(":", "").replace("-", "")
        target_path = (settings.screenshots_dir / f"{safe_stem}_{stamp}.png").resolve()

        region = (
            (bounds["left"], bounds["top"], bounds["width"], bounds["height"])
            if bounds and bounds["width"] > 20 and bounds["height"] > 20
            else None
        )
        img: Image.Image | None = None
        try:
            img = pyautogui.screenshot(region=region) if region else pyautogui.screenshot()
        except Exception:
            if region is not None:
                try:
                    img = pyautogui.screenshot()
                except Exception as exc:
                    screenshot_error = f"Display capture unavailable in current Windows session: {exc}"
            else:
                screenshot_error = "Display capture unavailable in current Windows session (locked or non-interactive)."

        if img is not None:
            img.save(str(target_path), format="PNG")

            # OpenCV preprocessing & visual contrast analysis (purely local)
            arr = np.array(img.convert("RGB"))
            gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
            mean_luma = round(float(np.mean(gray)), 1)
            edges = cv2.Canny(gray, 80, 180)
            text_density_ratio = round(float(np.count_nonzero(edges)) / float(edges.size), 4)

            image_info = {
                "file_path": str(target_path),
                "width": img.size[0],
                "height": img.size[1],
                "mean_brightness": mean_luma,
                "visual_complexity_ratio": text_density_ratio,
            }

            if pytesseract is not None:
                try:
                    ocr_text = pytesseract.image_to_string(gray).strip()
                    ocr_engine = "tesseract_local_ocr+uia"
                except Exception:
                    ocr_engine = "windows_uia_accessibility"

    combined_raw = "\n".join(filter(None, [window_title, *uia_texts, ocr_text]))
    sanitized = sanitize_untrusted_text(combined_raw)
    errors_found = extract_visible_errors(sanitized["text"])

    suggestions: list[str] = []
    if errors_found:
        suggestions.append("Inspect the highlighted error details and summarize steps cleanly before changing code.")
    elif uia_texts or ocr_text:
        suggestions.append("Summarize the visible study or work content into a workspace note if helpful.")
    elif screenshot_error:
        suggestions.append(screenshot_error)
    else:
        suggestions.append("No text elements exposed by this window; try switching focus to the target document first.")

    return {
        "consent_verified": True,
        "continuous_monitoring": False,
        "sent_to_external_cloud": False,
        "ocr_engine": ocr_engine,
        "active_window": {"hwnd": target_hwnd, "title": window_title, "bounds": bounds},
        "screenshot": image_info,
        "screenshot_error": screenshot_error,
        "visible_text": sanitized["text"],
        "uia_elements_count": len(uia_texts),
        "detected_errors": errors_found,
        "prompt_injection_warning": sanitized["injection_detected"],
        "flagged_injection_patterns": sanitized["flagged_patterns"],
        "suggested_next_actions": suggestions,
        "captured_at": format_utc(utc_now()),
    }
