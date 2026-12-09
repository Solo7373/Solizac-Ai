"""Tool registry and the server-side consent check.

The model never sees a tool it can call directly. The orchestrator builds a
plan, this registry checks the grant for every call, and only then does the
sandbox handler run.
"""
from __future__ import annotations

from typing import Any

from .. import consent
from . import sandbox
from .base import ToolResult, ToolSpec

SPECS: dict[str, ToolSpec] = {
    "messages.list": ToolSpec("messages.list", "messages.read", "Read messages", sandbox.messages_list),
    "messages.send": ToolSpec("messages.send", "messages.send", "Send a message", sandbox.messages_send),
    "contacts.search": ToolSpec("contacts.search", "contacts.read", "Look up contacts", sandbox.contacts_search),
    "phone.call": ToolSpec("phone.call", "phone.call", "Make a call", sandbox.phone_call),
    "notes.create": ToolSpec("notes.create", "notes.write", "Add a note", sandbox.notes_create),
    "notes.list": ToolSpec("notes.list", "notes.read", "Read notes", sandbox.notes_list),
    "alarms.create": ToolSpec("alarms.create", "alarms.write", "Set an alarm", sandbox.alarms_create),
    "calendar.create": ToolSpec("calendar.create", "calendar.write", "Add a reminder", sandbox.calendar_create),
    "calendar.list": ToolSpec("calendar.list", "calendar.read", "Read calendar", sandbox.calendar_list),
    "apps.open": ToolSpec(
        "apps.open", "apps.open", "Prepare a message draft", sandbox.whatsapp_open
    ),
    "web.lookup": ToolSpec("web.lookup", "web.read", "Look up a public fact", sandbox.web_lookup),
    "calc.calculate": ToolSpec("calc.calculate", "math.calculate", "Calculate", sandbox.calc_calculate),
}


def scopes_for(calls: list[Any]) -> list[str]:
    scopes: list[str] = []
    for call in calls:
        spec = SPECS.get(call.tool)
        if spec and spec.scope not in scopes:
            scopes.append(spec.scope)
    return scopes


def describe_calls(calls: list[Any]) -> list[dict[str, Any]]:
    out = []
    for call in calls:
        spec = SPECS.get(call.tool)
        out.append(
            {
                "tool": call.tool,
                "label": spec.label if spec else call.tool,
                "scope": spec.scope if spec else None,
            }
        )
    return out


def execute(
    call: Any,
    session_id: str,
    task_id: str,
    automatic: bool = False,
) -> ToolResult:
    spec = SPECS.get(call.tool)
    if not spec:
        return ToolResult(call.tool, False, f"Unknown tool: {call.tool}", error="unknown_tool")

    if not automatic and not consent.has_scope(session_id, spec.scope, task_id):
        consent.audit(
            session_id,
            "tool.denied",
            scope=spec.scope,
            target=call.tool,
            status="denied",
        )
        raise consent.PermissionDenied(
            f"Missing consent for {spec.scope} ({call.tool})."
        )

    try:
        result = spec.handler(session_id, task_id, call.args or {})
    except consent.PermissionDenied:
        raise
    except Exception as exc:  # keep the demo alive, but record the failure
        consent.audit(
            session_id,
            "tool.failed",
            scope=spec.scope,
            target=call.tool,
            status="error",
            detail={"error": type(exc).__name__},
        )
        return ToolResult(
            call.tool,
            False,
            "That action didn't finish.",
            error=type(exc).__name__,
        )

    consent.audit(
        session_id,
        "tool.completed" if result.ok else "tool.failed",
        scope=spec.scope,
        target=call.tool,
        status="ok" if result.ok else "error",
        detail={
            "ok": result.ok,
            "error": result.error,
            **({"automatic": True} if automatic else {}),
        },
    )
    return result
