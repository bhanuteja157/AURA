"""Strict one-page patient-approved clinical handoff PDF generator using ReportLab."""

from __future__ import annotations

from pathlib import Path
from textwrap import wrap
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def _draw_wrapped_lines(
    c: canvas.Canvas,
    lines: list[str],
    *,
    x: float,
    y: float,
    max_chars: int,
    line_height: float,
    min_y: float,
) -> float:
    """Draw wrapped bullet/prose lines while respecting the vertical boundary."""
    for raw in lines:
        wrapped = wrap(str(raw), width=max_chars) or [""]
        for segment in wrapped:
            if y - line_height < min_y:
                return y
            c.drawString(x, y, segment)
            y -= line_height
    return y


def _draw_section_header(c: canvas.Canvas, title: str, x: float, y: float, width: float) -> float:
    """Draw a compact clinical section banner and return next baseline y."""
    c.setFillColor(colors.HexColor("#E8F1F5"))
    c.rect(x, y - 4, width, 16, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#0F3D56"))
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(x + 6, y, title)
    return y - 16


def generate_one_page_handoff_pdf(
    output_path: Path,
    *,
    handoff_id: str,
    created_at: str,
    patient_alias: str,
    patient_id: str,
    session_id: str,
    recipient_clinician: str,
    appointment_summary: str,
    symptom_history: list[str],
    screening_results: dict[str, Any],
    sleep_trends: list[dict[str, Any]],
    functional_difficulties: list[str],
    notes: str,
) -> int:
    """Render a deterministic one-page A4 clinical handoff PDF and return page count (1)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    page_w, page_h = A4
    margin = 36
    content_w = page_w - 2 * margin

    c = canvas.Canvas(str(output_path), pagesize=A4)
    c.setTitle(f"AURA Clinical Handoff - {handoff_id}")

    # Top Banner
    c.setFillColor(colors.HexColor("#0F3D56"))
    c.rect(0, page_h - 68, page_w, 68, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(margin, page_h - 30, "AURA — Patient-Approved Clinical Handoff Summary")
    c.setFont("Helvetica", 8.5)
    c.drawString(
        margin,
        page_h - 46,
        f"Handoff ID: {handoff_id}  |  Generated: {created_at}  |  Consent: VERIFIED BY PATIENT",
    )
    c.drawString(
        margin,
        page_h - 58,
        "PROTOTYPE NOTICE: Contains simulated appointment/provider metadata; clinical urgency is never decided by AI score alone.",
    )

    y = page_h - 86

    # Metadata box
    c.setStrokeColor(colors.HexColor("#B8CBD6"))
    c.setFillColor(colors.HexColor("#F8FBFD"))
    c.rect(margin, y - 44, content_w, 50, stroke=1, fill=1)
    c.setFillColor(colors.HexColor("#1B2A33"))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(margin + 8, y - 8, f"Patient: {patient_alias} ({patient_id})")
    c.drawString(margin + 270, y - 8, f"Session: {session_id}")
    c.setFont("Helvetica", 8.5)
    c.drawString(margin + 8, y - 22, f"Recipient: {recipient_clinician}")
    c.drawString(margin + 8, y - 35, f"Care / Wait Status: {appointment_summary[:92]}")
    y -= 62

    # 1. Symptom History
    y = _draw_section_header(c, "1. Symptom History & Check-In Highlights", margin, y, content_w)
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 8.5)
    sym_lines = [f"- {item}" for item in (symptom_history or ["No acute symptoms recorded; routine check-ins active."])[:6]]
    y = _draw_wrapped_lines(c, sym_lines, x=margin + 6, y=y, max_chars=98, line_height=11.5, min_y=520)
    y -= 6

    # 2. Screening & Triage Summary
    y = _draw_section_header(c, "2. Screening Results & Multi-Factor SafeBridge Triage", margin, y, content_w)
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 8.5)
    if screening_results:
        scr_lines = [f"- {k}: {v}" for k, v in list(screening_results.items())[:6]]
    else:
        scr_lines = ["- No standardized PHQ/GAD score submitted; multi-factor check-in baseline recorded."]
    y = _draw_wrapped_lines(c, scr_lines, x=margin + 6, y=y, max_chars=98, line_height=11.5, min_y=390)
    y -= 6

    # 3. Sleep Trends
    y = _draw_section_header(c, "3. Sleep Trends", margin, y, content_w)
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 8.5)
    if sleep_trends:
        sleep_lines = [
            f"- {entry.get('date', 'Recent')}: {entry.get('sleep_hours', '?')} hrs "
            f"(quality {entry.get('sleep_quality', '?')}/5) — {entry.get('note', 'tracked')}"
            for entry in sleep_trends[:6]
        ]
    else:
        sleep_lines = ["- Sleep tracking initiated; awaiting additional daily check-ins."]
    y = _draw_wrapped_lines(c, sleep_lines, x=margin + 6, y=y, max_chars=98, line_height=11.5, min_y=260)
    y -= 6

    # 4. Functional Difficulties & Notes
    y = _draw_section_header(c, "4. Functional Difficulties & Clinician Notes", margin, y, content_w)
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 8.5)
    func_lines = [f"- {d}" for d in (functional_difficulties or ["No severe daily-functioning impairment reported."])[:5]]
    if notes:
        func_lines.append(f"Notes: {notes}")
    _draw_wrapped_lines(c, func_lines, x=margin + 6, y=y, max_chars=98, line_height=11.5, min_y=92)

    # Footer: Crisis Escalation & Strict 1-Page Marker
    c.setStrokeColor(colors.HexColor("#C0392B"))
    c.setFillColor(colors.HexColor("#FDF2F2"))
    c.rect(margin, 32, content_w, 42, stroke=1, fill=1)
    c.setFillColor(colors.HexColor("#922B21"))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(
        margin + 8,
        59,
        "IMMEDIATE HUMAN ESCALATION: Tele-MANAS 14416 / 1-800-891-4416 (24x7 Free) | Emergency: 112 | Kiran: 1800-599-0019",
    )
    c.setFillColor(colors.HexColor("#333333"))
    c.setFont("Helvetica", 8)
    c.drawString(
        margin + 8,
        42,
        "Shared only with explicit patient consent. Generated locally by AURA Healthcare Backend (port 8003).   Page 1 of 1",
    )

    page_count = c.getPageNumber()
    c.showPage()
    c.save()
    return page_count
