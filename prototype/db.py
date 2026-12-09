"""SQLite storage for the prototype.

One file holds the simulated device state, the consent ledger, the audit trail
and chat history. It is deliberately boring: every read and write is explicit,
so the consent gate can be tested without a framework in the way.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from . import config

_DB_PATH: Path = config.DB_PATH


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT,
    picture TEXT,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_identities (
    provider TEXT NOT NULL,
    subject TEXT NOT NULL,
    user_id TEXT NOT NULL,
    email TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (provider, subject),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    user_agent TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    verifier TEXT NOT NULL,
    redirect_uri TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    title TEXT
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    language TEXT,
    kind TEXT NOT NULL DEFAULT 'text',
    meta_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attachments (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    name TEXT NOT NULL,
    extension TEXT NOT NULL,
    mime TEXT,
    kind TEXT NOT NULL DEFAULT 'document',
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    chars INTEGER NOT NULL DEFAULT 0,
    text TEXT NOT NULL,
    truncated INTEGER NOT NULL DEFAULT 0,
    data_b64 TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ready',
    provider TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    analyzed_at TEXT,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS permission_requests (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    scopes_json TEXT NOT NULL,
    plan_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    decision TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS grants (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    mode TEXT NOT NULL,
    task_id TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT,
    consumed_at TEXT,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    event TEXT NOT NULL,
    scope TEXT,
    target TEXT,
    status TEXT NOT NULL DEFAULT 'ok',
    detail_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    text TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'user',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    name TEXT NOT NULL,
    phone TEXT,
    relationship TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS inbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    contact_id INTEGER,
    sender TEXT NOT NULL,
    phone TEXT,
    channel TEXT NOT NULL DEFAULT 'sms',
    body TEXT NOT NULL,
    received_at TEXT NOT NULL,
    unread INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    title TEXT NOT NULL,
    body TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alarms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    time TEXT NOT NULL,
    label TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    title TEXT NOT NULL,
    start_at TEXT NOT NULL,
    duration_min INTEGER NOT NULL DEFAULT 30,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    contact_id INTEGER,
    name TEXT NOT NULL,
    phone TEXT,
    started_at TEXT NOT NULL,
    duration_sec INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'completed'
);

CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    contact_id INTEGER,
    name TEXT NOT NULL,
    phone TEXT,
    channel TEXT NOT NULL DEFAULT 'sms',
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'sent',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS whatsapp_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    contact_id INTEGER,
    name TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS web_cache (
    query_key TEXT PRIMARY KEY,
    query TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Simulated-device tables. Each row belongs to one account session so two
# signed-in people can never see each other's inbox, notes or calls.
DEVICE_TABLES = (
    "contacts",
    "inbox",
    "notes",
    "alarms",
    "events",
    "calls",
    "outbox",
    "whatsapp_drafts",
)


def configure(path: str | Path | None = None) -> None:
    """Point the module at a database file (used by tests and the app factory)."""
    global _DB_PATH
    _DB_PATH = Path(path) if path else config.DB_PATH
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


@contextmanager
def cursor() -> Iterator[sqlite3.Cursor]:
    conn = connect()
    try:
        yield conn.cursor()
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init() -> None:
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(attachments)").fetchall()
        }
        if "data_b64" not in columns:
            # The live database may predate the image-attachment columns.
            conn.execute(
                "ALTER TABLE attachments ADD COLUMN data_b64 TEXT NOT NULL DEFAULT ''"
            )
        session_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(sessions)").fetchall()
        }
        if "user_id" not in session_columns:
            # Older databases were single-user; the column is added in place so
            # the first signed-in account can claim an existing transcript.
            conn.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT")
        for table in DEVICE_TABLES:
            columns = {
                row["name"]
                for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            if "session_id" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN session_id TEXT")
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{table}_session "
                f"ON {table}(session_id)"
            )
        oldest = conn.execute(
            "SELECT id FROM sessions ORDER BY created_at LIMIT 1"
        ).fetchone()
        if oldest:
            # Adopt pre-account demo rows into the oldest session instead of
            # showing them to every signed-in account.
            for table in DEVICE_TABLES:
                conn.execute(
                    f"UPDATE {table} SET session_id = ? WHERE session_id IS NULL",
                    (oldest["id"],),
                )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sessions_user "
            "ON sessions(user_id, last_seen_at)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_auth_sessions_user "
            "ON auth_sessions(user_id, expires_at)"
        )
        conn.commit()
    finally:
        conn.close()


def reset(session_id: str) -> None:
    """Wipe one account's chat and simulated-device data.

    Accounts, sign-in sessions and the shared public web cache are kept. New
    sessions reseed the demo only when demo mode is enabled.
    """
    scoped = (
        "chat_messages",
        "attachments",
        "permission_requests",
        "grants",
        "audit",
        "memories",
        *DEVICE_TABLES,
    )
    conn = connect()
    try:
        for table in scoped:
            conn.execute(f"DELETE FROM {table} WHERE session_id = ?", (session_id,))
        conn.execute(
            "DELETE FROM meta WHERE key = ?", (f"seed_session:{session_id}",)
        )
        conn.commit()
    finally:
        conn.close()
    if config.SEED_DEMO:
        from . import seed

        seed.seed_for_session(session_id)


def fetchall(sql: str, params: tuple[Any, ...] = ()) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def fetchone(sql: str, params: tuple[Any, ...] = ()) -> dict | None:
    conn = connect()
    try:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def execute(sql: str, params: tuple[Any, ...] = ()) -> int:
    conn = connect()
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


def execute_many(sql: str, rows: list[tuple[Any, ...]]) -> None:
    conn = connect()
    try:
        conn.executemany(sql, rows)
        conn.commit()
    finally:
        conn.close()


def jdump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def jload(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default
