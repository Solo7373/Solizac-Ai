"""FastAPI application for the Solizac prototype.

Accounts are enforced here, not in the language model. Every personal route
resolves the signed-in user from an HTTP-only cookie and uses that account's
own session; a session id supplied by the browser can never reach another
account's data.
"""
from __future__ import annotations

import asyncio
import hmac
import html
import urllib.parse
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import (
    account,
    attachments,
    auth,
    backup,
    config,
    consent,
    db,
    orchestrator,
    verification,
)
from .llm import get_backend, public_describe

STATIC_DIR = Path(__file__).resolve().parent / "static"


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str
    language: str = "en"
    attachment_id: str | None = None
    cloud_consent: bool = False


class DecisionRequest(BaseModel):
    session_id: str | None = None
    decision: str


class ActionRequest(BaseModel):
    session_id: str | None = None
    action: str
    args: dict = {}
    language: str = "en"


class RevokeRequest(BaseModel):
    session_id: str | None = None


class AccountDeleteRequest(BaseModel):
    confirm: str = ""


class EmailStartRequest(BaseModel):
    email: str


class EmailVerifyRequest(BaseModel):
    email: str
    code: str


class RegisterRequest(BaseModel):
    registration_token: str
    name: str = ""


def _client_key(request: Request) -> str:
    # Render appends the connected client to X-Forwarded-For. Use the last
    # entry so a client-supplied prefix cannot rotate the rate-limit bucket.
    forwarded = request.headers.get("x-forwarded-for") or ""
    if forwarded:
        return forwarded.split(",")[-1].strip() or "unknown"
    return request.client.host if request.client else "unknown"


def _require_user(request: Request) -> dict[str, Any]:
    user = auth.resolve_auth_session(request.cookies.get(auth.COOKIE_NAME))
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return user


async def _read_limited_body(request: Request, limit: int) -> bytes:
    """Read an upload incrementally and reject before buffering too much.

    ``await request.body()`` buffers whatever the client sends, so a forged
    Content-Length or a chunked upload could exhaust memory before the
    attachment validator ever sees the bytes. The declared length is checked
    first as a fast path; the streamed byte count is authoritative.
    """
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > limit:
                raise HTTPException(
                    status_code=413,
                    detail=f"That file is too large. The limit is {limit // (1024 * 1024)} MB.",
                )
        except ValueError:
            # A malformed header is not trusted; the stream count still guards
            # the process from unbounded buffering.
            pass

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=413,
                detail=f"That file is too large. The limit is {limit // (1024 * 1024)} MB.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _health_payload(backend: Any) -> dict[str, Any]:
    """Build the public health view without exposing vendor or key details."""
    active = public_describe(backend)
    # A demo/Ollama workspace is healthy by design. A hosted teacher is
    # degraded when configuration silently falls back to demo or every key
    # is cooling down after rate-limit/auth failures.
    requested = getattr(backend, "requested", config.PROVIDER)
    hosted = requested in {"gemini", "solizac"} or active["cloud"]
    fallback = bool(getattr(backend, "fallback", False))
    healthy = (not hosted) or (not fallback and active["online"])
    teacher_status = (
        "degraded"
        if not healthy
        else ("demo" if active["kind"] == "demo" else active["kind"])
    )
    return {
        "status": "ok" if healthy else "degraded",
        "ready": healthy,
        "app": config.APP_NAME,
        "version": config.VERSION,
        "teacher": {
            "label": active["label"],
            "status": teacher_status,
            "online": active["online"],
            "cloud": active["cloud"],
            "fallback": fallback,
            "multi_model": active["multi_model"],
        },
        "auth": {
            "google": auth.google_configured(),
            "email_code": verification.available(),
            "dev_login": auth.dev_login_enabled(),
            "demo_access": auth.demo_access_enabled(),
        },
        "privacy": "local data; hosted Solizac services only when selected",
    }


def _session_id(
    user: dict[str, Any],
    session_id: str | None = None,
    language: str | None = None,
) -> str:
    """Return an owned session id, never another account's session."""
    if session_id:
        row = db.fetchone(
            "SELECT id FROM sessions WHERE id = ? AND user_id = ?",
            (session_id, user["id"]),
        )
        if row:
            return row["id"]
    return auth.ensure_user_session(user["id"], language)["id"]


def create_app(db_path: str | Path | None = None) -> FastAPI:
    if db_path:
        db.configure(db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.init()
        auth.cleanup_auth_sessions()
        verification.cleanup_expired()
        attachments.cleanup_expired()
        # One verified snapshot at startup, then daily. Disabled locally by
        # default so tests do not write backup files next to their temp DBs.
        backup_task: asyncio.Task[None] | None = None
        if config.BACKUP_ENABLED:
            backup_task = asyncio.create_task(
                backup.backup_loop(
                    db.path(),
                    config.BACKUP_DIR or (db.path().parent / "backups"),
                    config.BACKUP_KEEP,
                    config.BACKUP_INTERVAL_HOURS,
                )
            )
        try:
            yield
        finally:
            if backup_task is not None:
                backup_task.cancel()
                with suppress(asyncio.CancelledError):
                    await backup_task

    app = FastAPI(
        title=config.APP_NAME,
        version=config.VERSION,
        description="Local, permissioned personal assistant.",
        lifespan=lifespan,
        docs_url=None if config.IS_PRODUCTION else "/docs",
        redoc_url=None,
        openapi_url=None if config.IS_PRODUCTION else "/openapi.json",
    )
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        # CSRF defence for cookie-authenticated writes. SameSite=Lax already
        # blocks cross-site POSTs; this rejects a mismatched Origin as well.
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin:
                expected = request.headers.get("host", "")
                if urllib.parse.urlsplit(origin).netloc != expected:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Cross-origin request blocked."},
                    )
        response = await call_next(request)
        path = request.url.path
        if path == "/" or path.startswith("/static") or path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = (
            "microphone=(self), camera=(), geolocation=()"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "media-src 'self' blob: data:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if config.COOKIE_SECURE:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
        return response

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    def _legal_page(filename: str) -> HTMLResponse:
        """Serve the public legal page with a real, configured contact.

        The pages ship with placeholders so no invented support address is
        published. If email delivery is configured, the verified sender mailbox
        is the default contact; operators can set SOLIZAC_CONTACT_EMAIL
        explicitly.
        """
        body = (STATIC_DIR / filename).read_text(encoding="utf-8")
        email = config.CONTACT_EMAIL
        if email:
            safe_email = html.escape(email)
            href = html.escape(email, quote=True)
            contact_en = (
                f'<a href="mailto:{href}">{safe_email}</a>'
            )
            contact_fr = contact_en
        else:
            contact_en = "the support contact shown in your Solizac workspace"
            contact_fr = "le contact d'assistance indiqué dans votre espace Solizac"
        body = body.replace("{{CONTACT_EN}}", contact_en)
        body = body.replace("{{CONTACT_FR}}", contact_fr)
        return HTMLResponse(
            body,
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/privacy")
    async def privacy():
        return _legal_page("privacy.html")

    @app.get("/terms")
    async def terms():
        return _legal_page("terms.html")

    @app.get("/favicon.ico")
    async def favicon():
        return Response(status_code=204)

    @app.get("/api/operator/teacher")
    async def operator_teacher(request: Request):
        """Operator-only vendor/model diagnostics.

        Public clients can see whether the teacher is degraded, but not which
        upstream vendor or model is serving. This route is invisible (404)
        unless SOLIZAC_OPERATOR_TOKEN is configured and the caller presents it.
        """
        supplied = request.headers.get("x-solizac-operator", "")
        if not config.OPERATOR_TOKEN or not hmac.compare_digest(
            supplied, config.OPERATOR_TOKEN
        ):
            raise HTTPException(status_code=404)
        backend = await get_backend()
        return JSONResponse(
            content={
                "requested": getattr(backend, "requested", config.PROVIDER),
                "fallback": bool(getattr(backend, "fallback", False)),
                "teacher": backend.describe(),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/health")
    async def health():
        # Liveness: HTTP 200 means the process is serving. The body carries the
        # truthful ``status``/``ready`` values. Do not turn this into a 503 for
        # a teacher outage: Render would restart a healthy process in a loop
        # while the upstream provider is rate-limited or misconfigured.
        backend = await get_backend()
        return _health_payload(backend)

    @app.get("/api/ready")
    async def ready():
        # Readiness for status-only monitors. Unlike liveness, this returns
        # HTTP 503 when a configured hosted teacher has fallen back to the demo
        # engine, so a plain 200-vs-non-200 check can catch degradation.
        backend = await get_backend()
        payload = _health_payload(backend)
        return JSONResponse(
            content={
                "ready": payload["ready"],
                "status": payload["status"],
                "teacher": payload["teacher"],
            },
            status_code=200 if payload["ready"] else 503,
            headers={"Cache-Control": "no-store"},
        )

    # ---------------------------------------------------------------- auth
    #
    # Sign-in is a server-side handshake, never a model decision:
    #   start  -> store a hashed code and send it
    #   verify -> compare the code, then either open an existing account or
    #             issue a short-lived token for the name step
    #   register -> consume that token and create the personal workspace
    # The browser never receives another account's identity or a way to set
    # email_verified itself.

    @app.get("/api/auth/status")
    async def auth_status(request: Request):
        # Safe to call while signed out. It exposes only which sign-in methods
        # are configured, never whether a particular email has an account.
        user = auth.resolve_auth_session(request.cookies.get(auth.COOKIE_NAME))
        return {
            "authenticated": bool(user),
            "user": auth.public_user(user),
            "google": auth.google_configured(),
            "email_code": verification.available(),
            "dev_login": auth.dev_login_enabled(),
            "demo_access": auth.demo_access_enabled(),
            "demo_mode": config.DEMO_MODE,
        }

    def _verification_error(exc: verification.VerificationError) -> HTTPException:
        # Preserve the member-facing wording and Retry-After so the sign-in card
        # can tell someone exactly how long to wait.
        headers = {}
        if exc.retry_after:
            headers["Retry-After"] = str(exc.retry_after)
        return HTTPException(
            status_code=exc.status, detail=str(exc), headers=headers or None
        )

    @app.post("/auth/email/start")
    async def email_start(payload: EmailStartRequest, request: Request):
        # Fail closed before touching email if no delivery transport is
        # configured. This is what prevents a production deploy from silently
        # falling back to dev-style access.
        if not verification.available():
            raise HTTPException(
                status_code=503,
                detail="Email verification is not configured on this server yet.",
            )
        # Per-client limiter sits in front of the per-address cooldown inside
        # verification.issue_code.
        if auth.rate_limited(
            f"email-start:{_client_key(request)}", limit=15, window=600
        ):
            raise HTTPException(
                status_code=429, detail="Too many attempts. Wait a minute, then try again."
            )
        try:
            return await verification.issue_code(payload.email)
        except verification.VerificationError as exc:
            raise _verification_error(exc) from exc

    @app.post("/auth/email/verify")
    async def email_verify(payload: EmailVerifyRequest, request: Request):
        if auth.rate_limited(
            f"email-verify:{_client_key(request)}", limit=40, window=600
        ):
            raise HTTPException(
                status_code=429, detail="Too many attempts. Wait a minute, then try again."
            )
        try:
            verified = verification.verify_code(payload.email, payload.code)
        except verification.VerificationError as exc:
            raise _verification_error(exc) from exc

        # From here on the address is proven. Existing accounts sign in without
        # another prompt; new addresses get a name step and a one-use token.
        email = str(verified["destination"])
        user = auth.find_user_by_email(email)
        if user:
            token, _expires = auth.create_auth_session(
                user["id"], request.headers.get("user-agent") or ""
            )
            response = JSONResponse(
                {
                    "ok": True,
                    "authenticated": True,
                    "user": auth.public_user(user),
                }
            )
            auth.set_auth_cookie(response, token)
            return response

        return {
            "ok": True,
            "authenticated": False,
            "needs_name": True,
            "email": email,
            "suggested_name": verification.suggest_name(email),
            "registration_token": verification.create_registration_token(email),
        }

    @app.post("/auth/register")
    async def register_email_account(payload: RegisterRequest, request: Request):
        if auth.rate_limited(
            f"email-register:{_client_key(request)}", limit=15, window=600
        ):
            raise HTTPException(
                status_code=429, detail="Too many attempts. Wait a minute, then try again."
            )
        try:
            # The email comes from the consumed token, not from the request body,
            # so a caller cannot register an address it did not verify.
            email = verification.consume_registration_token(
                payload.registration_token
            )
            user = auth.register_email_user(email, payload.name)
        except verification.VerificationError as exc:
            raise _verification_error(exc) from exc

        token, _expires = auth.create_auth_session(
            user["id"], request.headers.get("user-agent") or ""
        )
        response = JSONResponse(
            {"ok": True, "authenticated": True, "user": auth.public_user(user)}
        )
        auth.set_auth_cookie(response, token)
        return response

    @app.get("/auth/google/start")
    async def google_start(request: Request):
        if not auth.google_configured():
            return RedirectResponse("/?auth_error=google_not_configured", status_code=303)
        if auth.rate_limited(f"google-start:{_client_key(request)}", limit=10):
            return RedirectResponse("/?auth_error=rate_limited", status_code=303)
        redirect_uri = f"{config.PUBLIC_URL}/auth/google/callback"
        state, verifier = auth.create_oauth_state(redirect_uri)
        return RedirectResponse(
            auth.google_authorize_url(state, verifier, redirect_uri), status_code=303
        )

    @app.get("/auth/google/callback")
    async def google_callback(
        request: Request,
        code: str | None = Query(default=None),
        state: str | None = Query(default=None),
        error: str | None = Query(default=None),
    ):
        if error:
            return RedirectResponse("/?auth_error=google_cancelled", status_code=303)
        record = auth.consume_oauth_state(state or "")
        if not record or not code:
            return RedirectResponse("/?auth_error=google_state", status_code=303)
        if auth.rate_limited(f"google-callback:{_client_key(request)}", limit=20):
            return RedirectResponse("/?auth_error=rate_limited", status_code=303)
        try:
            profile = await auth.google_exchange(
                code, record["verifier"], record["redirect_uri"]
            )
            user = auth.upsert_user(
                "google",
                profile["subject"],
                profile["email"],
                profile.get("name"),
                profile.get("picture"),
            )
        except auth.AuthError:
            return RedirectResponse("/?auth_error=google_failed", status_code=303)
        except Exception:
            return RedirectResponse("/?auth_error=google_unavailable", status_code=303)

        token, _expires = auth.create_auth_session(
            user["id"], request.headers.get("user-agent") or ""
        )
        response = RedirectResponse("/", status_code=303)
        auth.set_auth_cookie(response, token)
        return response

    @app.post("/auth/dev")
    async def dev_login(request: Request):
        if not auth.dev_login_enabled():
            raise HTTPException(status_code=404, detail="Not available.")
        if auth.rate_limited(f"dev-login:{_client_key(request)}", limit=20):
            raise HTTPException(status_code=429, detail="Too many attempts. Try again shortly.")
        user = auth.upsert_user(
            "dev", "dev-user", "dev@solizac.local", "Dev User", ""
        )
        token, _expires = auth.create_auth_session(
            user["id"], request.headers.get("user-agent") or ""
        )
        response = JSONResponse({"ok": True, "user": auth.public_user(user)})
        auth.set_auth_cookie(response, token)
        return response

    @app.post("/auth/demo")
    async def demo_login(request: Request):
        if not auth.demo_access_enabled():
            raise HTTPException(status_code=404, detail="Not available.")
        if auth.rate_limited(
            f"demo-login:{_client_key(request)}", limit=20, window=3600
        ):
            raise HTTPException(
                status_code=429,
                detail="Too many demo sessions from this connection. Try again later.",
            )
        user = auth.create_demo_guest()
        token, _expires = auth.create_auth_session(
            user["id"], request.headers.get("user-agent") or ""
        )
        response = JSONResponse({"ok": True, "user": auth.public_user(user)})
        auth.set_auth_cookie(response, token)
        return response

    @app.post("/auth/logout")
    async def logout(request: Request):
        auth.revoke_auth_session(request.cookies.get(auth.COOKIE_NAME))
        response = JSONResponse({"ok": True})
        auth.clear_auth_cookie(response)
        return response

    # ------------------------------------------------------------- account
    #
    # Export and deletion resolve the account from the signed-in cookie, never
    # from a browser-supplied id. Deletion is one transaction and clears the
    # cookie only after the database commit succeeds.

    @app.get("/api/account/export")
    async def account_export(user: dict[str, Any] = Depends(_require_user)):
        try:
            payload = account.export_account(user["id"])
        except account.AccountNotFound as exc:
            raise HTTPException(
                status_code=401, detail="Sign in to continue."
            ) from exc
        stamp = db.now_iso()[:10].replace("-", "")
        response = JSONResponse(payload)
        response.headers["Content-Disposition"] = (
            f'attachment; filename="solizac-account-{stamp}.json"'
        )
        return response

    @app.delete("/api/account")
    async def account_delete(
        payload: AccountDeleteRequest,
        user: dict[str, Any] = Depends(_require_user),
    ):
        # A typed confirmation makes an accidental click or a replayed request
        # harmless. French callers can use either word.
        if payload.confirm.strip().upper() not in {"DELETE", "SUPPRIMER"}:
            raise HTTPException(
                status_code=400,
                detail="Type DELETE or SUPPRIMER to confirm account deletion.",
            )
        try:
            result = account.delete_account(user["id"])
        except account.AccountNotFound as exc:
            raise HTTPException(
                status_code=401, detail="Sign in to continue."
            ) from exc
        response = JSONResponse(result)
        auth.clear_auth_cookie(response)
        return response

    # --------------------------------------------------------------- chat

    @app.get("/api/bootstrap")
    async def bootstrap(
        request: Request,
        session_id: str | None = Query(default=None),
        language: str | None = Query(default=None),
        user: dict[str, Any] = Depends(_require_user),
    ):
        owned = _session_id(user, session_id, language)
        guest = auth.is_guest_user(user["id"])
        demo_mode = config.DEMO_MODE or guest
        data = await orchestrator.bootstrap(
            owned,
            language,
            auth.persona_for_user(user),
            demo_mode=demo_mode,
        )
        data["user"] = auth.public_user(user)
        data["auth"] = {
            "google": auth.google_configured(),
            "email_code": verification.available(),
            "dev_login": auth.dev_login_enabled(),
            "demo_access": auth.demo_access_enabled(),
            "demo_mode": demo_mode,
            "guest": guest,
        }
        return data

    @app.post("/api/chat")
    async def chat(
        payload: ChatRequest,
        user: dict[str, Any] = Depends(_require_user),
    ):
        owned = _session_id(user, payload.session_id, payload.language)
        try:
            return await orchestrator.handle_chat(
                owned,
                payload.message,
                payload.language,
                attachment_id=payload.attachment_id,
                cloud_consent=payload.cloud_consent,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/attachments")
    async def upload_attachment(
        request: Request,
        session_id: str | None = Query(default=None),
        filename: str = Query(..., max_length=160),
        language: str = Query(default="en"),
        user: dict[str, Any] = Depends(_require_user),
    ):
        data = await _read_limited_body(request, config.ATTACHMENT_MAX_BYTES)
        owned = _session_id(user, session_id, language)
        try:
            return await orchestrator.save_attachment(
                owned,
                filename,
                data,
                request.headers.get("content-type") or "application/octet-stream",
                language,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/attachments/{attachment_id}")
    async def delete_attachment_route(
        attachment_id: str,
        session_id: str | None = Query(default=None),
        language: str = Query(default="en"),
        user: dict[str, Any] = Depends(_require_user),
    ):
        owned = _session_id(user, session_id, language)
        try:
            return await orchestrator.delete_attachment(owned, attachment_id, language)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/permissions/{request_id}/decision")
    async def decide(
        request_id: str,
        payload: DecisionRequest,
        user: dict[str, Any] = Depends(_require_user),
    ):
        owned = _session_id(user, payload.session_id)
        try:
            return await orchestrator.decide_permission(
                owned, request_id, payload.decision
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/permissions/{request_id}")
    async def permission(
        request_id: str,
        session_id: str | None = Query(default=None),
        user: dict[str, Any] = Depends(_require_user),
    ):
        owned = _session_id(user, session_id)
        try:
            return orchestrator.permission_status(owned, request_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/actions")
    async def action(
        payload: ActionRequest,
        user: dict[str, Any] = Depends(_require_user),
    ):
        owned = _session_id(user, payload.session_id, payload.language)
        try:
            return await orchestrator.handle_action(
                owned, payload.action, payload.args, payload.language
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/audit")
    async def audit(
        session_id: str | None = Query(default=None),
        limit: int = Query(default=80, ge=1, le=500),
        user: dict[str, Any] = Depends(_require_user),
    ):
        return {"events": orchestrator.audit_list(_session_id(user, session_id), limit)}

    @app.get("/api/audit/export")
    async def audit_export(
        session_id: str | None = Query(default=None),
        user: dict[str, Any] = Depends(_require_user),
    ):
        events = orchestrator.audit_list(_session_id(user, session_id), 500)
        payload = {
            "app": config.APP_NAME,
            "version": config.VERSION,
            "exported_at": db.now_iso(),
            "note": "Metadata only. Message bodies and contact details are not logged.",
            "events": events,
        }
        return JSONResponse(
            content=payload,
            headers={
                "Content-Disposition": 'attachment; filename="solizac-audit.json"'
            },
        )

    @app.get("/api/memories")
    async def memories(
        session_id: str | None = Query(default=None),
        user: dict[str, Any] = Depends(_require_user),
    ):
        return {"memories": orchestrator.list_memories(_session_id(user, session_id))}

    @app.delete("/api/memories/{memory_id}")
    async def delete_memory(
        memory_id: int,
        session_id: str | None = Query(default=None),
        user: dict[str, Any] = Depends(_require_user),
    ):
        ok = orchestrator.delete_memory(memory_id, _session_id(user, session_id))
        if not ok:
            raise HTTPException(status_code=404, detail="Memory not found.")
        return {"ok": True}

    @app.get("/api/grants")
    async def grants(
        session_id: str | None = Query(default=None),
        user: dict[str, Any] = Depends(_require_user),
    ):
        return {"grants": orchestrator.grants_list(_session_id(user, session_id))}

    @app.post("/api/grants/{grant_id}/revoke")
    async def revoke(
        grant_id: str,
        payload: RevokeRequest,
        user: dict[str, Any] = Depends(_require_user),
    ):
        owned = _session_id(user, payload.session_id)
        ok = orchestrator.revoke_grant(owned, grant_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Grant not found.")
        return {"ok": True}

    @app.get("/api/device")
    async def device(
        session_id: str | None = Query(default=None),
        user: dict[str, Any] = Depends(_require_user),
    ):
        owned = _session_id(user, session_id)
        return orchestrator.device_state(owned, auth.persona_for_user(user))

    @app.post("/api/demo/reset")
    async def reset(
        session_id: str | None = Query(default=None),
        user: dict[str, Any] = Depends(_require_user),
    ):
        guest = auth.is_guest_user(user["id"])
        if not (config.DEMO_MODE or guest):
            raise HTTPException(status_code=404, detail="Not available.")
        orchestrator.reset_demo(
            _session_id(user, session_id),
            seed_demo=config.SEED_DEMO or guest,
        )
        return {"ok": True}

    @app.exception_handler(consent.PermissionDenied)
    async def permission_denied(_request, exc):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    return app


app = create_app()


def main() -> None:
    import uvicorn

    uvicorn.run(
        "prototype.app:app",
        host=config.HOST,
        port=config.PORT,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
