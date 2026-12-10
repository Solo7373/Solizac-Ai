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

# French copy for the consent card. Scope ids stay stable because grants,
# audit rows and tool checks are stored against them; only the human-readable
# label and description change with the session language.
_SCOPE_FR: dict[str, dict[str, str]] = {
    "messages.read": {
        "label": "Lire les messages",
        "description": (
            "Lire votre boîte de réception : expéditeur, heure et texte. "
            "Lecture seule."
        ),
    },
    "messages.send": {
        "label": "Envoyer un message",
        "description": (
            "Envoyer un message en votre nom. Vous verrez le texte exact avant "
            "l'envoi."
        ),
    },
    "contacts.read": {
        "label": "Chercher un contact",
        "description": "Rechercher un contact par nom pour trouver un numéro de téléphone.",
    },
    "phone.call": {
        "label": "Passer un appel vocal",
        "description": "Trouver un contact et lancer un appel vocal dans ce navigateur.",
    },
    "notes.write": {
        "label": "Ajouter une note",
        "description": "Créer une note dans votre espace de travail.",
    },
    "notes.read": {
        "label": "Lire les notes",
        "description": "Lire les notes enregistrées dans votre espace de travail.",
    },
    "alarms.write": {
        "label": "Créer un rappel",
        "description": "Créer un rappel dans votre espace de travail.",
    },
    "calendar.write": {
        "label": "Ajouter un événement",
        "description": "Créer un événement avec un titre et une heure.",
    },
    "calendar.read": {
        "label": "Lire le calendrier",
        "description": "Lire vos prochains événements.",
    },
    "apps.open": {
        "label": "Préparer un brouillon",
        "description": "Ouvrir un brouillon de message vers un contact. Rien n'est envoyé.",
    },
    "web.read": {
        "label": "Chercher un fait public",
        "description": (
            "Poser une question publique sur Wikipédia et lire la réponse. Seule "
            "cette question est envoyée ; vos messages, contacts et données "
            "personnelles ne le sont pas."
        ),
    },
    "math.calculate": {
        "label": "Calculer",
        "description": "Effectuer un calcul arithmétique simple avec les nombres saisis.",
    },
}


def label_for(scope_id: str, language: str = "en") -> str:
    """Return the display label for one scope in the requested language."""
    meta = SCOPES.get(scope_id, {})
    if language == "fr":
        return _SCOPE_FR.get(scope_id, {}).get("label") or meta.get("label", scope_id)
    return meta.get("label", scope_id)


def describe(scope_ids: list[str], language: str = "en") -> list[dict]:
    """Return scope metadata in a stable, UI-friendly shape.

    The copy follows the session language so the consent card never mixes a
    French reason with English scope labels.
    """
    out = []
    for scope_id in scope_ids:
        meta = SCOPES.get(scope_id)
        if not meta:
            continue
        item = {"id": scope_id, **meta}
        if language == "fr":
            item.update(_SCOPE_FR.get(scope_id, {}))
        out.append(item)
    return out
