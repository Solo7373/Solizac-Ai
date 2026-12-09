"""Human-readable metadata for every permission scope.

The UI renders these descriptions verbatim on the consent card. Keep them
short, concrete and free of jargon: the user must be able to tell exactly what
will be read or changed before approving.
"""
from __future__ import annotations

SCOPES: dict[str, dict] = {
    "messages.read": {
        "label": "Read messages",
        "description": "Read your workspace inbox: sender, time and text. Read-only.",
        "icon": "mail",
        "risk": "medium",
    },
    "messages.send": {
        "label": "Send a message",
        "description": "Send one message on your behalf. You will see the exact text first.",
        "icon": "send",
        "risk": "high",
    },
    "contacts.read": {
        "label": "Look up contacts",
        "description": "Search your contacts by name to find a phone number.",
        "icon": "contacts",
        "risk": "medium",
    },
    "phone.call": {
        "label": "Start a voice call",
        "description": "Look up a contact and start a voice call in this browser.",
        "icon": "phone",
        "risk": "high",
    },
    "notes.write": {
        "label": "Add a note",
        "description": "Create a note in your workspace.",
        "icon": "note",
        "risk": "low",
    },
    "notes.read": {
        "label": "Read notes",
        "description": "Read the notes saved in your workspace.",
        "icon": "note",
        "risk": "medium",
    },
    "alarms.write": {
        "label": "Set a reminder",
        "description": "Create a reminder in your workspace.",
        "icon": "alarm",
        "risk": "low",
    },
    "calendar.write": {
        "label": "Add a calendar event",
        "description": "Create a calendar event with a title and time.",
        "icon": "calendar",
        "risk": "low",
    },
    "calendar.read": {
        "label": "Read calendar",
        "description": "Read your upcoming calendar events.",
        "icon": "calendar",
        "risk": "medium",
    },
    "apps.open": {
        "label": "Prepare a message draft",
        "description": "Open a draft message to a contact. Nothing is sent.",
        "icon": "chat",
        "risk": "low",
    },
    "web.read": {
        "label": "Look up a public fact",
        "description": (
            "Ask a public question on Wikipedia and read the answer. Only that "
            "question is sent; your messages, contacts or personal data are not."
        ),
        "icon": "globe",
        "risk": "low",
    },
    "math.calculate": {
        "label": "Calculate",
        "description": "Run a simple arithmetic calculation from the numbers you type.",
        "icon": "spark",
        "risk": "low",
    },
}


def describe(scope_ids: list[str]) -> list[dict]:
    """Return scope metadata in a stable, UI-friendly shape."""
    out = []
    for scope_id in scope_ids:
        meta = SCOPES.get(scope_id)
        if not meta:
            continue
        out.append({"id": scope_id, **meta})
    return out
