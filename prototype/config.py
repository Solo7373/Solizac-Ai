"""Runtime configuration for the Solizac prototype.

Providers: ``demo`` (data-driven, offline), ``ollama`` (local), ``gemini``
(hosted teacher/chat model) and ``solizac`` (our own API). The provider is
selected with ``SOLIZAC_PROVIDER``; ``SOLIZAC_BACKEND`` is kept as an alias for
older launchers. When the selected provider is unavailable the app falls back
to the deterministic demo composer and labels the fallback in the UI.

The only optional network calls are: a public Wikipedia fact lookup (when
enabled), the Gemini API (when selected), and the Solizac API (when selected).
"""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Solizac AI"
APP_SLUG = "solizac"
VERSION = "0.1.0"

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent
DATA_DIR = PACKAGE_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "solizac.db"

DB_PATH = Path(os.environ.get("SOLIZAC_DB", DEFAULT_DB_PATH))
PROVIDER = (
    os.environ.get("SOLIZAC_PROVIDER")
    or os.environ.get("SOLIZAC_BACKEND")
    or "auto"
).strip().lower()
# Kept for older launchers and imports.
BACKEND = PROVIDER
OLLAMA_URL = os.environ.get("SOLIZAC_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("SOLIZAC_OLLAMA_MODEL", "qwen2.5:0.5b-instruct")
OLLAMA_TIMEOUT_SECONDS = float(os.environ.get("SOLIZAC_OLLAMA_TIMEOUT", "90"))

GEMINI_API_KEY = (
    os.environ.get("SOLIZAC_GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
).strip()
GEMINI_MODEL = (
    os.environ.get("SOLIZAC_GEMINI_MODEL") or os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash"
).strip()
GEMINI_BASE_URL = (
    os.environ.get("SOLIZAC_GEMINI_BASE_URL")
    or os.environ.get("GEMINI_BASE_URL")
    or "https://generativelanguage.googleapis.com/v1beta"
).rstrip("/")
GEMINI_TIMEOUT_SECONDS = float(
    os.environ.get("SOLIZAC_GEMINI_TIMEOUT") or os.environ.get("GEMINI_TIMEOUT") or "90"
)

# Our own API. The contract is intentionally small so the prototype can switch
# from Gemini to Solizac without touching the planner or consent layer:
#   POST {url}/v1/chat
#   {"model": "...", "system": "...", "messages": [{"role": "user", ...}], ...}
#   -> {"reply": "..."}  (an OpenAI-style choices[] payload also works)
SOLIZAC_API_URL = (
    os.environ.get("SOLIZAC_API_URL")
    or os.environ.get("SOLIZAC_BASE_URL")
    or "http://127.0.0.1:8770"
).rstrip("/")
SOLIZAC_API_KEY = (
    os.environ.get("SOLIZAC_API_KEY") or os.environ.get("SOLIZAC_API_TOKEN") or ""
).strip()
SOLIZAC_MODEL = (os.environ.get("SOLIZAC_MODEL") or "solizac-1").strip()
SOLIZAC_TIMEOUT_SECONDS = float(
    os.environ.get("SOLIZAC_API_TIMEOUT") or os.environ.get("SOLIZAC_TIMEOUT") or "90"
)

SESSION_GRANT_MINUTES = int(os.environ.get("SOLIZAC_GRANT_MINUTES", "15"))
MAX_HISTORY_MESSAGES = 14

# Attachments are analysis-only. Documents are text-extracted in memory and
# only the extracted text is kept, for a short window, so a leaked database
# cannot expose the original file. Images and audio clips are analysed through
# the multimodal teacher after cloud consent; video is not enabled yet.
ATTACHMENT_MAX_BYTES = int(os.environ.get("SOLIZAC_ATTACHMENT_MAX_BYTES", str(10 * 1024 * 1024)))
ATTACHMENT_MAX_CHARS = int(os.environ.get("SOLIZAC_ATTACHMENT_MAX_CHARS", "20000"))
ATTACHMENT_TTL_MINUTES = max(
    5, int(os.environ.get("SOLIZAC_ATTACHMENT_TTL_MINUTES", "60"))
)
ATTACHMENT_MIN_EDIT_PX = int(os.environ.get("SOLIZAC_ATTACHMENT_MIN_EDIT_PX", "1080"))
# Formats the local engine can analyse: text documents, images and audio clips.
# Video still needs a multimodal consent path and is not offered yet.
ATTACHMENT_FORMATS = [
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".tsv",
    ".json",
    ".log",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".xml",
    ".html",
    ".htm",
    ".pdf",
    ".docx",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp",
    ".mp3",
    ".wav",
    ".m4a",
    ".ogg",
    ".flac",
    ".aac",
]

# Optional internet access for public-facts lookup (e.g. the president of
# Uganda, the age of a public figure, why the sky is blue). On by default;
# simple public questions are answered automatically with a citation, while
# personal questions are refused before any lookup.
WEB_LOOKUP_ENABLED = os.environ.get("SOLIZAC_WEB", "1").strip().lower() not in {
    "0",
    "false",
    "off",
    "no",
    "disabled",
}
WEB_LOOKUP_TIMEOUT_SECONDS = float(os.environ.get("SOLIZAC_WEB_TIMEOUT", "7"))
WEB_LOOKUP_CACHE_HOURS = float(os.environ.get("SOLIZAC_WEB_CACHE_HOURS", "24"))

# --- Hosted deployment and accounts -------------------------------------
# ``SOLIZAC_ENV=production`` turns on the safe defaults: no demo seed, no dev
# login, secure cookies. Render sets the public URL explicitly because the
# browser-facing origin is not the same as the container's bind address.
ENV = os.environ.get("SOLIZAC_ENV", "development").strip().lower()
IS_PRODUCTION = ENV in {"production", "prod"}

HOST = os.environ.get("SOLIZAC_HOST") or (
    "0.0.0.0" if IS_PRODUCTION else "127.0.0.1"
)
PORT = int(
    os.environ.get("PORT")
    or os.environ.get("SOLIZAC_PORT")
    or "8765"
)
PUBLIC_URL = (
    os.environ.get("SOLIZAC_PUBLIC_URL")
    or os.environ.get("RENDER_EXTERNAL_URL")
    or f"http://{HOST}:{PORT}"
).rstrip("/")

GOOGLE_CLIENT_ID = (os.environ.get("GOOGLE_CLIENT_ID") or "").strip()
GOOGLE_CLIENT_SECRET = (os.environ.get("GOOGLE_CLIENT_SECRET") or "").strip()
AUTH_SESSION_DAYS = max(1, int(os.environ.get("SOLIZAC_AUTH_DAYS", "30")))
COOKIE_SECURE = os.environ.get(
    "SOLIZAC_COOKIE_SECURE", "1" if PUBLIC_URL.startswith("https://") else "0"
).strip().lower() not in {"0", "false", "off", "no"}
DEV_LOGIN = (
    os.environ.get("SOLIZAC_DEV_LOGIN", "0").strip().lower()
    in {"1", "true", "on", "yes"}
    and not IS_PRODUCTION
)
# Demo seeding is for local development and the investor walkthrough. A hosted
# production account starts with a clean workspace.
SEED_DEMO = os.environ.get(
    "SOLIZAC_SEED_DEMO", "0" if IS_PRODUCTION else "1"
).strip().lower() not in {"0", "false", "off", "no"}
DEMO_MODE = os.environ.get(
    "SOLIZAC_DEMO_MODE", "0" if IS_PRODUCTION else "1"
).strip().lower() not in {"0", "false", "off", "no"}

LANGUAGES = [
    {"code": "en", "label": "English", "native": "English"},
    {"code": "sw", "label": "Swahili", "native": "Kiswahili"},
    {"code": "lg", "label": "Luganda", "native": "Luganda", "beta": True},
]

LANGUAGE_NAMES = {"en": "English", "sw": "Swahili", "lg": "Luganda"}


def language_name(code: str | None) -> str:
    return LANGUAGE_NAMES.get((code or "en").lower(), "English")
