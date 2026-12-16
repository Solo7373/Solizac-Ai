"""Accounts, email verification, Google sign-in and HTTP-only sessions.

Authentication is deliberately separate from the language model. The model can
suggest that someone signs in, but only this module can create a user, bind a
session cookie or release an account's data.

Personal accounts are normally created after an email one-time code is verified
(see ``verification.py``). Google is an optional second method. Every account is
still identified by the verified email, so the same person keeps one workspace.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from . import config, consent, db, verification

COOKIE_NAME = "solizac_session"
STATE_TTL_SECONDS = 600
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

_RATE_BUCKETS: dict[str, list[float]] = {}


class AuthError(RuntimeError):
    pass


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


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def google_configured() -> bool:
    return bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET)


def dev_login_enabled() -> bool:
    return bool(config.DEV_LOGIN) and not config.IS_PRODUCTION


DEMO_GUEST_DOMAIN = "demo.solizac.invalid"


def demo_access_enabled() -> bool:
    """Return whether the open, disposable preview demo is enabled.

    It is deliberately limited to the deterministic demo provider. If an
    operator switches the preview to Gemini or another hosted teacher, guest
    access closes automatically instead of exposing paid quota anonymously.
    """
    return bool(config.DEMO_ACCESS) and config.PROVIDER == "demo"


def is_guest_user(user_id: str) -> bool:
    if not user_id:
        return False
    row = db.fetchone(
        "SELECT 1 FROM user_identities WHERE user_id = ? AND provider = 'demo'",
        (user_id,),
    )
    return bool(row)


def create_demo_guest() -> dict[str, Any]:
    """Create a disposable guest workspace for the preview demo.

    This is not a personal account: there is no real inbox, no email
    verification and no way to sign back into the same guest workspace from
    another browser. The random address is under the reserved ``.invalid``
    domain so it can never collide with or receive mail.
    """
    if not demo_access_enabled():
        raise AuthError("Demo access is not enabled.")
    handle = "guest-" + secrets.token_hex(6)
    return upsert_user(
        "demo",
        handle,
        f"{handle}@{DEMO_GUEST_DOMAIN}",
        "Guest",
        "",
    )


def rate_limited(key: str, limit: int = 12, window: float = 60.0) -> bool:
    """Small in-process limiter for auth endpoints.

    A single Render instance is the target for tonight, so per-process state is
    enough. If the service scales horizontally this should move to the database
    or a shared cache.
    """
    now = time.monotonic()
    bucket = [entry for entry in _RATE_BUCKETS.get(key, []) if now - entry < window]
    if len(bucket) >= limit:
        _RATE_BUCKETS[key] = bucket
        return True
    bucket.append(now)
    _RATE_BUCKETS[key] = bucket
    return False


def upsert_user(
    provider: str,
    subject: str,
    email: str,
    name: str | None = None,
    picture: str | None = None,
) -> dict[str, Any]:
    """Link a trusted provider identity to one personal account.

    Only server-side OAuth/debug code calls this with a profile that has already
    been verified. Email-code registration uses ``register_email_user`` instead.
    A name chosen by the member is preserved when a second sign-in method is
    linked later; the provider only fills in an empty name.
    """
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        raise AuthError("The sign-in provider did not return an email address.")
    name = (name or "").strip() or email.split("@", 1)[0]
    now = _now_iso()

    identity = db.fetchone(
        "SELECT * FROM user_identities WHERE provider = ? AND subject = ?",
        (provider, subject),
    )
    if identity:
        # This exact provider account has signed in before. Reuse its workspace
        # even if the address changed at the provider.
        user = db.fetchone("SELECT * FROM users WHERE id = ?", (identity["user_id"],))
        if user:
            effective_name = user.get("name") or name
            db.execute(
                "UPDATE users SET email = ?, name = ?, picture = ?, "
                "email_verified = 1, last_seen_at = ? WHERE id = ?",
                (email, effective_name, picture or "", now, user["id"]),
            )
            db.execute(
                "UPDATE user_identities SET email = ? WHERE provider = ? AND subject = ?",
                (email, provider, subject),
            )
            return db.fetchone("SELECT * FROM users WHERE id = ?", (user["id"],)) or user

    existing = db.fetchone(
        "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,)
    )
    if existing:
        # The same verified address already has a personal account. Link the new
        # provider to it instead of creating a second workspace.
        user_id = existing["id"]
        effective_name = existing.get("name") or name
        db.execute(
            "UPDATE users SET name = ?, picture = ?, email_verified = 1, "
            "last_seen_at = ? WHERE id = ?",
            (effective_name, picture or existing.get("picture") or "", now, user_id),
        )
    else:
        user_id = "usr_" + uuid.uuid4().hex[:12]
        db.execute(
            "INSERT INTO users "
            "(id, email, phone, name, picture, email_verified, phone_verified, "
            " created_at, last_seen_at) "
            "VALUES (?, ?, NULL, ?, ?, 1, 0, ?, ?)",
            (user_id, email, name, picture or "", now, now),
        )

    db.execute(
        "INSERT INTO user_identities (provider, subject, user_id, email, created_at) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(provider, subject) DO UPDATE SET "
        "user_id = excluded.user_id, email = excluded.email",
        (provider, subject, user_id, email, now),
    )
    return db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,)) or {
        "id": user_id,
        "email": email,
        "name": name,
        "picture": picture or "",
    }


def find_user_by_email(email: str) -> dict[str, Any] | None:
    normalized = (email or "").strip().lower()
    if not normalized:
        return None
    return db.fetchone(
        "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (normalized,)
    )


def register_email_user(email: str, name: str) -> dict[str, Any]:
    """Create an account only after the email code has been verified.

    The caller passes the destination from a consumed registration token, not a
    value typed into the browser, so this function cannot be used to claim an
    address that was never verified.
    """
    email = verification.normalize_email(email)
    name = verification.clean_name(name)
    existing = find_user_by_email(email)
    if existing:
        # A second tab may have finished the same registration. Keep the
        # original workspace and let the person back in.
        return existing

    user_id = "usr_" + uuid.uuid4().hex[:12]
    now = _now_iso()
    # email_verified is set here only because the caller consumed a token that
    # verify_code created after a matching code. The browser cannot set it.
    db.execute(
        "INSERT INTO users "
        "(id, email, phone, name, picture, email_verified, phone_verified, "
        " created_at, last_seen_at) "
        "VALUES (?, ?, NULL, ?, '', 1, 0, ?, ?)",
        (user_id, email, name, now, now),
    )
    db.execute(
        "INSERT INTO user_identities "
        "(provider, subject, user_id, email, created_at) "
        "VALUES ('email', ?, ?, ?, ?) "
        "ON CONFLICT(provider, subject) DO UPDATE SET "
        "user_id = excluded.user_id, email = excluded.email",
        (email, user_id, email, now),
    )
    created = db.fetchone("SELECT * FROM users WHERE id = ?", (user_id,))
    return created or {
        "id": user_id,
        "email": email,
        "phone": None,
        "name": name,
        "picture": "",
    }


def ensure_user_session(user_id: str, language: str | None = None) -> dict[str, Any]:
    """Return the user's app session, creating one if this is a new account.

    One account owns one transcript. Browser-supplied session ids are checked
    against this owner in ``app._session_id`` before they are accepted.
    """
    requested = language if language in {"en", "sw", "lg", "fr"} else None
    row = db.fetchone(
        "SELECT * FROM sessions WHERE user_id = ? ORDER BY last_seen_at DESC LIMIT 1",
        (user_id,),
    )
    if row:
        effective = requested or row.get("language") or "en"
        db.execute(
            "UPDATE sessions SET last_seen_at = ?, language = ? WHERE id = ?",
            (_now_iso(), effective, row["id"]),
        )
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "language": effective,
        }

    effective = requested or "en"
    new_id = "sess_" + uuid.uuid4().hex[:10]
    now = _now_iso()
    db.execute(
        "INSERT INTO sessions (id, user_id, created_at, last_seen_at, language) "
        "VALUES (?, ?, ?, ?, ?)",
        (new_id, user_id, now, now, effective),
    )
    # Real hosted accounts stay clean in production. A preview guest gets the
    # fictional demo workspace so the full consent walkthrough is testable
    # without signing up or paying for email delivery.
    if config.SEED_DEMO or is_guest_user(user_id):
        from . import seed

        seed.seed_for_session(new_id)
    consent.audit(new_id, "session.started")
    return {"id": new_id, "created_at": now, "language": effective}


def create_auth_session(user_id: str, user_agent: str = "") -> tuple[str, datetime]:
    token = secrets.token_urlsafe(48)
    now = _now()
    expires = now + timedelta(days=config.AUTH_SESSION_DAYS)
    db.execute(
        "INSERT INTO auth_sessions "
        "(token_hash, user_id, created_at, last_seen_at, expires_at, user_agent) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            _hash_token(token),
            user_id,
            now.isoformat(timespec="seconds"),
            now.isoformat(timespec="seconds"),
            expires.isoformat(timespec="seconds"),
            (user_agent or "")[:300],
        ),
    )
    return token, expires


def resolve_auth_session(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    token_hash = _hash_token(token)
    row = db.fetchone(
        "SELECT s.expires_at, u.* FROM auth_sessions s "
        "JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (token_hash,),
    )
    if not row:
        return None
    expires = _parse(row.get("expires_at"))
    if not expires or expires <= _now():
        db.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (token_hash,))
        return None
    db.execute(
        "UPDATE auth_sessions SET last_seen_at = ? WHERE token_hash = ?",
        (_now_iso(), token_hash),
    )
    if not (row.get("email_verified") or row.get("phone_verified")):
        # A row that was never verified must not release account data, even if
        # a cookie exists from an older build or a manual insert.
        return None
    return {
        "id": row["id"],
        "email": row["email"],
        "phone": row.get("phone") or "",
        "name": row.get("name") or "",
        "picture": row.get("picture") or "",
        "email_verified": bool(row.get("email_verified")),
        "phone_verified": bool(row.get("phone_verified")),
    }


def revoke_auth_session(token: str | None) -> None:
    if not token:
        return
    db.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_hash_token(token),))


def cleanup_auth_sessions() -> None:
    db.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (_now_iso(),))
    db.execute("DELETE FROM oauth_states WHERE expires_at <= ?", (_now_iso(),))


def create_oauth_state(redirect_uri: str) -> tuple[str, str]:
    cleanup_auth_sessions()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    now = _now()
    db.execute(
        "INSERT INTO oauth_states (state, verifier, redirect_uri, created_at, expires_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            state,
            verifier,
            redirect_uri,
            now.isoformat(timespec="seconds"),
            (now + timedelta(seconds=STATE_TTL_SECONDS)).isoformat(timespec="seconds"),
        ),
    )
    return state, verifier


def consume_oauth_state(state: str) -> dict[str, Any] | None:
    if not state:
        return None
    record = db.fetchone("SELECT * FROM oauth_states WHERE state = ?", (state,))
    if not record:
        return None
    db.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
    expires = _parse(record.get("expires_at"))
    if not expires or expires <= _now():
        return None
    return record


def google_authorize_url(state: str, verifier: str, redirect_uri: str) -> str:
    params = {
        "client_id": config.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": _pkce_challenge(verifier),
        "code_challenge_method": "S256",
        "access_type": "online",
        "include_granted_scopes": "true",
        "prompt": "select_account",
    }
    return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"


async def google_exchange(code: str, verifier: str, redirect_uri: str) -> dict[str, Any]:
    if not google_configured():
        raise AuthError("Google sign-in is not configured.")
    async with httpx.AsyncClient(timeout=20.0) as client:
        token_response = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": config.GOOGLE_CLIENT_ID,
                "client_secret": config.GOOGLE_CLIENT_SECRET,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": verifier,
            },
            headers={"Accept": "application/json"},
        )
        if token_response.status_code >= 400:
            raise AuthError("Google rejected the sign-in code.")
        token_payload = token_response.json()
        access_token = str(token_payload.get("access_token") or "")
        if not access_token:
            raise AuthError("Google did not return an access token.")

        profile_response = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if profile_response.status_code >= 400:
            raise AuthError("Google did not return a profile.")
        profile = profile_response.json()

    verified = profile.get("email_verified")
    if not (verified is True or str(verified).lower() == "true"):
        raise AuthError("Google has not verified this email address.")
    subject = str(profile.get("sub") or "")
    email = str(profile.get("email") or "")
    if not subject or not email:
        raise AuthError("Google did not return an account id and email.")
    return {
        "subject": subject,
        "email": email,
        "name": profile.get("name") or "",
        "picture": profile.get("picture") or "",
    }


def public_user(user: dict[str, Any] | None) -> dict[str, Any] | None:
    if not user:
        return None
    name = str(user.get("name") or "").strip()
    email = str(user.get("email") or "")
    guest = email.lower().endswith("@" + DEMO_GUEST_DOMAIN)
    return {
        "id": user.get("id"),
        "email": "" if guest else email,
        "phone": user.get("phone") or "",
        "name": name,
        "first_name": name.split()[0] if name else "",
        "picture": user.get("picture") or "",
        "guest": guest,
    }


def persona_for_user(user: dict[str, Any]) -> dict[str, Any]:
    name = str(user.get("name") or user.get("email") or "You").strip()
    short = name.split()[0] if name else "You"
    return {
        "name": name,
        "short_name": short,
        "role": "",
        "location": "",
    }


def set_auth_cookie(response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=config.AUTH_SESSION_DAYS * 24 * 60 * 60,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


def clear_auth_cookie(response) -> None:
    response.delete_cookie(
        COOKIE_NAME,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
