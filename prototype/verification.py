"""Email one-time codes for personal accounts.

A member enters an email address, receives a six-digit code, and only after the
code matches does Solizac create the account. Codes are stored as HMAC hashes,
expire quickly, are single-use and are rate-limited per address and per client.

The sign-up handshake has three distinct states, each enforced by the server:

1. ``issue_code`` stores a hashed code and sends the plain code by email.
2. ``verify_code`` checks the code and consumes it; only then does the caller
   receive a short-lived registration token bound to the verified address.
3. ``register_email_user`` (in ``auth.py``) creates the account from that token.

Debug mode is for local testing only: it prints the code to the server terminal
and returns it in the API response instead of sending mail. Production forces
it off, so missing email delivery configuration fails closed with a clear
error. Two transports are supported: Brevo's transactional email API over
HTTPS (works on Render's free web plan, where outbound SMTP ports 25/465/587
are blocked) and SMTP on port 465 (implicit TLS) or 587 (STARTTLS) for paid
Render instances or self-hosting.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import logging
import re
import secrets
import smtplib
import ssl
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any

import httpx

from . import config, db

logger = logging.getLogger(__name__)

# Deliberately conservative: one @, no whitespace, and a dot in the domain.
# Full RFC validation is the mail provider's job; this rejects obvious mistakes
# before we ever open a network connection.
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s.]+(?:\.[^@\s.]+)+$")
MAX_CODES_PER_HOUR = 8
REGISTRATION_TTL_SECONDS = 600
BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
EMAIL_SENDER_NAME = "Solizac AI"


class VerificationError(RuntimeError):
    """A safe, member-facing failure with an optional HTTP status/Retry-After."""

    def __init__(
        self,
        message: str,
        *,
        status: int = 400,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat(timespec="seconds")


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def selected_email_provider() -> str | None:
    """Return the active email transport, or None when it is not configured.

    ``SOLIZAC_EMAIL_PROVIDER`` may pin ``brevo`` or ``smtp``. In ``auto`` mode
    Brevo is preferred when both its API key and a sender address exist, since
    HTTPS works on free and paid Render services; SMTP is the fallback. Unknown
    values fail closed rather than guessing a transport.
    """
    choice = (config.EMAIL_PROVIDER or "auto").strip().lower()
    brevo_ready = bool(config.BREVO_API_KEY and config.EMAIL_FROM)
    smtp_ready = bool(config.SMTP_HOST and config.EMAIL_FROM)
    if choice == "brevo":
        return "brevo" if brevo_ready else None
    if choice == "smtp":
        return "smtp" if smtp_ready else None
    if choice in {"", "auto"}:
        if brevo_ready:
            return "brevo"
        return "smtp" if smtp_ready else None
    return None


def email_configured() -> bool:
    return selected_email_provider() is not None


def debug_enabled() -> bool:
    return bool(config.OTP_DEBUG) and not config.IS_PRODUCTION


def available() -> bool:
    """True when a member can actually receive an email code."""
    return email_configured() or debug_enabled()


def normalize_email(raw: str | None) -> str:
    email = (raw or "").strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise VerificationError("Enter a valid email address.")
    return email


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if not domain:
        return email
    if len(local) <= 2:
        shown = local[:1] + "•"
    else:
        shown = local[:2] + "•" * max(1, len(local) - 2)
    return f"{shown}@{domain}"


def clean_name(raw: str | None) -> str:
    name = " ".join((raw or "").split())
    if len(name) < 2:
        raise VerificationError("Tell me the name you want me to use.")
    if len(name) > 80:
        raise VerificationError("Keep the name under 80 characters.")
    if any(ord(char) < 32 for char in name):
        raise VerificationError("That name contains characters I can't use.")
    return name


def suggest_name(email: str) -> str:
    local = email.split("@", 1)[0]
    parts = [part for part in re.split(r"[._+\-]+", local) if part]
    suggestion = " ".join(part[:1].upper() + part[1:] for part in parts)
    return suggestion[:80] if len(suggestion) >= 2 else "Friend"


def _secret() -> bytes:
    """Return the per-database HMAC key, creating it once.

    The key lives in SQLite so plain codes never appear in the database. It is
    not a defence against a full database compromise (the key is in the same
    file), but it keeps codes out of backups, logs and casual table reads. The
    real brute-force defence is the short TTL and the per-code attempt limit.
    """
    row = db.fetchone("SELECT value FROM meta WHERE key = 'otp_secret'")
    if row and row.get("value"):
        try:
            return bytes.fromhex(row["value"])
        except ValueError:
            pass
    secret = secrets.token_hex(32)
    db.execute(
        "INSERT INTO meta (key, value) VALUES ('otp_secret', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (secret,),
    )
    return bytes.fromhex(secret)


def _hash_code(destination: str, code: str) -> str:
    message = f"{destination}:{code}".encode("utf-8")
    return hmac.new(_secret(), message, hashlib.sha256).hexdigest()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def cleanup_expired() -> None:
    cutoff = (_now() - timedelta(days=1)).isoformat(timespec="seconds")
    db.execute(
        "DELETE FROM verification_codes WHERE expires_at < ?", (cutoff,)
    )
    db.execute(
        "DELETE FROM pending_registrations WHERE expires_at < ?", (cutoff,)
    )


async def issue_code(raw_email: str) -> dict[str, Any]:
    """Create a fresh code and deliver it, or fail without leaking a code.

    Every check here happens before the code is generated, so a throttled
    request cannot receive a usable value. If delivery fails, the stored row is
    deleted so a retry does not silently sit behind the resend cooldown.
    """
    email = normalize_email(raw_email)
    provider = selected_email_provider()
    if not (provider or debug_enabled()):
        raise VerificationError(
            "Email verification is not configured on this server yet.",
            status=503,
        )

    # Per-address cooldown. This is separate from the in-process per-client
    # limiter in app.py: one protects a person's inbox, the other protects the
    # server from a single noisy client.
    now = _now()
    recent = db.fetchone(
        "SELECT created_at FROM verification_codes "
        "WHERE destination = ? ORDER BY created_at DESC LIMIT 1",
        (email,),
    )
    if recent:
        created = _parse(recent.get("created_at"))
        if created:
            elapsed = (now - created).total_seconds()
            wait = config.OTP_RESEND_SECONDS - elapsed
            if wait > 0:
                seconds = int(wait) + 1
                unit = "second" if seconds == 1 else "seconds"
                raise VerificationError(
                    f"Wait {seconds} {unit} before requesting another code.",
                    status=429,
                    retry_after=seconds,
                )

    # Hourly cap on one address. Keeps a compromised form from being used to
    # bombard a member or burn the SMTP provider's quota.
    hour_ago = (now - timedelta(hours=1)).isoformat(timespec="seconds")
    recent_count = db.fetchone(
        "SELECT COUNT(*) AS count FROM verification_codes "
        "WHERE destination = ? AND created_at >= ?",
        (email, hour_ago),
    )
    if recent_count and int(recent_count["count"]) >= MAX_CODES_PER_HOUR:
        raise VerificationError(
            "Too many codes for that address. Try again later.",
            status=429,
            retry_after=3600,
        )

    cleanup_expired()
    # 100000–999999 keeps all six digits significant and avoids leading-zero
    # display bugs. secrets.randbelow is suitable for a one-time code.
    code = f"{secrets.randbelow(900_000) + 100_000:06d}"
    code_id = "otp_" + uuid.uuid4().hex[:12]
    expires = now + timedelta(seconds=config.OTP_TTL_SECONDS)
    db.execute(
        "INSERT INTO verification_codes "
        "(id, channel, destination, code_hash, attempts, created_at, expires_at) "
        "VALUES (?, 'email', ?, ?, 0, ?, ?)",
        (
            code_id,
            email,
            _hash_code(email, code),
            now.isoformat(timespec="seconds"),
            expires.isoformat(timespec="seconds"),
        ),
    )

    # Local development can display the code instead of sending mail. The
    # production check lives in config, so this branch cannot be reached when
    # SOLIZAC_ENV=production, even if the debug variable was set by mistake.
    if debug_enabled():
        print(
            f"[solizac] local verification code for {email}: {code}",
            flush=True,
        )
    else:
        try:
            if provider == "brevo":
                await _send_brevo_email(email, code)
            else:
                # smtplib is blocking; run it off the event loop so one slow
                # mail server does not stall every other request.
                await asyncio.to_thread(_send_email_sync, email, code)
        except Exception as exc:
            db.execute("DELETE FROM verification_codes WHERE id = ?", (code_id,))
            # Keep the provider reason in the server log (without secrets or
            # response bodies) while clients only see a generic message.
            logger.warning(
                "Verification email delivery via %s failed: %s",
                provider or "unconfigured",
                exc,
            )
            raise VerificationError(
                "I couldn't send the email. Check the email delivery settings and try again.",
                status=503,
            ) from exc

    result: dict[str, Any] = {
        "ok": True,
        "channel": "email",
        "email": email,
        "masked": mask_email(email),
        "expires_in": config.OTP_TTL_SECONDS,
        "resend_in": config.OTP_RESEND_SECONDS,
    }
    if debug_enabled():
        result["debug_code"] = code
    return result


def _verification_message(code: str) -> tuple[str, str, str]:
    """Return the subject, plain-text body and HTML body for a sign-in code."""
    minutes = max(1, config.OTP_TTL_SECONDS // 60)
    subject = "Your Solizac verification code"
    text = (
        "Hi,\n\n"
        f"Your Solizac verification code is: {code}\n\n"
        f"It expires in {minutes} minutes and can be used once.\n"
        "If you didn't ask to sign in, you can ignore this email.\n\n"
        "— Solizac"
    )
    html_body = (
        "<p>Hi,</p>"
        "<p>Your Solizac verification code is: "
        f"<strong>{html.escape(code)}</strong></p>"
        f"<p>It expires in {minutes} minutes and can be used once.</p>"
        "<p>If you didn't ask to sign in, you can ignore this email.</p>"
        "<p>— Solizac</p>"
    )
    return subject, text, html_body


def _send_email_sync(email: str, code: str) -> None:
    """Send the code over SMTP from a worker thread.

    Port 465 uses implicit TLS (SMTP_SSL); port 587 uses STARTTLS. The two are
    configured separately because mixing them up produces a timeout that looks
    like bad credentials. Render blocks port 25 on every plan and blocks 465/587
    on free services, so this path requires a paid instance or self-hosting.
    """
    if not (config.SMTP_HOST and config.EMAIL_FROM):
        raise VerificationError(
            "Email verification is not configured on this server yet.",
            status=503,
        )

    subject, text, _html_body = _verification_message(code)
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((EMAIL_SENDER_NAME, config.EMAIL_FROM))
    message["To"] = email
    message.set_content(text)

    context = ssl.create_default_context()
    if config.SMTP_SSL:
        server: smtplib.SMTP = smtplib.SMTP_SSL(
            config.SMTP_HOST,
            config.SMTP_PORT,
            timeout=config.EMAIL_TIMEOUT_SECONDS,
            context=context,
        )
    else:
        server = smtplib.SMTP(
            config.SMTP_HOST,
            config.SMTP_PORT,
            timeout=config.EMAIL_TIMEOUT_SECONDS,
        )
    try:
        server.ehlo()
        if config.SMTP_STARTTLS:
            server.starttls(context=context)
            server.ehlo()
        if config.SMTP_USER and config.SMTP_PASSWORD:
            server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        server.send_message(message)
    finally:
        try:
            server.quit()
        except Exception:
            pass


async def _send_brevo_email(email: str, code: str) -> None:
    """Send the code through Brevo's HTTPS transactional email API.

    This uses port 443 instead of SMTP, so it works on Render's free web plan.
    The API key is sent only in the ``api-key`` header and is never logged.
    """
    if not (config.BREVO_API_KEY and config.EMAIL_FROM):
        raise VerificationError(
            "Email verification is not configured on this server yet.",
            status=503,
        )

    subject, text, html_body = _verification_message(code)
    payload = {
        "sender": {"name": EMAIL_SENDER_NAME, "email": config.EMAIL_FROM},
        "to": [{"email": email}],
        "subject": subject,
        "textContent": text,
        "htmlContent": html_body,
    }
    async with httpx.AsyncClient(timeout=config.EMAIL_TIMEOUT_SECONDS) as client:
        response = await client.post(
            BREVO_API_URL,
            json=payload,
            headers={
                "api-key": config.BREVO_API_KEY,
                "accept": "application/json",
            },
        )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Brevo transactional email returned HTTP {response.status_code}"
        )


def verify_code(raw_email: str, raw_code: str) -> dict[str, Any]:
    """Check the newest unconsumed code for an address.

    The code is compared in constant time. A wrong guess increments the attempt
    count before returning; hitting the limit consumes the code. On success all
    outstanding codes for that address are consumed so an older email cannot be
    replayed.
    """
    email = normalize_email(raw_email)
    code = "".join(char for char in (raw_code or "") if char.isdigit())
    if len(code) != 6:
        raise VerificationError("Enter the six-digit code from the email.")

    row = db.fetchone(
        "SELECT * FROM verification_codes "
        "WHERE destination = ? AND consumed_at IS NULL "
        "ORDER BY created_at DESC LIMIT 1",
        (email,),
    )
    if not row:
        raise VerificationError("That code is no longer valid. Request a new one.")

    now = _now()
    expires = _parse(row.get("expires_at"))
    if not expires or expires <= now:
        db.execute(
            "UPDATE verification_codes SET consumed_at = ? WHERE id = ?",
            (_now_iso(), row["id"]),
        )
        raise VerificationError("That code expired. Request a new one.")

    attempts = int(row.get("attempts") or 0)
    if attempts >= config.OTP_MAX_ATTEMPTS:
        db.execute(
            "UPDATE verification_codes SET consumed_at = ? WHERE id = ?",
            (_now_iso(), row["id"]),
        )
        raise VerificationError("Too many tries. Request a new code.")

    if not hmac.compare_digest(row["code_hash"], _hash_code(email, code)):
        attempts += 1
        if attempts >= config.OTP_MAX_ATTEMPTS:
            db.execute(
                "UPDATE verification_codes SET attempts = ?, consumed_at = ? WHERE id = ?",
                (attempts, _now_iso(), row["id"]),
            )
            raise VerificationError("Too many tries. Request a new code.")
        db.execute(
            "UPDATE verification_codes SET attempts = ? WHERE id = ?",
            (attempts, row["id"]),
        )
        raise VerificationError("That code doesn't match. Try again.")

    db.execute(
        "UPDATE verification_codes SET consumed_at = ? "
        "WHERE destination = ? AND consumed_at IS NULL",
        (_now_iso(), email),
    )
    return {"channel": "email", "destination": email}


def create_registration_token(email: str) -> str:
    """Hand the browser a short-lived proof that it controls this address.

    Only the SHA-256 hash is stored. The token is single-use and expires after
    ten minutes, so the name step cannot later be replayed by another client.
    """
    token = secrets.token_urlsafe(32)
    now = _now()
    db.execute(
        "INSERT INTO pending_registrations "
        "(token_hash, channel, destination, created_at, expires_at) "
        "VALUES (?, 'email', ?, ?, ?)",
        (
            _hash_token(token),
            email,
            now.isoformat(timespec="seconds"),
            (now + timedelta(seconds=REGISTRATION_TTL_SECONDS)).isoformat(
                timespec="seconds"
            ),
        ),
    )
    return token


def consume_registration_token(token: str) -> str:
    token_hash = _hash_token((token or "").strip())
    row = db.fetchone(
        "SELECT * FROM pending_registrations WHERE token_hash = ?", (token_hash,)
    )
    if not row:
        raise VerificationError("That registration link expired. Request a new code.")
    db.execute(
        "DELETE FROM pending_registrations WHERE token_hash = ?", (token_hash,)
    )
    expires = _parse(row.get("expires_at"))
    if not expires or expires <= _now():
        raise VerificationError("That registration link expired. Request a new code.")
    return str(row["destination"])
