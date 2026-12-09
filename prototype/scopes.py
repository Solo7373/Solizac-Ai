"""Human-readable metadata for every permission scope.

The UI renders these descriptions verbatim on the consent card. Keep them
short, concrete and free of jargon: the user must be able to tell exactly what
will be read or changed before approving.
"""
from __future__ import annotations

SCOPES: dict[str, dict] = {
    "messages.read": {
        "label": "Read messages",
        "description": "Read your inbox messages: sender, time and text. Read-only.",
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
        "label": "Make a call",
        "description": "Look up the contact and place a call from this device.",
        "icon": "phone",
        "risk": "high",
    },
    "notes.write": {
        "label": "Add a note",
        "description": "Create a note in your notes app.",
        "icon": "note",
        "risk": "low",
    },
    "notes.read": {
        "label": "Read notes",
        "description": "Read the notes saved in your notes app.",
        "icon": "note",
        "risk": "medium",
    },
    "alarms.write": {
        "label": "Set an alarm",
        "description": "Create an alarm in your clock app.",
        "icon": "alarm",
        "risk": "low",
    },
    "calendar.write": {
        "label": "Add a reminder",
        "description": "Create a calendar event or reminder with a title and time.",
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
        "label": "Open WhatsApp",
        "description": "Open WhatsApp to a specific chat. Opening does not send anything.",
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
