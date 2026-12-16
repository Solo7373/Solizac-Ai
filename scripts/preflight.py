"""Read-only deployment preflight for Solizac.

Run this with the target environment's variables loaded, either locally before
deploying or from a Render Shell after deploy:

    python scripts/preflight.py
    python scripts/preflight.py --json

It never sends email, calls an AI provider, writes to the database, or prints
secret values. Exit code 0 means no FAIL checks; WARN checks are non-blocking.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Allow running the script directly from the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prototype import config, verification  # noqa: E402

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s.]+(?:\.[^@\s.]+)+$")
VALID_EMAIL_PROVIDERS = {"auto", "brevo", "smtp"}


@dataclass
class Check:
    name: str
    status: str  # "pass", "warn" or "fail"
    detail: str


def _env_flag(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in {
        "1",
        "true",
        "on",
        "yes",
    }


def _nearest_existing(path: Path) -> Path:
    current = path
    while not current.exists() and current != current.parent:
        current = current.parent
    return current


def _writable_dir(path: Path) -> bool:
    parent = _nearest_existing(path)
    return parent.is_dir() and os.access(parent, os.W_OK)


def _sqlite_quick_check(path: Path) -> bool | None:
    """Return True/False for an existing database, None when it does not exist."""
    if not path.exists():
        return None
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
        finally:
            conn.close()
    except (sqlite3.Error, OSError, ValueError):
        return False
    return bool(row and row[0] == "ok")


def _on_render() -> bool:
    return any(
        os.environ.get(name)
        for name in ("RENDER", "RENDER_SERVICE_ID", "RENDER_EXTERNAL_URL")
    )


def _is_persistent_render_path(path: Path) -> bool:
    text = str(path).replace("\\", "/")
    return text == "/var/data" or text.startswith("/var/data/")


def run_checks() -> list[Check]:
    """Inspect the loaded configuration and return pass/warn/fail rows."""
    checks: list[Check] = []

    def add(name: str, status: str, detail: str) -> None:
        checks.append(Check(name=name, status=status, detail=detail))

    provider_name = (config.PROVIDER or "auto").strip().lower()
    demo_access_flag = bool(getattr(config, "DEMO_ACCESS", False))
    demo_access_active = demo_access_flag and provider_name == "demo"

    # --- Environment and public origin ---------------------------------
    if config.IS_PRODUCTION:
        add("environment", "pass", "SOLIZAC_ENV is production.")
    else:
        add(
            "environment",
            "fail",
            f"SOLIZAC_ENV must be production for a public deploy (currently {config.ENV!r}).",
        )

    if config.PUBLIC_URL.startswith("https://"):
        add("public_url", "pass", f"HTTPS origin: {config.PUBLIC_URL}")
    else:
        add(
            "public_url",
            "fail",
            f"Public origin must use HTTPS (currently {config.PUBLIC_URL!r}).",
        )

    if config.COOKIE_SECURE:
        add("session_cookie", "pass", "Secure session cookie flag is enabled.")
    else:
        add(
            "session_cookie",
            "fail",
            "Session cookie is not Secure; HTTPS deployments must not allow it over HTTP.",
        )

    unsafe_flags = [
        name
        for name, enabled in (
            ("SOLIZAC_SEED_DEMO", config.SEED_DEMO),
            ("SOLIZAC_DEMO_MODE", config.DEMO_MODE),
            ("SOLIZAC_DEV_LOGIN", config.DEV_LOGIN),
            ("SOLIZAC_OTP_DEBUG", config.OTP_DEBUG),
        )
        if enabled
    ]
    if unsafe_flags:
        add(
            "production_flags",
            "fail",
            "Development features are enabled: " + ", ".join(unsafe_flags),
        )
    else:
        add(
            "production_flags",
            "pass",
            "Demo seeding, demo mode, dev login and debug codes are off.",
        )

    # --- Database and backups ------------------------------------------
    db_path = Path(config.DB_PATH).expanduser()
    quick_check = _sqlite_quick_check(db_path)
    if not _writable_dir(db_path.parent):
        add(
            "database",
            "fail",
            f"Database folder is not writable: {db_path.parent}",
        )
    elif quick_check is False:
        add(
            "database",
            "fail",
            f"SQLite quick_check failed for {db_path}",
        )
    else:
        state = (
            "existing database passed quick_check"
            if quick_check
            else "database will be created on first start"
        )
        add("database", "pass", f"SQLite at {db_path} ({state}).")
    if _on_render() and not _is_persistent_render_path(db_path):
        add(
            "persistent_disk",
            "warn",
            "SQLite is not under /var/data; on Render without a persistent disk "
            "accounts and chats reset on restart or redeploy (free preview only).",
        )

    if not config.BACKUP_ENABLED:
        add(
            "backups",
            "warn",
            "SOLIZAC_BACKUP_ENABLED is off; enable a disk and daily snapshots before real use.",
        )
    else:
        backup_dir = (
            Path(config.BACKUP_DIR).expanduser()
            if config.BACKUP_DIR
            else db_path.parent / "backups"
        )
        if _writable_dir(backup_dir):
            add(
                "backups",
                "pass",
                f"Snapshots in {backup_dir} (keep {config.BACKUP_KEEP}, "
                f"every {config.BACKUP_INTERVAL_HOURS:g}h).",
            )
        else:
            add(
                "backups",
                "fail",
                f"Backup folder is not writable: {backup_dir}",
            )

    # --- Email delivery -------------------------------------------------
    choice = (config.EMAIL_PROVIDER or "auto").strip().lower()
    provider = verification.selected_email_provider()
    if choice not in VALID_EMAIL_PROVIDERS:
        add(
            "email_delivery",
            "fail",
            f"SOLIZAC_EMAIL_PROVIDER={choice!r} is invalid; use auto, brevo or smtp.",
        )
    elif provider is None:
        fix = (
            "set SOLIZAC_BREVO_API_KEY and SOLIZAC_EMAIL_FROM (or SOLIZAC_SMTP_FROM)"
            if choice in {"auto", "brevo"}
            else "set SOLIZAC_SMTP_HOST and SOLIZAC_EMAIL_FROM (or SOLIZAC_SMTP_FROM)"
        )
        if demo_access_active:
            add(
                "email_delivery",
                "warn",
                "No email transport configured; this preview is usable through the "
                "no-signup demo workspace. Add Brevo to test verified accounts.",
            )
        else:
            add(
                "email_delivery",
                "fail",
                f"Email sign-in has no working transport; {fix}.",
            )
    elif provider == "brevo":
        add(
            "email_delivery",
            "pass",
            f"Brevo HTTPS API selected (sender {config.EMAIL_FROM}); works on Render free or paid.",
        )
    else:
        smtp_problems: list[str] = []
        ssl_flag = _env_flag("SOLIZAC_SMTP_SSL")
        starttls_flag = _env_flag(
            "SOLIZAC_SMTP_STARTTLS", "0" if ssl_flag else "1"
        )
        if ssl_flag and starttls_flag:
            smtp_problems.append(
                "SOLIZAC_SMTP_SSL and SOLIZAC_SMTP_STARTTLS are both enabled"
            )
        if config.SMTP_PORT not in {465, 587}:
            smtp_problems.append(
                f"port {config.SMTP_PORT} is not 465 or 587 (Render blocks other SMTP ports)"
            )
        if smtp_problems:
            add("email_delivery", "fail", "; ".join(smtp_problems) + ".")
        else:
            mode = "implicit TLS" if config.SMTP_SSL else "STARTTLS"
            detail = f"SMTP {config.SMTP_HOST}:{config.SMTP_PORT} ({mode})."
            if _on_render():
                add(
                    "email_delivery",
                    "warn",
                    detail + " On Render, SMTP requires a paid instance; use Brevo on the free plan.",
                )
            else:
                add("email_delivery", "pass", detail)

    contact = (config.CONTACT_EMAIL or "").strip()
    if not contact:
        if demo_access_active:
            add(
                "contact_email",
                "warn",
                "No public contact address on this demo preview; set "
                "SOLIZAC_CONTACT_EMAIL before a real launch.",
            )
        else:
            add(
                "contact_email",
                "fail",
                "No public contact address; set SOLIZAC_CONTACT_EMAIL or a sender address.",
            )
    elif not EMAIL_RE.match(contact):
        add(
            "contact_email",
            "fail",
            f"Public contact address is not a valid email: {contact!r}",
        )
    else:
        add("contact_email", "pass", f"Public contact: {contact}")

    # --- Teacher, optional sign-in, diagnostics -------------------------
    if demo_access_flag:
        if demo_access_active:
            add(
                "demo_access",
                "warn",
                "No-signup guest demo is enabled (SOLIZAC_DEMO_ACCESS=1 with "
                "SOLIZAC_PROVIDER=demo). Real accounts still require email "
                "verification; use the durable blueprint before launch.",
            )
        else:
            add(
                "demo_access",
                "fail",
                "SOLIZAC_DEMO_ACCESS only works when SOLIZAC_PROVIDER=demo; "
                f"currently {provider_name!r}. Remove the flag or switch to demo.",
            )
    gemini_keys = [config.GEMINI_API_KEY, *config.GEMINI_EXTRA_KEYS]
    if provider_name == "gemini":
        if not any(key.strip() for key in gemini_keys if isinstance(key, str)):
            add(
                "teacher",
                "fail",
                "SOLIZAC_PROVIDER=gemini requires SOLIZAC_GEMINI_API_KEY.",
            )
        else:
            add(
                "teacher",
                "pass",
                f"Gemini teacher configured: {config.GEMINI_MODEL} with "
                f"{len(config.GEMINI_MODEL_FALLBACKS)} fallback model(s); "
                "remember billing and quota alerts for 24/7 service.",
            )
    elif provider_name == "solizac":
        if not config.SOLIZAC_API_URL:
            add("teacher", "fail", "SOLIZAC_PROVIDER=solizac requires SOLIZAC_API_URL.")
        elif not config.SOLIZAC_API_KEY:
            add(
                "teacher",
                "warn",
                "SOLIZAC_PROVIDER=solizac has no SOLIZAC_API_KEY; make sure the API is internal-only.",
            )
        else:
            add("teacher", "pass", f"Solizac API configured at {config.SOLIZAC_API_URL}.")
    elif provider_name == "ollama":
        add("teacher", "pass", f"Local Ollama teacher at {config.OLLAMA_URL}.")
    elif provider_name == "demo":
        add(
            "teacher",
            "warn",
            "SOLIZAC_PROVIDER=demo; hosted teacher is not active and /api/health reports the demo engine.",
        )
    elif provider_name == "auto":
        if any(key.strip() for key in gemini_keys if isinstance(key, str)):
            add("teacher", "pass", "auto provider will use the configured hosted teacher.")
        else:
            add(
                "teacher",
                "warn",
                "auto provider has no Gemini key; it will fall back to local/demo replies.",
            )
    else:
        add(
            "teacher",
            "warn",
            f"Unknown SOLIZAC_PROVIDER={provider_name!r}; expected demo, ollama, gemini, solizac or auto.",
        )

    google_id = bool(config.GOOGLE_CLIENT_ID)
    google_secret = bool(config.GOOGLE_CLIENT_SECRET)
    if google_id != google_secret:
        add(
            "google_signin",
            "fail",
            "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set together.",
        )
    elif google_id:
        add("google_signin", "pass", "Google sign-in is configured.")
    else:
        add("google_signin", "pass", "Google sign-in is disabled (optional).")

    token = config.OPERATOR_TOKEN or ""
    if not token:
        add(
            "operator_diagnostics",
            "pass",
            "Operator diagnostics disabled; /api/operator/teacher returns 404.",
        )
    elif len(token) < 24:
        add(
            "operator_diagnostics",
            "warn",
            f"SOLIZAC_OPERATOR_TOKEN is short ({len(token)} chars); use at least 24 random characters.",
        )
    else:
        add(
            "operator_diagnostics",
            "pass",
            "Operator diagnostics enabled with a token (value hidden).",
        )

    return checks


def summarize(checks: list[Check]) -> dict[str, Any]:
    passed = sum(1 for check in checks if check.status == "pass")
    warnings = sum(1 for check in checks if check.status == "warn")
    failed = sum(1 for check in checks if check.status == "fail")
    return {
        "ok": failed == 0,
        "checks": [asdict(check) for check in checks],
        "summary": {"passed": passed, "warnings": warnings, "failed": failed},
    }


def render_text(checks: list[Check]) -> str:
    lines = ["Solizac deployment preflight", ""]
    for check in checks:
        lines.append(f"[{check.status.upper():4}] {check.name}: {check.detail}")
    summary = summarize(checks)["summary"]
    lines.extend(
        [
            "",
            f"{summary['passed']} passed, {summary['warnings']} warnings, "
            f"{summary['failed']} failed",
        ]
    )
    if summary["failed"]:
        lines.append("Result: NOT READY - fix the FAIL checks above.")
    elif summary["warnings"]:
        lines.append("Result: READY WITH WARNINGS - review the WARN checks above.")
    else:
        lines.append("Result: READY")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only deployment preflight for Solizac."
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON instead of text.",
    )
    args = parser.parse_args(argv)
    checks = run_checks()
    if args.json:
        print(json.dumps(summarize(checks), indent=2))
    else:
        print(render_text(checks))
    return 1 if any(check.status == "fail" for check in checks) else 0


if __name__ == "__main__":
    raise SystemExit(main())
