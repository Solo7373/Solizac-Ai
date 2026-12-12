"""Account data export and deletion.

Privacy promises are only real if a person can take their data out and have it
erased. Export is built from the same SQLite rows the app already uses; nothing
is sent to a model. Deletion runs in one transaction so a failure cannot leave a
half-erased account behind.

Security material (session-token hashes, one-time code hashes and OAuth state)
is deliberately excluded from the export and is deleted with the account.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from . import db

# Every table whose ownership boundary is ``sessions.id``. Keeping this list in
# one place means a newly added workspace table cannot be forgotten by deletion.
SESSION_TABLES: tuple[str, ...] = (
    "chat_messages",
    "attachments",
    "permission_requests",
    "grants",
    "audit",
    "memories",
    *db.DEVICE_TABLES,
)

# JSON-encoded columns are decoded so the exported file is readable rather than
# full of escaped strings. The suffix is dropped in the exported field name.
JSON_COLUMNS: dict[str, tuple[str, ...]] = {
    "chat_messages": ("meta_json",),
    "permission_requests": ("scopes_json", "plan_json"),
    "audit": ("detail_json",),
}


class AccountNotFound(LookupError):
    """Raised when an export or deletion targets an unknown account."""


def _exported_row(table: str, row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    for column in JSON_COLUMNS.get(table, ()):
        field = column[: -len("_json")]
        data[field] = db.jload(data.pop(column, None), None)
    return data


def export_account(user_id: str) -> dict[str, Any]:
    """Return one account's data as a JSON-safe dictionary.

    The read transaction gives the export a consistent snapshot. Token hashes,
    one-time codes and OAuth state are security material, not personal content,
    so they are excluded from the file.
    """
    conn = db.connect()
    try:
        conn.execute("BEGIN")
        user_row = conn.execute(
            "SELECT id, email, phone, name, picture, email_verified, "
            "phone_verified, created_at, last_seen_at "
            "FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not user_row:
            raise AccountNotFound(user_id)

        identity_rows = conn.execute(
            "SELECT provider, subject, email, created_at "
            "FROM user_identities WHERE user_id = ? ORDER BY created_at",
            (user_id,),
        ).fetchall()
        auth_rows = conn.execute(
            "SELECT created_at, last_seen_at, expires_at, user_agent "
            "FROM auth_sessions WHERE user_id = ? ORDER BY created_at",
            (user_id,),
        ).fetchall()
        session_rows = conn.execute(
            "SELECT id, created_at, last_seen_at, language, title "
            "FROM sessions WHERE user_id = ? ORDER BY created_at",
            (user_id,),
        ).fetchall()

        workspaces: list[dict[str, Any]] = []
        for session in session_rows:
            session_id = session["id"]
            workspace: dict[str, Any] = {"session": dict(session)}
            for table in SESSION_TABLES:
                rows = conn.execute(
                    f"SELECT * FROM {table} WHERE session_id = ? ORDER BY rowid",
                    (session_id,),
                ).fetchall()
                workspace[table] = [_exported_row(table, row) for row in rows]
            workspaces.append(workspace)

        conn.commit()
        return {
            "format": "solizac-account-export",
            "version": 1,
            "exported_at": db.now_iso(),
            "account": dict(user_row),
            "sign_in_methods": [dict(row) for row in identity_rows],
            "sign_ins": [dict(row) for row in auth_rows],
            "workspaces": workspaces,
            "excluded": (
                "Session-token hashes, one-time verification codes and OAuth "
                "state are security material and are not included."
            ),
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_account(user_id: str) -> dict[str, Any]:
    """Erase one account and everything owned through its workspaces.

    The shared public web cache is not personal data and is kept. Sign-in
    material for the account's email addresses or phone number is removed so a
    deleted destination cannot leave a pending code behind.
    """
    conn = db.connect()
    try:
        # Take the write lock up front so a concurrent request cannot create a
        # new workspace between counting and deleting.
        conn.execute("BEGIN IMMEDIATE")
        user = conn.execute(
            "SELECT id, email, phone FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if not user:
            raise AccountNotFound(user_id)

        # Any address or number that can receive a sign-in code must lose it.
        destinations = {
            str(row["email"]).strip().lower()
            for row in [user]
            + conn.execute(
                "SELECT email FROM user_identities WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            if row["email"]
        }
        phone = str(user["phone"] or "").strip()
        if phone:
            destinations.add(phone)
        session_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM sessions WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
        )

        records = 0
        for table in SESSION_TABLES:
            cur = conn.execute(
                f"DELETE FROM {table} WHERE session_id IN "
                "(SELECT id FROM sessions WHERE user_id = ?)",
                (user_id,),
            )
            records += max(0, int(cur.rowcount or 0))
        conn.execute(
            "DELETE FROM meta WHERE key IN "
            "(SELECT 'seed_session:' || id FROM sessions WHERE user_id = ?)",
            (user_id,),
        )
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        for destination in destinations:
            conn.execute(
                "DELETE FROM verification_codes WHERE destination = ? COLLATE NOCASE",
                (destination,),
            )
            conn.execute(
                "DELETE FROM pending_registrations WHERE destination = ? COLLATE NOCASE",
                (destination,),
            )
        conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM user_identities WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        return {
            "deleted": True,
            "workspaces": session_count,
            "records": records,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
