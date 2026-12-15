"""Configuration and security allowlists for the AURA Desktop Agent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SERVICE_NAME = "desktop_agent"
SERVICE_VERSION = "0.1.0"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8001
UNIFIED_PORT = 8000
AI_ENGINE_PORT = 8002
HEALTHCARE_PORT = 8003
FRONTEND_PORT = 5173
DEFAULT_AI_ENGINE_URL = "http://127.0.0.1:8002"
DEFAULT_HEALTHCARE_URL = "http://127.0.0.1:8003"

SAFEBRIDGE_HELPLINE_DOMAINS: tuple[str, ...] = (
    "988lifeline.org",
    "nimhans.ac.in",
    "who.int",
)

DEFAULT_ALLOWED_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)

APPROVAL_TOKEN_TTL_SECONDS = 120
MAX_SEQUENCE_ACTIONS = 10
MAX_HISTORY_ITEMS = 100
MAX_EVENT_ITEMS = 200
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_DOCUMENT_CHARS = 20000
MAX_FOLDER_ENTRIES = 200

# Intelligent Session & Break Timer defaults
MIN_BREAK_RECOMMEND_MINUTES = 30
MAX_BREAK_RECOMMEND_MINUTES = 45
DEFAULT_BREAK_RECOMMEND_MINUTES = 35
DEFAULT_BREAK_DURATION_MINUTES = 5

# Night Wind-Down defaults (24-hour local clock)
DEFAULT_NIGHT_START_HOUR = 21
DEFAULT_NIGHT_END_HOUR = 5
DEFAULT_WINDDOWN_BRIGHTNESS = 30
MIN_SAFE_BRIGHTNESS = 10

# Distracting processes and window title keywords for Calm Workspace & Wind-Down
DISTRACTING_PROCESS_NAMES: frozenset[str] = frozenset(
    {
        "discord.exe",
        "slack.exe",
        "spotify.exe",
        "steam.exe",
        "steamwebhelper.exe",
        "epicgameslauncher.exe",
        "whatsapp.exe",
        "telegram.exe",
        "netflix.exe",
        "twitch.exe",
    }
)

DISTRACTING_TITLE_KEYWORDS: tuple[str, ...] = (
    "discord",
    "slack",
    "spotify",
    "steam",
    "whatsapp",
    "telegram",
    "netflix",
    "reddit",
    "instagram",
    "twitter",
    "twitch",
    "tiktok",
    "youtube",
    "shorts",
    "reels",
)

# Processes never automatically minimized by Calm Workspace unless explicitly targeted.
PROTECTED_SYSTEM_PROCESSES: frozenset[str] = frozenset(
    {
        "explorer.exe",
        "shellexperiencehost.exe",
        "startmenuexperiencehost.exe",
        "searchhost.exe",
        "dwm.exe",
        "taskmgr.exe",
        "windowsterminal.exe",
        "cmd.exe",
        "powershell.exe",
        "pwsh.exe",
        "code.exe",
    }
)

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
SCREENSHOTS_DIR = PACKAGE_DIR / "screenshots"

# Curated desktop applications safe to open on Windows.
APPROVED_APPS: dict[str, dict[str, object]] = {
    "calculator": {
        "display_name": "Calculator",
        "aliases": ("calc", "calculator", "ms-calculator"),
        "process_names": ("CalculatorApp.exe", "ApplicationFrameHost.exe", "calc.exe"),
        "description": "Windows Calculator",
    },
    "notepad": {
        "display_name": "Notepad",
        "aliases": ("notepad", "text_editor"),
        "process_names": ("notepad.exe",),
        "description": "Windows Notepad",
    },
    "explorer": {
        "display_name": "File Explorer",
        "aliases": ("explorer", "file_explorer", "files"),
        "process_names": ("explorer.exe",),
        "description": "Windows File Explorer",
    },
    "chrome": {
        "display_name": "Google Chrome",
        "aliases": ("chrome", "google_chrome", "browser"),
        "process_names": ("chrome.exe",),
        "description": "Google Chrome Browser",
    },
    "vscode": {
        "display_name": "Visual Studio Code",
        "aliases": ("vscode", "vs_code", "code"),
        "process_names": ("Code.exe",),
        "description": "Visual Studio Code Editor",
    },
}

# Curated educational, documentation, productivity, and mental-health support domains.
APPROVED_WEBSITES: tuple[str, ...] = (
    "google.com",
    "scholar.google.com",
    "wikipedia.org",
    "khanacademy.org",
    "coursera.org",
    "edx.org",
    "mit.edu",
    "github.com",
    "docs.python.org",
    "developer.mozilla.org",
    "stackoverflow.com",
    "youtube.com",
    "who.int",
    "nimhans.ac.in",
    "988lifeline.org",
    "localhost",
    "127.0.0.1",
)

SUPPORTED_DOCUMENT_EXTENSIONS: tuple[str, ...] = (
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".py",
    ".pdf",
    ".docx",
)

# Hard blocklist enforced even within user-approved parent folders.
SENSITIVE_PATH_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".git",
        ".ssh",
        ".gnupg",
        ".aws",
        ".azure",
        ".kube",
        ".docker",
        ".npmrc",
        ".pypirc",
        "appdata",
        "localappdata",
        "programdata",
        "windows",
        "system32",
        "syswow64",
        "patient_data",
        "patients",
        "phi",
        "pii",
        "secrets",
        "credentials",
        "credential",
        "id_rsa",
        "id_ed25519",
        "cookies",
        "login data",
        "keychain",
    }
)

SENSITIVE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".key",
        ".pem",
        ".pfx",
        ".p12",
        ".kdbx",
        ".secret",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".db-shm",
        ".db-wal",
        ".duckdb",
    }
)


@dataclass(frozen=True)
class DesktopAgentSettings:
    """Runtime settings for the Desktop Agent."""

    host: str
    port: int
    allowed_origins: list[str]
    token_ttl_seconds: int
    approved_dirs: list[Path]
    workspace_dir: Path
    screenshots_dir: Path
    ai_engine_url: str = DEFAULT_AI_ENGINE_URL
    healthcare_url: str = DEFAULT_HEALTHCARE_URL
    unified_mode: bool = False


def get_host() -> str:
    """Return loopback host binding for the desktop agent."""
    configured = os.getenv("DESKTOP_AGENT_HOST", DEFAULT_HOST).strip()
    if configured not in ("127.0.0.1", "localhost"):
        return DEFAULT_HOST
    return configured


def get_port() -> int:
    """Return configured TCP port for the desktop agent."""
    raw_port = os.getenv("DESKTOP_AGENT_PORT", str(DEFAULT_PORT)).strip()
    try:
        return int(raw_port)
    except ValueError:
        return DEFAULT_PORT


def get_allowed_origins() -> list[str]:
    """Return non-wildcard local frontend origins for CORS."""
    raw = os.getenv("CORS_ALLOWED_ORIGINS", "")
    if not raw.strip():
        return list(DEFAULT_ALLOWED_ORIGINS)

    origins = [
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip() and origin.strip() != "*"
    ]
    return origins or list(DEFAULT_ALLOWED_ORIGINS)


def _windows_known_folder(csidl: int) -> Path | None:
    """Resolve Windows Shell known folder (handles OneDrive folder redirection)."""
    try:
        from win32com.shell import shell

        path_str = shell.SHGetFolderPath(0, csidl, None, 0)
        if path_str:
            return Path(path_str)
    except Exception:
        return None
    return None


def get_default_approved_dirs() -> list[Path]:
    """Return user-approved directories safe for folder inspection and reading."""
    home = Path.home()
    candidates: list[Path] = []

    try:
        from win32com.shell import shellcon

        for csidl in (shellcon.CSIDL_PERSONAL, shellcon.CSIDL_DESKTOPDIRECTORY):
            known = _windows_known_folder(csidl)
            if known:
                candidates.append(known)
    except Exception:
        pass

    onedrive = os.getenv("OneDrive", "").strip()
    if onedrive:
        od_path = Path(onedrive)
        candidates.extend([od_path / "Documents", od_path / "Desktop", od_path / "Downloads"])

    candidates.extend([home / "Documents", home / "Desktop", home / "Downloads"])

    extra_raw = os.getenv("AURA_APPROVED_DIRS", "").strip()
    if extra_raw:
        for item in extra_raw.split(";"):
            cleaned = item.strip()
            if cleaned:
                candidates.append(Path(cleaned))

    resolved: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        try:
            full = candidate.expanduser().resolve()
        except OSError:
            continue
        if not full.exists():
            continue
        key = str(full).lower()
        if key not in seen:
            seen.add(key)
            resolved.append(full)
    return resolved


def get_default_workspace_dir() -> Path:
    """Return local directory for generated notes, schedules, and plans."""
    override = os.getenv("AURA_WORKSPACE_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    try:
        from win32com.shell import shellcon

        docs = _windows_known_folder(shellcon.CSIDL_PERSONAL)
        if docs and docs.exists():
            return (docs / "AURA").resolve()
    except Exception:
        pass
    return (Path.home() / "Documents" / "AURA").resolve()


def get_unified_port() -> int:
    """Return configured TCP port for the unified AURA server (default 8000)."""
    raw_port = os.getenv("AURA_PORT", str(UNIFIED_PORT)).strip()
    try:
        return int(raw_port)
    except ValueError:
        return UNIFIED_PORT


def get_unified_host() -> str:
    """Return loopback host binding for the unified AURA server."""
    configured = os.getenv("AURA_HOST", DEFAULT_HOST).strip()
    if configured not in ("127.0.0.1", "localhost"):
        return DEFAULT_HOST
    return configured


def load_unified_settings() -> DesktopAgentSettings:
    """Build settings for the unified single-server AURA deployment on 127.0.0.1:8000."""
    host = get_unified_host()
    port = get_unified_port()
    origins = [
        f"http://{host}:{port}",
        f"http://localhost:{port}",
        *get_allowed_origins(),
    ]
    deduped_origins: list[str] = []
    for origin in origins:
        if origin not in deduped_origins:
            deduped_origins.append(origin)

    return DesktopAgentSettings(
        host=host,
        port=port,
        allowed_origins=deduped_origins,
        token_ttl_seconds=APPROVAL_TOKEN_TTL_SECONDS,
        approved_dirs=get_default_approved_dirs(),
        workspace_dir=get_default_workspace_dir(),
        screenshots_dir=SCREENSHOTS_DIR.resolve(),
        ai_engine_url="/api/ai",
        healthcare_url="/api/healthcare",
        unified_mode=True,
    )


def load_settings() -> DesktopAgentSettings:
    """Build runtime settings from environment with secure defaults."""
    return DesktopAgentSettings(
        host=get_host(),
        port=get_port(),
        allowed_origins=get_allowed_origins(),
        token_ttl_seconds=APPROVAL_TOKEN_TTL_SECONDS,
        approved_dirs=get_default_approved_dirs(),
        workspace_dir=get_default_workspace_dir(),
        screenshots_dir=SCREENSHOTS_DIR.resolve(),
        ai_engine_url=os.getenv("AI_ENGINE_URL", DEFAULT_AI_ENGINE_URL).strip() or DEFAULT_AI_ENGINE_URL,
        healthcare_url=os.getenv("HEALTHCARE_URL", DEFAULT_HEALTHCARE_URL).strip() or DEFAULT_HEALTHCARE_URL,
        unified_mode=False,
    )
