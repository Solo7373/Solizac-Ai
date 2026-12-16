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
import re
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
# Extra keys are for failover, not for multiplying a free-tier quota: Google
# counts Gemini quota per project, so keys from the same project share a limit.
# A paid tier (or Vertex AI quota) is the only honest way to stay up 24/7.
GEMINI_EXTRA_KEYS = tuple(
    dict.fromkeys(
        key.strip()
        for key in re.split(
            r"[,;\s]+", os.environ.get("SOLIZAC_GEMINI_API_KEYS", "")
        )
        if key.strip()
    )
)
GEMINI_MODEL = (
    os.environ.get("SOLIZAC_GEMINI_MODEL") or os.environ.get("GEMINI_MODEL") or "gemini-3.8-flash"
).strip()
# The teacher is intentionally multi-model: if a model id is retired or the
# primary is rate-limited, the adapter walks this ordered chain before falling
# back to the local composer. Operators can override the chain without a code
# change. Vendor/model names stay server-side; clients see "Solizac Teacher".
# As of December 2026, Gemini 3.8 Flash and 3.6 Flash are the current GA Flash
# models; `gemini-3.5-flash` is a legacy alias that auto-routes to 3.6 Flash.
GEMINI_MODEL_FALLBACKS = tuple(
    dict.fromkeys(
        name.strip()
        for name in re.split(
            r"[,;\s]+",
            os.environ.get(
                "SOLIZAC_GEMINI_MODELS",
                "gemini-3.6-flash,gemini-flash-latest",
            ),
        )
        if name.strip()
    )
)
GEMINI_BASE_URL = (
    os.environ.get("SOLIZAC_GEMINI_BASE_URL")
    or os.environ.get("GEMINI_BASE_URL")
    or "https://generativelanguage.googleapis.com/v1beta"
).rstrip("/")
GEMINI_TIMEOUT_SECONDS = float(
    os.environ.get("SOLIZAC_GEMINI_TIMEOUT") or os.environ.get("GEMINI_TIMEOUT") or "30"
)
# Interactive chat gets one overall deadline. When every attempt is exhausted,
# compose.py uses the local reply instead of making the member wait longer.
GEMINI_TOTAL_BUDGET_SECONDS = float(
    os.environ.get("SOLIZAC_GEMINI_BUDGET") or "45"
)
# Cap simultaneous teacher calls so a burst of chats does not trip the API's
# per-minute limit and turn every reply into a local fallback.
GEMINI_MAX_CONCURRENCY = max(
    1, int(os.environ.get("SOLIZAC_GEMINI_MAX_CONCURRENCY", "4"))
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
# Preview-only guest access. When explicitly enabled together with
# SOLIZAC_PROVIDER=demo, visitors can open a disposable demo workspace without
# an email code. Real accounts still require a verified email, and the flag is
# ignored for hosted teachers so it can never open anonymous Gemini usage.
DEMO_ACCESS = os.environ.get(
    "SOLIZAC_DEMO_ACCESS", "0"
).strip().lower() in {"1", "true", "on", "yes"}

# --- Email verification -------------------------------------------------
# Accounts are personal and created only after a one-time code is verified.
# Codes are stored as hashes, expire quickly and are rate-limited. Debug mode
# is a local-only convenience: it returns the code in the API response and
# never sends mail. It is forcibly disabled in production.
def _env_flag(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in {"1", "true", "on", "yes"}


# How long a code stays valid, how long before another can be requested, and
# how many wrong guesses consume the code. The defaults are tuned for email.
OTP_TTL_SECONDS = max(60, int(os.environ.get("SOLIZAC_OTP_TTL", "600")))
OTP_RESEND_SECONDS = max(10, int(os.environ.get("SOLIZAC_OTP_RESEND", "45")))
OTP_MAX_ATTEMPTS = max(1, int(os.environ.get("SOLIZAC_OTP_ATTEMPTS", "5")))

# Local development shows the code on the sign-in card instead of sending mail,
# so the full verification flow can be tested before SMTP credentials exist.
# Production always forces this off, even if the variable is set by mistake.
OTP_DEBUG = _env_flag("SOLIZAC_OTP_DEBUG", "0" if IS_PRODUCTION else "1") and not IS_PRODUCTION

# Email delivery. Two transports are supported and both fail closed when their
# credentials are missing:
#   * Brevo transactional email over HTTPS. This works on Render's free web
#     plan, which blocks outbound SMTP ports 465 and 587. The free plan allows
#     300 emails/day and requires a verified sender address.
#   * SMTP (Gmail app password or another provider). On Render this needs a paid
#     instance, with port 465 (SMTP_SSL=1) or 587 (SMTP_STARTTLS=1). Port 25 is
#     blocked on every plan.
# SOLIZAC_EMAIL_PROVIDER is auto (default), brevo or smtp. In auto mode Brevo
# wins when its API key and a sender address are set, then SMTP.
EMAIL_PROVIDER = (os.environ.get("SOLIZAC_EMAIL_PROVIDER") or "auto").strip().lower()
SMTP_HOST = (os.environ.get("SOLIZAC_SMTP_HOST") or "").strip()
SMTP_SSL = _env_flag("SOLIZAC_SMTP_SSL")
SMTP_PORT = int(
    os.environ.get("SOLIZAC_SMTP_PORT") or ("465" if SMTP_SSL else "587")
)
SMTP_USER = (os.environ.get("SOLIZAC_SMTP_USER") or "").strip()
SMTP_PASSWORD = os.environ.get("SOLIZAC_SMTP_PASSWORD") or ""
# Sender address shown in the email. Falls back to the SMTP username, which is
# what Gmail-style providers usually require.
SMTP_FROM = (
    os.environ.get("SOLIZAC_SMTP_FROM") or SMTP_USER or ""
).strip()
# Shared sender for Brevo and SMTP. SOLIZAC_EMAIL_FROM is preferred; the older
# SOLIZAC_SMTP_FROM setting keeps working.
EMAIL_FROM = (os.environ.get("SOLIZAC_EMAIL_FROM") or SMTP_FROM).strip()
# STARTTLS and implicit TLS are mutually exclusive; never enable both.
SMTP_STARTTLS = _env_flag(
    "SOLIZAC_SMTP_STARTTLS", "0" if SMTP_SSL else "1"
) and not SMTP_SSL
SMTP_TIMEOUT_SECONDS = float(os.environ.get("SOLIZAC_SMTP_TIMEOUT", "20"))
EMAIL_TIMEOUT_SECONDS = float(
    os.environ.get("SOLIZAC_EMAIL_TIMEOUT")
    or os.environ.get("SOLIZAC_SMTP_TIMEOUT")
    or "20"
)
# Brevo API key (secret). Never commit it; set it in the hosting dashboard.
BREVO_API_KEY = (os.environ.get("SOLIZAC_BREVO_API_KEY") or "").strip()
# Public contact for privacy/terms requests. Defaults to the verified sender
# mailbox so the legal pages never invent an address; set it explicitly when a
# dedicated support mailbox exists.
CONTACT_EMAIL = (
    os.environ.get("SOLIZAC_CONTACT_EMAIL") or EMAIL_FROM
).strip()

# Optional operator-only diagnostics. When set, GET /api/operator/teacher
# returns vendor/model/key health to a caller presenting this token. The route
# is hidden (404) when the token is unset or wrong, so public clients never see
# provider internals.
OPERATOR_TOKEN = (os.environ.get("SOLIZAC_OPERATOR_TOKEN") or "").strip()

# --- Backups ------------------------------------------------------------
# The hosted app keeps accounts and chats on one persistent disk, so a daily
# consistent snapshot is the difference between a bad deploy and a lost
# workspace. Production enables this automatically; local runs stay quiet.
BACKUP_ENABLED = _env_flag(
    "SOLIZAC_BACKUP_ENABLED", "1" if IS_PRODUCTION else "0"
)
# None means "next to the active database", which keeps tests and local
# overrides from writing into the default data folder.
BACKUP_DIR = (
    Path(os.environ["SOLIZAC_BACKUP_DIR"])
    if os.environ.get("SOLIZAC_BACKUP_DIR")
    else None
)
BACKUP_KEEP = max(1, int(os.environ.get("SOLIZAC_BACKUP_KEEP", "7")))
BACKUP_INTERVAL_HOURS = max(
    1.0, float(os.environ.get("SOLIZAC_BACKUP_HOURS", "24"))
)

LANGUAGES = [
    {"code": "en", "label": "English", "native": "English"},
    {"code": "sw", "label": "Swahili", "native": "Kiswahili"},
    {"code": "lg", "label": "Luganda", "native": "Luganda", "beta": True},
    {"code": "fr", "label": "French", "native": "Français"},
]

LANGUAGE_NAMES = {"en": "English", "sw": "Swahili", "lg": "Luganda", "fr": "French"}


def language_name(code: str | None) -> str:
    return LANGUAGE_NAMES.get((code or "en").lower(), "English")
