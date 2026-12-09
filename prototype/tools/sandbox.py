"""The simulated phone actions.

These functions write only to the prototype's SQLite database. They never touch
the real device, a real inbox, a real contact list or WhatsApp. The tool layer
is intentionally thin so a future Android bridge can implement the same
interface behind the same consent checks.
"""
from __future__ import annotations

import ast
import re
from datetime import datetime
from typing import Any

from .. import db
from . import web
from .base import ToolResult


def _resolve_contact(session_id: str, name: str | None) -> dict | None:
    if not name:
        return None
    cleaned = name.strip().strip(".,!?")
    row = db.fetchone(
        "SELECT * FROM contacts WHERE session_id = ? AND LOWER(name) = LOWER(?) LIMIT 1",
        (session_id, cleaned),
    )
    if row:
        return row
    rows = db.fetchall(
        "SELECT * FROM contacts WHERE session_id = ? ORDER BY name", (session_id,)
    )
    lowered = cleaned.lower()
    for candidate in rows:
        if lowered in candidate["name"].lower() or candidate["name"].lower() in lowered:
            return candidate
    return None


def _contact_payload(row: dict | None) -> dict | None:
    if not row:
        return None
    return {
        "id": row["id"],
        "name": row["name"],
        "phone": row.get("phone"),
        "relationship": row.get("relationship"),
    }


def messages_list(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    unread_only = bool(args.get("unread_only", True))
    contact = (args.get("contact") or "").strip()
    limit = max(1, min(int(args.get("limit", 10)), 25))

    clauses = ["session_id = ?"]
    params: list[Any] = [session_id]
    if unread_only:
        clauses.append("unread = 1")
    if contact:
        clauses.append("LOWER(sender) LIKE ?")
        params.append(f"%{contact.lower()}%")
    where = f"WHERE {' AND '.join(clauses)}"
    params.append(limit)
    rows = db.fetchall(
        f"SELECT * FROM inbox {where} ORDER BY received_at DESC LIMIT ?", tuple(params)
    )
    unread_total = db.fetchone(
        "SELECT COUNT(*) AS n FROM inbox WHERE session_id = ? AND unread = 1",
        (session_id,),
    )
    data = {
        "messages": [
            {
                "id": row["id"],
                "sender": row["sender"],
                "phone": row.get("phone"),
                "channel": row["channel"],
                "body": row["body"],
                "received_at": row["received_at"],
                "unread": bool(row["unread"]),
            }
            for row in rows
        ],
        "unread_count": int(unread_total["n"]) if unread_total else 0,
    }
    count = len(rows)
    summary = f"Read {count} message{'s' if count != 1 else ''}."
    return ToolResult("messages.list", True, summary, data=data)


def messages_send(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    name = (args.get("name") or "").strip()
    body = (args.get("body") or "").strip()
    channel = (args.get("channel") or "sms").strip().lower()
    if not body:
        return ToolResult("messages.send", False, "No message text was provided.", error="empty_body")
    contact = _resolve_contact(session_id, name)
    db.execute(
        "INSERT INTO outbox "
        "(session_id, contact_id, name, phone, channel, body, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'sent', ?)",
        (
            session_id,
            contact["id"] if contact else None,
            contact["name"] if contact else (name or "Unknown"),
            contact.get("phone") if contact else None,
            channel,
            body,
            db.now_iso(),
        ),
    )
    target = contact["name"] if contact else (name or "the recipient")
    return ToolResult(
        "messages.send",
        True,
        f"Message sent to {target}.",
        data={"name": target, "body": body, "channel": channel},
        ui={"type": "device_refresh", "tab": "sent"},
    )


def contacts_search(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    query = (args.get("query") or "").strip().lower()
    rows = db.fetchall(
        "SELECT * FROM contacts WHERE session_id = ? ORDER BY name", (session_id,)
    )
    matches = [
        row
        for row in rows
        if query in row["name"].lower()
        or query in (row.get("relationship") or "").lower()
        or query in (row.get("notes") or "").lower()
    ]
    data = {"contacts": [_contact_payload(row) for row in matches]}
    if not matches:
        return ToolResult(
            "contacts.search",
            False,
            f"No contact matched “{query}”.",
            data=data,
            error="not_found",
        )
    if len(matches) == 1:
        summary = f"Found {matches[0]['name']}."
    else:
        summary = f"Found {len(matches)} matching contacts."
    return ToolResult("contacts.search", True, summary, data=data)


def phone_call(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    name = (args.get("name") or "").strip()
    contact = _resolve_contact(session_id, name)
    if not contact:
        return ToolResult(
            "phone.call",
            False,
            f"I couldn't find “{name}” in your contacts.",
            error="contact_not_found",
        )
    db.execute(
        "INSERT INTO calls "
        "(session_id, contact_id, name, phone, started_at, duration_sec, status) "
        "VALUES (?, ?, ?, ?, ?, 0, 'completed')",
        (
            session_id,
            contact["id"],
            contact["name"],
            contact.get("phone"),
            db.now_iso(),
        ),
    )
    return ToolResult(
        "phone.call",
        True,
        f"Calling {contact['name']}.",
        data=_contact_payload(contact),
        ui={"type": "call", "name": contact["name"], "phone": contact.get("phone")},
    )


def notes_create(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    body = (args.get("body") or "").strip()
    if not body:
        return ToolResult("notes.create", False, "The note was empty.", error="empty_note")
    title = (args.get("title") or "").strip() or " ".join(body.split()[:6])
    db.execute(
        "INSERT INTO notes (session_id, title, body, created_at) VALUES (?, ?, ?, ?)",
        (session_id, title, body, db.now_iso()),
    )
    return ToolResult(
        "notes.create",
        True,
        f"Added the note “{title}”.",
        data={"title": title, "body": body},
        ui={"type": "device_refresh", "tab": "notes"},
    )


def notes_list(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    rows = db.fetchall(
        "SELECT * FROM notes WHERE session_id = ? ORDER BY id DESC LIMIT 20",
        (session_id,),
    )
    return ToolResult(
        "notes.list",
        True,
        f"Read {len(rows)} note{'s' if len(rows) != 1 else ''}.",
        data={"notes": rows},
    )


def alarms_create(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    time_value = (args.get("time") or "").strip()
    label = (args.get("label") or "Alarm").strip() or "Alarm"
    try:
        parsed = datetime.strptime(time_value, "%H:%M")
    except ValueError:
        return ToolResult(
            "alarms.create",
            False,
            f"“{time_value}” is not a valid alarm time.",
            error="invalid_time",
        )
    db.execute(
        "INSERT INTO alarms (session_id, time, label, enabled, created_at) "
        "VALUES (?, ?, ?, 1, ?)",
        (session_id, parsed.strftime("%H:%M"), label, db.now_iso()),
    )
    return ToolResult(
        "alarms.create",
        True,
        f"Alarm set for {parsed.strftime('%H:%M')} — {label}.",
        data={"time": parsed.strftime("%H:%M"), "label": label},
        ui={"type": "device_refresh", "tab": "alarms"},
    )


def calendar_create(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    title = (args.get("title") or "").strip()
    start_at = (args.get("start_at") or "").strip()
    duration = int(args.get("duration_min", 30))
    if not title:
        return ToolResult("calendar.create", False, "The reminder had no title.", error="empty_title")
    try:
        parsed = datetime.fromisoformat(start_at)
    except ValueError:
        return ToolResult(
            "calendar.create",
            False,
            "I couldn't understand that reminder time.",
            error="invalid_time",
        )
    db.execute(
        "INSERT INTO events (session_id, title, start_at, duration_min, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (session_id, title, parsed.isoformat(timespec="seconds"), duration, db.now_iso()),
    )
    return ToolResult(
        "calendar.create",
        True,
        f"Reminder set: {title}.",
        data={
            "title": title,
            "start_at": parsed.isoformat(timespec="seconds"),
            "duration_min": duration,
        },
        ui={"type": "device_refresh", "tab": "calendar"},
    )


def calendar_list(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    rows = db.fetchall(
        "SELECT * FROM events WHERE session_id = ? AND start_at >= ? "
        "ORDER BY start_at LIMIT 20",
        (session_id, now),
    )
    return ToolResult(
        "calendar.list",
        True,
        f"Read {len(rows)} upcoming event{'s' if len(rows) != 1 else ''}.",
        data={"events": rows},
    )


def whatsapp_open(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    name = (args.get("name") or "").strip()
    body = (args.get("body") or "").strip()
    contact = _resolve_contact(session_id, name) if name else None
    if name and not contact:
        return ToolResult(
            "apps.open",
            False,
            f"I couldn't find “{name}” in your contacts.",
            error="contact_not_found",
        )
    if body and contact:
        db.execute(
            "INSERT INTO whatsapp_drafts "
            "(session_id, contact_id, name, body, status, created_at) "
            "VALUES (?, ?, ?, ?, 'draft', ?)",
            (session_id, contact["id"], contact["name"], body, db.now_iso()),
        )
    target = contact["name"] if contact else "WhatsApp"
    return ToolResult(
        "apps.open",
        True,
        f"Opened WhatsApp{' for ' + target if contact else ''}.",
        data={"name": target, "phone": contact.get("phone") if contact else None, "body": body},
        ui={
            "type": "whatsapp",
            "name": contact["name"] if contact else None,
            "phone": contact.get("phone") if contact else None,
            "body": body,
        },
    )


def web_lookup(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    """Run a public-facts lookup behind the consent-aware tool layer.

    The query is public-only (validated in the web module). Simple public facts
    are automatic and audited; if a web lookup is ever part of a device task it
    still requires the scoped `web.read` grant. Failures come back as ToolResult
    failures so the reply is honest instead of invented.
    """
    query = (args.get("query") or "").strip()
    kind = (args.get("kind") or "general").strip().lower() or "general"
    try:
        data = web.lookup(query, kind)
    except web.WebLookupError as exc:
        return ToolResult(
            "web.lookup",
            False,
            f"I couldn't complete that public-fact lookup ({exc.code}).",
            error=exc.code,
            data=None,
        )
    except Exception:
        return ToolResult(
            "web.lookup",
            False,
            "The public-fact lookup didn't complete.",
            error="web_unavailable",
        )

    if not data.get("ok"):
        return ToolResult(
            "web.lookup",
            False,
            str(data.get("summary") or "The public-fact lookup didn't finish."),
            error="lookup_failed",
            data=data,
        )

    answer = str(data.get("answer") or "").strip()
    summary = f"Fact from Wikipedia: {data.get('query')}."
    return ToolResult(
        "web.lookup",
        True,
        summary,
        data=data,
    )


def _calc_value(node: Any) -> float:
    """Evaluate a small, safe arithmetic expression (AST whitelist)."""
    if isinstance(node, ast.Expression):
        return _calc_value(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp):
        left = _calc_value(node.left)
        right = _calc_value(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise ValueError("division by zero")
            return left / right
        if isinstance(node.op, ast.Pow):
            return left**right
        if isinstance(node.op, ast.Mod):
            if right == 0:
                raise ValueError("division by zero")
            return left % right
        raise ValueError("unsupported operator")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _calc_value(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    raise ValueError("unsupported expression")


def _format_number(value: float) -> float:
    if float(value).is_integer():
        return int(value)
    return round(float(value), 10)


def calc_calculate(session_id: str, task_id: str, args: dict[str, Any]) -> ToolResult:
    """Deterministic arithmetic. No network, no personal data, no guesses."""
    expression = (args.get("expression") or "").strip()
    percent = re.match(r"^(.+?)\s*%\s*of\s+(.+?)$", expression, re.I)
    if percent:
        try:
            percent_value = float(re.sub(r"[^\d.].*$", "", percent.group(1).strip()) or 0)
            base = float(re.sub(r"[^\d.].*$", "", percent.group(2).strip()) or 0)
            result = percent_value / 100 * base
        except Exception:
            return ToolResult("calc.calculate", False, "I couldn't read that calculation.", error="bad_math")
        value = _format_number(result)
        return ToolResult(
            "calc.calculate",
            True,
            f"{percent.group(1).strip()}% of {percent.group(2).strip()} = {value}",
            data={"expression": expression, "result": value},
        )
    try:
        tree = ast.parse(expression, mode="eval")
        value = _format_number(_calc_value(tree.body))
    except Exception:
        return ToolResult("calc.calculate", False, "I couldn't work that out.", error="bad_math")
    return ToolResult(
        "calc.calculate",
        True,
        f"{expression} = {value}",
        data={"expression": expression, "result": value},
    )
