"""Consent ledger: scoped grants, pending requests and the audit trail.

Rules enforced here, not in the UI:

* A tool call needs a matching unexpired grant for its scope.
* "Once" grants are bound to one task id and consumed after that task.
* "Session" grants expire after a short window and can be revoked immediately.
* Denials are recorded and never turned into grants implicitly.
* Audit rows contain metadata only, never message bodies or contact details.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from . import config, db, scopes


class PermissionDenied(RuntimeError):
    """Raised when a tool is invoked without a valid grant."""


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return parsed


def _active_grants(session_id: str) -> list[dict]:
    now = datetime.now().astimezone()
    rows = db.fetchall(
        "SELECT * FROM grants WHERE session_id = ? AND revoked_at IS NULL "
        "AND consumed_at IS NULL ORDER BY created_at DESC",
        (session_id,),
    )
    active = []
    for row in rows:
        if row["mode"] == "session":
            expires = _parse(row.get("expires_at"))
            if expires and expires > now:
                active.append(row)
        elif row["mode"] == "once":
            active.append(row)
    return active


def missing_scopes(session_id: str, scope_ids: list[str], task_id: str) -> list[str]:
    granted: set[str] = set()
    for row in _active_grants(session_id):
        if row["mode"] == "session":
            granted.add(row["scope"])
        elif row["mode"] == "once" and row.get("task_id") == task_id:
            granted.add(row["scope"])
    wanted = list(dict.fromkeys(scope_ids))
    return [scope for scope in wanted if scope not in granted]


def has_scope(session_id: str, scope: str, task_id: str) -> bool:
    return not missing_scopes(session_id, [scope], task_id)


def public_request(request: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip internal planning data before sending a request to the browser."""
    if not request:
        return None
    return {
        key: value
        for key, value in request.items()
        if key not in {"plan", "task_id", "scope_ids"}
    }


def create_request(
    session_id: str,
    task_id: str,
    scope_ids: list[str],
    plan: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    request_id = "perm_" + uuid.uuid4().hex[:12]
    created_at = db.now_iso()
    db.execute(
        "INSERT INTO permission_requests "
        "(id, session_id, task_id, reason, scopes_json, plan_json, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)",
        (
            request_id,
            session_id,
            task_id,
            reason,
            db.jdump(scope_ids),
            db.jdump(plan),
            created_at,
        ),
    )
    audit(
        session_id,
        "permission.requested",
        target=request_id,
        detail={"scopes": scope_ids},
    )
    return get_request(request_id) or {}


def _session_language(session_id: str) -> str:
    """Resolve the language for server-provided UI copy (consent cards, grants)."""
    row = db.fetchone("SELECT language FROM sessions WHERE id = ?", (session_id,))
    language = (row or {}).get("language") or "en"
    return language if language in {"en", "sw", "lg", "fr"} else "en"


def get_request(request_id: str) -> dict[str, Any] | None:
    row = db.fetchone("SELECT * FROM permission_requests WHERE id = ?", (request_id,))
    if not row:
        return None
    plan = db.jload(row["plan_json"], {})
    return {
        "id": row["id"],
        "session_id": row["session_id"],
        "task_id": row["task_id"],
        "reason": row["reason"],
        "scopes": scopes.describe(
            db.jload(row["scopes_json"], []), _session_language(row["session_id"])
        ),
        "scope_ids": db.jload(row["scopes_json"], []),
        "plan": plan,
        "preview": (plan.get("meta") or {}).get("preview"),
        "status": row["status"],
        "decision": row["decision"],
        "created_at": row["created_at"],
        "decided_at": row["decided_at"],
    }


def decide_request(request_id: str, decision: str) -> dict[str, Any]:
    request = get_request(request_id)
    if not request:
        raise ValueError("Permission request not found.")
    if request["status"] != "pending":
        raise ValueError("This permission request has already been decided.")

    decision = (decision or "").strip().lower()
    if decision in {"deny", "denied", "no"}:
        decided_at = db.now_iso()
        db.execute(
            "UPDATE permission_requests SET status = 'denied', decision = 'deny', "
            "decided_at = ? WHERE id = ?",
            (decided_at, request_id),
        )
        audit(
            request["session_id"],
            "permission.denied",
            target=request_id,
            status="denied",
            detail={"scopes": request["scope_ids"]},
        )
        return {"request": get_request(request_id), "grants": []}

    if decision in {"once", "allow_once", "just_once"}:
        mode = "once"
    elif decision in {"session", "allow_session", "15m", "session_15"}:
        mode = "session"
    else:
        raise ValueError("Unknown decision. Use once, session or deny.")

    now = datetime.now().astimezone()
    expires_at = (
        (now + timedelta(minutes=config.SESSION_GRANT_MINUTES)).isoformat(
            timespec="seconds"
        )
        if mode == "session"
        else None
    )
    created: list[dict[str, Any]] = []
    for scope_id in request["scope_ids"]:
        grant_id = "grant_" + uuid.uuid4().hex[:12]
        db.execute(
            "INSERT INTO grants "
            "(id, session_id, scope, mode, task_id, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                grant_id,
                request["session_id"],
                scope_id,
                mode,
                request["task_id"] if mode == "once" else None,
                now.isoformat(timespec="seconds"),
                expires_at,
            ),
        )
        created.append(
            {
                "id": grant_id,
                "scope": scope_id,
                "mode": mode,
                "expires_at": expires_at,
            }
        )

    db.execute(
        "UPDATE permission_requests SET status = 'approved', decision = ?, "
        "decided_at = ? WHERE id = ?",
        (mode, now.isoformat(timespec="seconds"), request_id),
    )
    audit(
        request["session_id"],
        "permission.approved",
        target=request_id,
        detail={"scopes": request["scope_ids"], "mode": mode},
    )
    return {"request": get_request(request_id), "grants": created}


def consume_task_grants(session_id: str, task_id: str) -> None:
    db.execute(
        "UPDATE grants SET consumed_at = ? WHERE session_id = ? AND task_id = ? "
        "AND mode = 'once' AND consumed_at IS NULL",
        (db.now_iso(), session_id, task_id),
    )


def list_grants(session_id: str) -> list[dict[str, Any]]:
    rows = _active_grants(session_id)
    language = _session_language(session_id)
    out = []
    for row in rows:
        out.append(
            {
                "id": row["id"],
                "scope": row["scope"],
                "label": scopes.label_for(row["scope"], language),
                "mode": row["mode"],
                "expires_at": row.get("expires_at"),
                "task_id": row.get("task_id"),
            }
        )
    return out


def revoke_grant(grant_id: str, session_id: str | None = None) -> bool:
    row = db.fetchone("SELECT * FROM grants WHERE id = ?", (grant_id,))
    if not row:
        return False
    if session_id and row["session_id"] != session_id:
        return False
    db.execute(
        "UPDATE grants SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
        (db.now_iso(), grant_id),
    )
    audit(
        row["session_id"],
        "permission.revoked",
        scope=row["scope"],
        target=grant_id,
        detail={"scope": row["scope"], "mode": row["mode"]},
    )
    return True


def revoke_all(session_id: str) -> int:
    grants = _active_grants(session_id)
    for grant in grants:
        revoke_grant(grant["id"], session_id)
    return len(grants)


def audit(
    session_id: str | None,
    event: str,
    scope: str | None = None,
    target: str | None = None,
    status: str = "ok",
    detail: dict[str, Any] | None = None,
) -> None:
    db.execute(
        "INSERT INTO audit (session_id, event, scope, target, status, detail_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            session_id,
            event,
            scope,
            target,
            status,
            db.jdump(detail or {}),
            db.now_iso(),
        ),
    )


def recent_audit(session_id: str | None = None, limit: int = 80) -> list[dict[str, Any]]:
    if session_id:
        rows = db.fetchall(
            "SELECT * FROM audit WHERE session_id = ? ORDER BY id DESC LIMIT ?",
            (session_id, limit),
        )
    else:
        rows = db.fetchall("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
    out = []
    for row in rows:
        out.append(
            {
                "id": row["id"],
                "event": row["event"],
                "scope": row["scope"],
                "target": row["target"],
                "status": row["status"],
                "detail": db.jload(row["detail_json"], {}),
                "created_at": row["created_at"],
            }
        )
    return out
