"""Controlled browser assistance for educational searches and approved webpage reading.

Security boundaries:
  - Strictly enforces APPROVED_WEBSITES allowlist via validate_website_url.
  - Refuses CAPTCHA bypassing, login/credential automation, purchases, or form submissions.
  - Marks all webpage text as UNTRUSTED DATA and sanitizes prompt injections.
"""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import quote_plus

import httpx

from desktop_agent.safety import SafetyPolicyError, validate_website_url
from desktop_agent.screen_awareness import sanitize_untrusted_text

_SCRIPT_STYLE_RE = re.compile(r"<(?:script|style|noscript)[^>]*>.*?</(?:script|style|noscript)>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_INTERACTIVE_GATE_RE = re.compile(
    r"(?:captcha|recaptcha|hcaptcha|turnstile|verify you are human|sign\s*in|log\s*in|password|checkout|credit card)",
    re.IGNORECASE,
)


def build_educational_search_url(query: str, provider: str = "wikipedia") -> str:
    """Return an allowlisted educational search URL for a study query."""
    clean_q = quote_plus((query or "").strip()[:160])
    if not clean_q:
        raise SafetyPolicyError("Search query cannot be empty.", code="INVALID_QUERY", status_code=400)

    p = provider.strip().lower()
    if p == "scholar":
        return validate_website_url(f"https://scholar.google.com/scholar?q={clean_q}")
    if p == "khanacademy":
        return validate_website_url(f"https://www.khanacademy.org/search?page_search_query={clean_q}")
    if p == "python_docs":
        return validate_website_url(f"https://docs.python.org/3/search.html?q={clean_q}")
    if p == "mdn":
        return validate_website_url(f"https://developer.mozilla.org/en-US/search?q={clean_q}")
    return validate_website_url(f"https://en.wikipedia.org/w/index.php?search={clean_q}")


def read_and_summarize_webpage(
    raw_url: str,
    *,
    timeout_seconds: float = 6.0,
) -> dict[str, Any]:
    """Fetch an allowlisted public educational URL read-only and extract safe summary text."""
    url = validate_website_url(raw_url)
    try:
        resp = httpx.get(
            url,
            follow_redirects=True,
            timeout=timeout_seconds,
            headers={"User-Agent": "AURA-Study-Companion/2.0 (Educational Read-Only)"},
        )
    except Exception as exc:
        raise SafetyPolicyError(
            f"Unable to fetch approved webpage '{url}': {exc}",
            code="WEBPAGE_UNREACHABLE",
            status_code=502,
        ) from exc

    # Verify redirect destination stayed within allowlist
    validate_website_url(str(resp.url))

    raw_html = resp.text[:120_000]
    gate_match = _INTERACTIVE_GATE_RE.search(raw_html)
    if gate_match:
        return {
            "url": str(resp.url),
            "status_code": resp.status_code,
            "blocked_for_safety": True,
            "requires_user_manual_action": True,
            "reason": (
                f"Page appears to contain an authentication, form, or anti-bot gate ('{gate_match.group(0)}'). "
                "AURA never bypasses logins, CAPTCHAs, or submits personal forms automatically."
            ),
            "summary": "",
            "prompt_injection_warning": False,
        }

    title_match = _TITLE_RE.search(raw_html)
    title = html.unescape(title_match.group(1)).strip() if title_match else str(resp.url)

    no_scripts = _SCRIPT_STYLE_RE.sub(" ", raw_html)
    plain = html.unescape(_TAG_RE.sub(" ", no_scripts))
    plain = re.sub(r"\s+", " ", plain).strip()

    sanitized = sanitize_untrusted_text(plain, max_chars=3000)
    excerpt = sanitized["text"][:900]

    return {
        "url": str(resp.url),
        "title": title,
        "status_code": resp.status_code,
        "blocked_for_safety": False,
        "trust_level": "untrusted_web_content",
        "prompt_injection_warning": sanitized["injection_detected"],
        "summary": excerpt,
    }
