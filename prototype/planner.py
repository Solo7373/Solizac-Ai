"""Deterministic intent planning for the prototype.

A small local model is good at language, not at reliably choosing device
actions. For a live demo, a rule-based planner is the safer choice: it produces
an explicit list of tool calls, and every call still passes through the consent
layer. The interface is deliberately shaped like a model planner so it can be
replaced later without touching the UI or the tools.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any


@dataclass
class ToolCall:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"tool": self.tool, "args": self.args}


@dataclass
class PlanPart:
    kind: str
    meta: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    call_start: int = 0
    call_count: int = 0
    clarification: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "meta": self.meta,
            "reason": self.reason,
            "call_start": self.call_start,
            "call_count": self.call_count,
            "clarification": self.clarification,
        }


@dataclass
class Plan:
    kind: str
    text: str
    language: str = "en"
    calls: list[ToolCall] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    parts: list[PlanPart] = field(default_factory=list)
    task_id: str = field(default_factory=lambda: "task_" + uuid.uuid4().hex[:10])
    clarification: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "text": self.text,
            "language": self.language,
            "calls": [call.to_dict() for call in self.calls],
            "meta": self.meta,
            "reason": self.reason,
            "parts": [part.to_dict() for part in self.parts],
            "task_id": self.task_id,
            "clarification": self.clarification,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Plan":
        return cls(
            kind=data.get("kind", "chat"),
            text=data.get("text", ""),
            language=data.get("language", "en"),
            calls=[ToolCall(**call) for call in data.get("calls", [])],
            meta=data.get("meta", {}),
            reason=data.get("reason", ""),
            parts=[PlanPart(**part) for part in data.get("parts", [])],
            task_id=data.get("task_id") or ("task_" + uuid.uuid4().hex[:10]),
            clarification=data.get("clarification"),
        )


KIND_PHRASES = {
    "messages_summary": "check your messages",
    "draft_replies": "draft a reply",
    "send_message": "send a message",
    "call": "make a call",
    "whatsapp": "open WhatsApp",
    "note": "add a note",
    "alarm": "set an alarm",
    "reminder": "set a reminder",
    "contacts": "look up a contact",
    "study": "explain something",
    "web_lookup": "look up a public fact",
    "translate": "translate something",
    "memory_write": "remember something",
    "memory_forget": "forget something",
    "lesson_write": "learn a rule",
}

# French equivalents of the short action phrases. They are used to build the
# permission reason for a multi-action request, so the card reads naturally
# instead of showing English fragments inside a French sentence.
KIND_PHRASES_FR = {
    "messages_summary": "consulter vos messages",
    "draft_replies": "rédiger une réponse",
    "send_message": "envoyer un message",
    "call": "passer un appel",
    "whatsapp": "préparer un brouillon",
    "note": "ajouter une note",
    "alarm": "régler une alarme",
    "reminder": "créer un rappel",
    "contacts": "chercher un contact",
    "study": "expliquer quelque chose",
    "web_lookup": "chercher un fait public",
    "translate": "traduire quelque chose",
    "memory_write": "retenir quelque chose",
    "memory_forget": "oublier quelque chose",
    "lesson_write": "apprendre une règle",
}

_READ_PATTERNS = [
    r"\b(?:check|read|show|open|summari[sz]e|scan|explain)\s+(?:my\s+|the\s+)?(?:unread\s+)?(?:messages|inbox|sms|texts)\b",
    r"\bany\s+(?:new\s+|unread\s+)?(?:messages|texts|sms)\b",
    r"\bwhat(?:'s|\s+is)\s+(?:new|unread)\s+(?:in|with|on)\s+(?:my\s+|the\s+)?(?:messages|inbox|sms|texts)\b",
    r"\bwhatsapp\s+messages\b",
    r"\bdo i have\s+(?:any\s+)?(?:new\s+|unread\s+)?messages\b",
]

_DRAFT_RE = re.compile(r"\b(reply|respond|draft|answer|write back|what should i (?:say|reply|tell))\b", re.I)
_DRAFT_TARGET_RE = re.compile(
    r"\b(message|text|him|her|them|customer|landlord|landlady|boss|mama|mum|mom)\b", re.I
)

# "Teach me: when a customer asks for a discount, say no discounts."
# The rule is stored as a normal memory row with source="lesson" and a
# "[Rule]" prefix, so it is visible in Trust Center and easy to delete.
_TEACH_RE = re.compile(
    r"^(?:(?:please\s+)?(?:teach\s+(?:me|solizac|the\s+assistant)\s*(?:that|this)?|"
    r"learn\s+(?:this\s+)?rule|remember\s+(?:this\s+)?rule)|"
    r"(?:apprends[- ]moi|retenez?\s+(?:cette\s+)?regle|retiens\s+(?:cette\s+)?regle))"
    r"\s*[:\-]?\s*(.+)$",
    re.I | re.S,
)
_RULE_CLAUSE_RE = re.compile(
    r"^(?:when|if|quand|si)\s+(.+?)(?:,\s*|:\s*|\s+then\s+|\s+alors\s+|\s+)"
    r"(?:then\s+|alors\s+)?(?:say|reply|respond|tell(?:\s+(?:them|him|her|the\s+customer))?|"
    r"dis|reponds|réponds|répond|\bdis\b)\b"
    r"\s*[:\-]?\s*(.+)$",
    re.I | re.S,
)
_RULE_COLON_RE = re.compile(r"^(?:when|if|quand|si)\s+(.+?)\s*:\s*(.+)$", re.I | re.S)

_TIME_CLEANERS = [
    r"\s+\b(?:at|by)\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?\b",
    r"\s+\bin\s+\d+\s+(?:minutes?|mins?|hours?|hrs?)\b",
    r"\s+\b(?:tomorrow|today|tonight)\b",
    r"\s+\b(?:noon|midnight)\b",
    r"\s+\b(?:in\s+the\s+)?(?:morning|afternoon|evening)\b",
    # French time expressions are stripped from reminder titles the same way.
    r"\s+\b(?:a|à|pour|vers)\s+\d{1,2}(?:\s*h\s*\d{0,2}|:\d{2})?\b",
    r"\s+\bdans\s+\d+\s+(?:minutes?|mins?|heures?|h)\b",
    r"\s+\b(?:demain|aujourd'hui|ce soir|cet apres-midi|cet après-midi)\b",
    r"\s+\b(?:midi|minuit)\b",
    r"\s+\b(?:le\s+)?(?:matin|apres-midi|après-midi|soir)\b",
]

# French input is matched accent-insensitively: "réponds" and "reponds" both
# work, and a phone keyboard without accents is never a dead end.
_ACCENTS = str.maketrans(
    "àâäáãåçéèêëíìîïñóòôöõúùûüýÿœæ",
    "aaaaaaceeeeiiiinooooouuuuyyoa",
)


def _fold(text: str) -> str:
    return (text or "").lower().translate(_ACCENTS)


def _raw_fragment(original: str, folded: str | None) -> str:
    """Map a match found on the accent-folded copy back to the original text.

    Folding maps one character to one character, so offsets stay aligned. The
    first occurrence is always the right one here because these regexes are
    anchored or match the leading command phrase.
    """
    if not folded:
        return ""
    start = _fold(original).find(folded)
    if start < 0:
        return folded
    return original[start : start + len(folded)]


def _strip_time(text: str) -> str:
    cleaned = text
    for _ in range(3):
        before = cleaned
        for pattern in _TIME_CLEANERS:
            cleaned = re.sub(pattern, "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,.;:-")
        if cleaned == before:
            break
    return cleaned


def _title_from(text: str, fallback: str = "Reminder") -> str:
    cleaned = _strip_time(text).strip(" .,:;-")
    cleaned = re.sub(r"^(?:to|about|that)\s+", "", cleaned, flags=re.I)
    # French reminders naturally start with "de/d'" after "rappelle-moi".
    cleaned = re.sub(r"^(?:de\s+|d['’])", "", cleaned, flags=re.I)
    if not cleaned:
        return fallback
    if len(cleaned) <= 42:
        title = cleaned
    else:
        title = " ".join(cleaned.split()[:6])
    return title[:1].upper() + title[1:]


def parse_when(
    expr: str, now: datetime | None = None, default_am: bool = False
) -> datetime | None:
    """Parse a small, demo-safe set of time expressions."""
    now = now or datetime.now().astimezone()
    text = _fold(expr).strip()

    relative = re.search(r"\bin\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)\b", text) or re.search(
        r"\bdans\s+(\d+)\s*(minutes?|mins?|heures?|h)\b", text
    )
    if relative:
        amount = int(relative.group(1))
        unit = relative.group(2)
        delta = timedelta(hours=amount) if unit.startswith(("h", "heure")) else timedelta(minutes=amount)
        return (now + delta).replace(second=0, microsecond=0)

    day_offset = 0
    if "tomorrow" in text or "demain" in text:
        day_offset = 1
    elif "today" in text or "tonight" in text or "aujourd'hui" in text or "ce soir" in text:
        day_offset = 0

    hour: int | None = None
    minute = 0
    explicit_meridiem = False

    meridiem = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text)
    if meridiem:
        hour = int(meridiem.group(1))
        minute = int(meridiem.group(2) or 0)
        explicit_meridiem = True
        if meridiem.group(3) == "pm" and hour != 12:
            hour += 12
        if meridiem.group(3) == "am" and hour == 12:
            hour = 0
    else:
        # French clock forms: "15h", "15h30", "à 9 h".
        french_clock = re.search(r"\b(\d{1,2})\s*h\s*(\d{2})?\b", text)
        clock = re.search(r"\b(\d{1,2}):(\d{2})\b", text)
        if french_clock:
            hour = int(french_clock.group(1))
            minute = int(french_clock.group(2) or 0)
        elif clock:
            hour = int(clock.group(1))
            minute = int(clock.group(2))
        else:
            bare = re.search(r"\b(?:at|à|a|pour|vers)\s+(\d{1,2})\b", text)
            if bare:
                hour = int(bare.group(1))

    if hour is None:
        if "noon" in text or "midi" in text:
            hour = 12
        elif "midnight" in text or "minuit" in text:
            hour = 0
        elif "morning" in text or "matin" in text:
            hour = 8
        elif "afternoon" in text or "apres-midi" in text:
            hour = 14
        elif "evening" in text or "soir" in text:
            hour = 18
        elif day_offset == 1:
            hour = 9
        else:
            return None

    if not explicit_meridiem and not default_am and hour <= 7 and hour != 0:
        hour += 12  # "at 5" in this context almost always means 5pm
    if hour > 23 or minute > 59:
        return None

    target = (now + timedelta(days=day_offset)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    if day_offset == 0 and target <= now:
        target += timedelta(days=1)
    return target


def _clean_target(target: str) -> str:
    cleaned = target.strip(" .,!?:;")
    cleaned = re.sub(r"\s+(?:on|via)\s+whatsapp\b", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+(?:now|please|for me)\b", "", cleaned, flags=re.I)
    cleaned = re.sub(
        r"\s+(?:at|by)\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?$", "", cleaned, flags=re.I
    )
    return cleaned.strip(" .,!?:;")


def sentence_name(name: str | None) -> str:
    """Drop the trailing dot in names like 'Amina K.' before a sentence period."""
    clean = (name or "").strip()
    if clean.endswith(".") and clean[:-1].lower() not in {"mr", "mrs", "ms", "dr"}:
        clean = clean[:-1]
    return clean


def _find_contact(text: str, contacts: list[dict]) -> dict | None:
    low = text.lower()
    for contact in contacts:
        name = contact.get("name", "")
        if not name:
            continue
        if name.lower() in low:
            return contact
        parts = [p for p in re.split(r"\s+", name) if len(p) > 2 and p not in {"Mr.", "Mrs.", "Ms.", "Dr."}]
        if any(part.lower() in low for part in parts):
            return contact
        relationship = (contact.get("relationship") or "").lower()
        if relationship and re.search(rf"\b{re.escape(relationship)}\b", low):
            return contact
    return None


def _provided_message(text: str) -> str | None:
    quoted = re.search(r"[\"“](.+?)[\"”]", text, re.S)
    if quoted and len(quoted.group(1)) > 12:
        return quoted.group(1).strip()
    colon = re.search(
        r"\b(?:reply|respond|draft|answer|write back|reponds|réponds|redige|rédige)\b"
        r"[^:]{0,60}:\s*(.+)$",
        text,
        re.I | re.S,
    )
    if colon and len(colon.group(1)) > 12:
        return colon.group(1).strip()
    return None


def _parse_lesson(text: str) -> dict[str, str] | None:
    """Turn a teaching sentence into a trigger/response rule.

    ``when a customer asks for a discount, say no discounts`` becomes
    ``{"trigger": "a customer asks for a discount", "response": "no discounts"}``.
    A rule without a trigger is still stored as a general preference.
    """
    content = (text or "").strip().strip('"“”')
    if not content:
        return None
    if content.lower().startswith("to "):
        # "Teach me to speak Luganda" is a request for a lesson, not a rule.
        return None
    match = _RULE_CLAUSE_RE.match(content) or _RULE_COLON_RE.match(content)
    if match:
        trigger = match.group(1).strip(" .,:;-")
        response = match.group(2).strip(" .,:;-")
        if trigger and response:
            return {"trigger": trigger, "response": response}
    return {"trigger": "general", "response": content.strip(" .,:;-")}


def _tone(text: str) -> str:
    low = _fold(text)
    if re.search(r"\b(firm|direct|assertive|strict|ferme|direct|assertif|strict)\b", low):
        return "firm"
    if re.search(r"\b(casual|friendly|relaxed|short|brief|amical|decontracte|desinvolte|court|bref)\b", low):
        return "casual"
    return "polite"


def _reply_language(text: str, session_language: str) -> str:
    low = _fold(text)
    if re.search(r"\bin\s+(swahili|kiswahili)\b", low) or re.search(
        r"\ben\s+(swahili|kiswahili)\b", low
    ):
        return "sw"
    if re.search(r"\bin\s+(luganda)\b", low) or re.search(r"\ben\s+luganda\b", low):
        return "lg"
    if re.search(r"\bin\s+english\b", low) or re.search(r"\ben\s+anglais\b", low):
        return "en"
    if re.search(r"\bin\s+french\b", low) or re.search(r"\ben\s+francais\b", low):
        return "fr"
    return session_language


def _split_segments(text: str) -> list[str]:
    # Do not split a pasted message that follows a colon; the content is data,
    # not a second instruction.
    if ":" in text and len(text.split(":", 1)[1]) > 60:
        return [text]
    chunks = re.split(r"\s*;\s*|\s+\bthen\b\s+|\s+\bpuis\b\s+", text, flags=re.I)
    action = (
        r"(?:please\s+)?(?:add|create|make|write|jot|set|put|remind|schedule|call|"
        r"phone|ring|send|text|open|note|check|read|show|summari[sz]e|explain|"
        r"translate|remember|forget|play|"
        r"ajoute|crée|cree|ecris|écris|mets|met|rappelle|appelle|envoie|ouvre|"
        r"note|verifie|vérifie|lis|montre|resume|résume|explique|traduis)\b"
    )
    parts: list[str] = []
    for chunk in chunks:
        pieces = re.split(rf"\s+\band\s+(?={action})|\s+\bet\s+(?={action})", chunk, flags=re.I)
        parts.extend(piece.strip() for piece in pieces if piece.strip())
    return parts


def plan(text: str, language: str, ctx: dict[str, Any]) -> Plan:
    raw = (text or "").strip()
    now: datetime = ctx.get("now") or datetime.now().astimezone()
    contacts: list[dict] = ctx.get("contacts") or []

    if not raw:
        return Plan(kind="chat", text=raw, language=language, reason="")

    teach = _TEACH_RE.match(raw)
    if teach:
        lesson = _parse_lesson(teach.group(1))
        if lesson:
            return Plan(
                kind="lesson_write",
                text=raw,
                language=language,
                meta={**lesson, "text": raw},
                reason=(
                    "Vous m'avez appris une règle à réutiliser."
                    if language == "fr"
                    else "You taught me a rule to use later."
                ),
            )

    memory = re.match(r"^(?:please\s+)?remember\s+that\s+(.+)$", raw, re.I | re.S)
    if not memory:
        memory = re.match(
            r"^(?:please\s+)?remember\s+((?:my|i|we|you)\b.+)$", raw, re.I | re.S
        )
    if not memory:
        memory = re.match(
            r"^(?:tafadhali\s+)?kumbuka\s+(?:kwamba|kuwa)\s+(.+)$", raw, re.I | re.S
        )
    if not memory:
        memory = re.match(
            r"^(?:please\s+)?jjukira\s+nti\s+(.+)$", raw, re.I | re.S
        )
    if not memory:
        # French input is matched on a folded copy; slice the original so the
        # saved memory keeps the user's own spelling and accents.
        flat = _fold(raw)
        french_memory = re.match(
            r"^(?:souviens[- ]toi|rappelle[- ]toi)\s+(?:que|qu['’])\s*(.+)$", flat, re.S
        ) or re.match(r"^(?:garde|retiens)\s+en\s+memoire\s+(?:que\s+)?(.+)$", flat, re.S)
        if french_memory:
            memory = french_memory
            memory_text = raw[french_memory.start(1):french_memory.end(1)].strip()
            return Plan(
                kind="memory_write",
                text=raw,
                language=language,
                meta={"memory": memory_text},
                reason=(
                    "Vous m'avez demandé de retenir quelque chose."
                    if language == "fr"
                    else "You asked me to remember something."
                ),
            )
    if memory:
        return Plan(
            kind="memory_write",
            text=raw,
            language=language,
            meta={"memory": memory.group(1).strip()},
            reason=(
                "Vous m'avez demandé de retenir quelque chose."
                if language == "fr"
                else "You asked me to remember something."
            ),
        )

    forget = re.match(r"^(?:please\s+)?forget\s+that\s+(.+)$", raw, re.I | re.S)
    if not forget:
        forget = re.match(
            r"^(?:please\s+)?forget\s+((?:my|i|we|you)\b.+)$", raw, re.I | re.S
        )
    if not forget:
        forget = re.match(
            r"^(?:tafadhali\s+)?sahau\s+(?:kwamba|kuwa)\s+(.+)$", raw, re.I | re.S
        )
    if not forget:
        forget = re.match(
            r"^(?:please\s+)?erabira\s+nti\s+(.+)$", raw, re.I | re.S
        )
    if not forget:
        flat = _fold(raw)
        french_forget = re.match(
            r"^(?:oublie|efface)\s+(?:que\s+|la\s+memoire\s+de\s+|le\s+souvenir\s+de\s+)?(.+)$",
            flat,
            re.S,
        )
        if french_forget:
            return Plan(
                kind="memory_forget",
                text=raw,
                language=language,
                meta={"query": raw[french_forget.start(1):french_forget.end(1)].strip()},
                reason=(
                    "Vous m'avez demandé d'oublier quelque chose."
                    if language == "fr"
                    else "You asked me to forget something."
                ),
            )
    if forget:
        return Plan(
            kind="memory_forget",
            text=raw,
            language=language,
            meta={"query": forget.group(1).strip()},
            reason=(
                "Vous m'avez demandé d'oublier quelque chose."
                if language == "fr"
                else "You asked me to forget something."
            ),
        )

    segments = _split_segments(raw)
    parts: list[PlanPart] = []
    for segment in segments:
        part = _segment_plan(segment, language, ctx, contacts, now, raw)
        if part:
            parts.append(part)

    actions = [part for part in parts if part.kind not in {"chat"}]
    if actions:
        parts = actions
    elif not parts:
        parts = [
            PlanPart(
                kind="chat",
                meta={"text": raw},
                reason="",
            )
        ]

    for part in parts:
        if part.clarification:
            return Plan(
                kind="clarify",
                text=raw,
                language=language,
                meta={"text": raw},
                reason="",
                parts=[part],
                clarification=part.clarification,
            )

    calls: list[ToolCall] = []
    for part in parts:
        part.call_start = len(calls)
        for call in part.meta.pop("_calls", []):
            calls.append(ToolCall(call["tool"], call["args"]))
            part.call_count += 1

    if len(parts) == 1:
        kind = parts[0].kind
        meta = parts[0].meta
        reason = parts[0].reason
    else:
        kind = "multi"
        meta = {"segments": [part.meta.get("text", "") for part in parts]}
        if language == "fr":
            phrases = [KIND_PHRASES_FR.get(part.kind, part.kind) for part in parts]
            if len(phrases) == 2:
                reason = f"Vous m'avez demandé de {phrases[0]} et de {phrases[1]}."
            else:
                reason = (
                    "Vous m'avez demandé de "
                    + ", de ".join(phrases[:-1])
                    + f" et de {phrases[-1]}."
                )
        else:
            phrases = [KIND_PHRASES.get(part.kind, part.kind) for part in parts]
            if len(phrases) == 2:
                reason = f"You asked me to {phrases[0]} and {phrases[1]}."
            else:
                reason = "You asked me to " + ", ".join(phrases[:-1]) + f" and {phrases[-1]}."

    return Plan(
        kind=kind,
        text=raw,
        language=language,
        calls=calls,
        meta=meta,
        reason=reason,
        parts=parts,
    )


def _localized_segment(
    s: str, language: str, contacts: list[dict], now: datetime | None = None
) -> PlanPart | None:
    """Small, curated Swahili and Luganda command set for the live demo.

    This is intentionally narrow: it covers the actions shown on stage and
    falls back to the English planner or a normal chat reply for everything
    else. The same consent checks apply to every route.
    """
    low = s.lower()
    fr = _fold(s)
    calls: list[dict] = []

    # --- French command set -----------------------------------------------
    # Accent-insensitive on purpose: a French user on a phone keyboard may not
    # type accents, and both spellings must reach the same consent-checked tool.
    if language == "fr":
        # Explicit "brouillon de message" comes before the inbox reader so the
        # word "message" inside "brouillon de message" is not read as an inbox
        # request. It also beats draft-a-reply for the same reason.
        draft = re.match(
            r"^(?:ouvre|ouvrir|prepare|commence)\s+(?:un\s+)?brouillon"
            r"(?:\s+de\s+message)?(?:\s+(?:avec|pour|a)\s+(.+))?$",
            fr,
        )
        if draft:
            name = _clean_target(
                _raw_fragment(s, draft.group(1)) if draft.group(1) else ""
            )
            contact = _find_contact(name, contacts) if name else None
            resolved = contact["name"] if contact else name or None
            calls.append({"tool": "apps.open", "args": {"name": resolved}})
            return PlanPart(
                kind="whatsapp",
                meta={"_calls": calls, "name": resolved, "text": s},
                reason=(
                    f"Vous m'avez demandé de préparer un brouillon de message pour {sentence_name(resolved)}."
                    if resolved
                    else "Vous m'avez demandé de préparer un brouillon de message."
                ),
            )

        read = re.search(
            r"\b(?:lis|lire|ouvre|ouvrir|verifie|montre|regarde|resume|fais\s+le\s+point\s+sur)\b"
            r".*\b(?:messages?|boite|inbox|sms|textos?)\b",
            fr,
        ) or re.search(r"\b(?:des|de\s+nouveaux|nouveaux)\s+messages\b", fr)
        if read:
            contact = _find_contact(s, contacts)
            calls.append(
                {
                    "tool": "messages.list",
                    "args": {
                        "unread_only": True,
                        "limit": 10,
                        **({"contact": contact["name"]} if contact else {}),
                    },
                }
            )
            return PlanPart(
                kind="messages_summary",
                meta={
                    "_calls": calls,
                    "contact": contact["name"] if contact else None,
                    "text": s,
                },
                reason=(
                    f"Vous m'avez demandé de vérifier vos messages de {sentence_name(contact['name'])}."
                    if contact
                    else "Vous m'avez demandé de vérifier vos messages."
                ),
            )

        reply_draft = re.match(
            r"^(?:aide[- ]moi\s+a\s+)?(?:reponds|repondre|redige|rediger)\s+"
            r"(?:une\s+reponse\s+)?(?:a|pour|au|aux)?\s*(.+)$",
            fr,
        ) or re.match(
            r"^(?:que\s+dois[- ]je\s+repondre|quoi\s+repondre)\s+(?:a)?\s*(.+)$", fr
        )
        if reply_draft:
            rest = _raw_fragment(s, reply_draft.group(1))
            contact = _find_contact(rest, contacts)
            calls.append(
                {
                    "tool": "messages.list",
                    "args": {
                        "unread_only": True,
                        "limit": 1,
                        **({"contact": contact["name"]} if contact else {}),
                    },
                }
            )
            target = contact["name"] if contact else None
            return PlanPart(
                kind="draft_replies",
                meta={
                    "_calls": calls,
                    "provided_text": _provided_message(s),
                    "contact": target,
                    "tone": _tone(s),
                    "reply_language": _reply_language(s, language),
                    "text": s,
                },
                reason=(
                    f"Vous m'avez demandé de vous aider à répondre à {sentence_name(target)}."
                    if target
                    else "Vous m'avez demandé de vous aider à répondre à un message."
                ),
            )

        call = re.match(
            r"^(?:appelle|appeler|telephone|telephoner)\s+(?:a\s+)?(.+)$", fr
        )
        if call:
            target = _clean_target(_raw_fragment(s, call.group(1)))
            contact = _find_contact(target, contacts)
            name = contact["name"] if contact else target
            if not name:
                return PlanPart(
                    kind="call", clarification="Qui dois-je appeler ?"
                )
            calls.append({"tool": "phone.call", "args": {"name": name}})
            return PlanPart(
                kind="call",
                meta={"_calls": calls, "name": name, "text": s},
                reason=f"Vous m'avez demandé d'appeler {sentence_name(name)}.",
            )

        note = re.match(
            r"^(?:ajoute|ajouter|ecris|prends|cree)\s+(?:un|une)?\s*"
            r"(?:note|pense[- ]bete)\s*(?:que|:|disant)?\s*(.+)$",
            fr,
        ) or re.match(r"^note\s*[:\-]\s*(.+)$", fr)
        if note:
            body = _raw_fragment(s, note.group(1)).strip(" .,:;-")
            title = _title_from(body, fallback="Note")
            calls.append(
                {"tool": "notes.create", "args": {"title": title, "body": body}}
            )
            return PlanPart(
                kind="note",
                meta={"_calls": calls, "title": title, "body": body, "text": s},
                reason=f"Vous m'avez demandé d'ajouter une note : {title}.",
            )

        reminder = re.match(
            r"^(?:rappelle[- ]moi|pense\s+a\s+me\s+rappeler)\s+(?:de\s+)?(.+)$", fr
        ) or re.match(
            r"^(?:cree|ajoute|mets)\s+(?:un\s+)?rappel\s+(?:pour|a)?\s*(.+)$", fr
        )
        if reminder:
            body = _raw_fragment(s, reminder.group(1))
            when = parse_when(body, now)
            defaulted = False
            if not when:
                when = (now + timedelta(hours=1)).replace(second=0, microsecond=0)
                defaulted = True
            title = _title_from(body, fallback="Rappel")
            calls.append(
                {
                    "tool": "calendar.create",
                    "args": {
                        "title": title,
                        "start_at": when.isoformat(timespec="seconds"),
                        "duration_min": 30,
                    },
                }
            )
            return PlanPart(
                kind="reminder",
                meta={
                    "_calls": calls,
                    "title": title,
                    "start_at": when.isoformat(timespec="seconds"),
                    "defaulted_time": defaulted,
                    "text": s,
                },
                reason=f"Vous m'avez demandé de définir un rappel : {title}.",
            )

        alarm = re.match(
            r"^(?:mets|met|regle|programme)\s+(?:une\s+)?alarme\s+(?:pour|a)?\s*(.+)$",
            fr,
        ) or re.match(r"^(?:reveille[- ]moi)\s+(?:a)?\s*(.+)$", fr)
        if alarm:
            when = parse_when(_raw_fragment(s, alarm.group(1)), now, default_am=True)
            if not when:
                return PlanPart(
                    kind="alarm",
                    clarification="Pour quelle heure veux-tu l'alarme ?",
                )
            calls.append(
                {
                    "tool": "alarms.create",
                    "args": {"time": when.strftime("%H:%M"), "label": "Alarme"},
                }
            )
            return PlanPart(
                kind="alarm",
                meta={"_calls": calls, "time": when.isoformat(timespec="seconds")},
                reason=f"Vous m'avez demandé de régler une alarme à {when.strftime('%H:%M')}.",
            )

        send = re.match(
            r"^(?:envoie|envoyer)\s+(?:un\s+)?(?:message|sms|texto)\s+(?:a|pour)\s+"
            r"(.+?)\s+(?:disant|qui\s+dit|:)\s*(.+)$",
            fr,
        )
        if send:
            target = _clean_target(_raw_fragment(s, send.group(1)))
            body = _raw_fragment(s, send.group(2)).strip()
            calls.append(
                {
                    "tool": "messages.send",
                    "args": {"name": target, "body": body, "channel": "sms"},
                }
            )
            return PlanPart(
                kind="send_message",
                meta={
                    "_calls": calls,
                    "preview": {"to": target, "body": body},
                    "text": s,
                },
                reason=f"Vous m'avez demandé d'envoyer un message à {target}.",
            )

        contact_lookup = re.match(
            r"^(?:numero|trouve\s+le\s+contact|cherche\s+le\s+contact)\s+(?:de|pour)\s+(.+)$",
            fr,
        )
        if contact_lookup:
            query = _clean_target(_raw_fragment(s, contact_lookup.group(1)))
            if len(query) >= 2:
                calls.append({"tool": "contacts.search", "args": {"query": query}})
                return PlanPart(
                    kind="contacts",
                    meta={"_calls": calls, "query": query, "text": s},
                    reason=f"Vous m'avez demandé de chercher « {query} » dans vos contacts.",
                )

        study = re.match(
            r"^(?:explique[- ]moi|explique|expliquer|resume|resumer|"
            r"aide[- ]moi\s+a\s+comprendre)\s+(.+)$",
            fr,
        )
        if study:
            return PlanPart(
                kind="study",
                meta={
                    "text": _raw_fragment(s, study.group(1)).strip(),
                    "prompt": s,
                },
                reason="Vous m'avez demandé d'expliquer quelque chose.",
            )

        translate = re.match(
            r"^(?:traduis|traduire)\s+(.+?)\s+(?:en|vers)\s+"
            r"(francais|anglais|swahili|kiswahili|luganda)\s*[.!?]*$",
            fr,
        )
        if translate:
            source = _raw_fragment(s, translate.group(1)).strip()
            target_name = translate.group(2)
            target = {
                "francais": "fr",
                "anglais": "en",
                "swahili": "sw",
                "kiswahili": "sw",
                "luganda": "lg",
            }[target_name]
            return PlanPart(
                kind="translate",
                meta={"text": source, "target": target, "prompt": s},
                reason="Vous m'avez demandé de traduire quelque chose.",
            )

    # --- read the inbox ----------------------------------------------------
    sw_read = re.search(r"\b(?:angalia|soma|onyesha|nina)\b.*\b(?:ujumbe|sms)\b", low)
    lg_read = re.search(r"\b(?:kebera|soma|laga|nina)\b.*\b(?:obubaka|sms)\b", low)
    if (language == "sw" and sw_read) or (language == "lg" and lg_read):
        contact = _find_contact(s, contacts)
        calls.append(
            {
                "tool": "messages.list",
                "args": {
                    "unread_only": True,
                    "limit": 10,
                    **({"contact": contact["name"]} if contact else {}),
                },
            }
        )
        return PlanPart(
            kind="messages_summary",
            meta={
                "_calls": calls,
                "contact": contact["name"] if contact else None,
                "text": s,
            },
            reason=(
                f"You asked me to check your messages from {sentence_name(contact['name'])}."
                if contact
                else "You asked me to check your messages."
            ),
        )

    # --- draft a reply -----------------------------------------------------
    sw_draft = re.match(
        r"^(?:tafadhali\s+)?(?:nisaidie\s+)?(?:kujibu|nijibu|jibu)\s+(.+)$",
        s,
        re.I,
    )
    lg_draft = re.match(
        r"^(?:please\s+)?(?:nkuyambe\s+)?(?:okuddamu|nkuwandiikire\s+eddamu|ddamu)\s+(.+)$",
        s,
        re.I,
    )
    draft_match = sw_draft if language == "sw" else (lg_draft if language == "lg" else None)
    if draft_match:
        rest = draft_match.group(1).strip()
        contact = _find_contact(rest, contacts)
        calls.append(
            {
                "tool": "messages.list",
                "args": {
                    "unread_only": True,
                    "limit": 1,
                    **({"contact": contact["name"]} if contact else {}),
                },
            }
        )
        target = contact["name"] if contact else None
        return PlanPart(
            kind="draft_replies",
            meta={
                "_calls": calls,
                "provided_text": None,
                "contact": target,
                "tone": "polite",
                "reply_language": language,
                "text": s,
            },
            reason=(
                f"You asked me to help you reply to {sentence_name(target)}."
                if target
                else "You asked me to help you reply to a message."
            ),
        )

    # --- call --------------------------------------------------------------
    sw_call = re.match(r"^(?:tafadhali\s+)?(?:mpigie|nipigie|pigia)\s+(.+)$", s, re.I)
    lg_call = re.match(
        r"^(?:please\s+)?(?:nkube|kuba\s+essimu|kubira)\s+(.+)$", s, re.I
    )
    call_match = sw_call if language == "sw" else (lg_call if language == "lg" else None)
    if call_match:
        target = _clean_target(call_match.group(1))
        contact = _find_contact(target, contacts)
        name = contact["name"] if contact else target
        if not name:
            return PlanPart(kind="call", clarification="Who should I call?")
        calls.append({"tool": "phone.call", "args": {"name": name}})
        return PlanPart(
            kind="call",
            meta={"_calls": calls, "name": name, "text": s},
            reason=f"You asked me to call {sentence_name(name)}.",
        )

    # --- WhatsApp ----------------------------------------------------------
    sw_wa = re.match(
        r"^(?:fungua|nifungulie)\s+whatsapp(?:\s+(?:kwa|na)\s+(.+))?$", s, re.I
    )
    lg_wa = re.match(
        r"^(?:ggula|niggulire)\s+whatsapp(?:\s+(?:ku|ne)\s+(.+))?$", s, re.I
    )
    wa_match = sw_wa if language == "sw" else (lg_wa if language == "lg" else None)
    if wa_match:
        target = (wa_match.group(1) or "").strip()
        contact = _find_contact(target, contacts) if target else None
        resolved = contact["name"] if contact else target or None
        calls.append({"tool": "apps.open", "args": {"name": resolved}})
        return PlanPart(
            kind="whatsapp",
            meta={"_calls": calls, "name": resolved, "text": s},
            reason=f"You asked me to open WhatsApp{' for ' + sentence_name(resolved) if resolved else ''}.",
        )

    # --- note --------------------------------------------------------------
    sw_note = re.match(
        r"^(?:ongeza|andika)\s+dokezo(?:\s+(?:kwamba|kuhusu|kwa))?\s*[:\-]?\s*(.+)$",
        s,
        re.I,
    )
    lg_note = re.match(
        r"^(?:yongera|wandiika)\s+ekiwandiiko(?:\s+(?:nti|ku\s+bya))?\s*[:\-]?\s*(.+)$",
        s,
        re.I,
    )
    note_match = sw_note if language == "sw" else (lg_note if language == "lg" else None)
    if note_match:
        body = note_match.group(1).strip(" .,:;-")
        title = _title_from(body, fallback="Note")
        calls.append({"tool": "notes.create", "args": {"title": title, "body": body}})
        return PlanPart(
            kind="note",
            meta={"_calls": calls, "title": title, "body": body, "text": s},
            reason=f"You asked me to add a note: {title}.",
        )

    # --- study -------------------------------------------------------------
    sw_study = re.match(
        r"^(?:tafadhali\s+)?(?:nisaidie\s+)?(?:kueleza|kufafanua|eleza|fafanua)\s+(.+)$",
        s,
        re.I,
    )
    lg_study = re.match(
        r"^(?:please\s+)?(?:nkuyambe\s+)?(?:okunnyonnyola|nnyonnyole|nyonnyola)\s+(.+)$",
        s,
        re.I,
    )
    study_match = (
        sw_study if language == "sw" else (lg_study if language == "lg" else None)
    )
    if study_match:
        return PlanPart(
            kind="study",
            meta={"text": study_match.group(1).strip(), "prompt": s},
            reason="You asked me to explain something.",
        )

    # --- translate ---------------------------------------------------------
    sw_translate = re.match(
        r"^(?:tafsiri|nitafsiri)\s+(.+?)\s+kwa\s+(kiswahili|kiingereza|luganda)[.!?]?\s*$",
        s,
        re.I,
    )
    lg_translate = re.match(
        r"^(?:kyusa|nkyuse)\s+(.+?)\s+mu\s+(luganda|lungereza|kiswahili)[.!?]?\s*$",
        s,
        re.I,
    )
    translate_match = (
        sw_translate
        if language == "sw"
        else (lg_translate if language == "lg" else None)
    )
    if translate_match:
        source = translate_match.group(1).strip()
        target = translate_match.group(2).lower()
        target = {
            "kiswahili": "sw",
            "kiingereza": "en",
            "lungereza": "en",
            "luganda": "lg",
        }[target]
        return PlanPart(
            kind="translate",
            meta={"text": source, "target": target, "prompt": s},
            reason="You asked me to translate something.",
        )

    return None


_TENURE_FOLLOWUP_RE = re.compile(
    r"\bwhen\s+(?:did|does|is)\b.*\b(?:get\s+into\s+power|take\s+office|assume\s+office|come\s+into\s+power|come\s+into\s+office|start(?:ed)?|begin|in\s+office|be\s+in\s+office|take\s+charge|assumed\s+office|in\s+(?:office|power|charge))\b",
    re.I,
)

_AGE_FOLLOWUP_RE = re.compile(
    r"\bhow old (?:is|was) (?:he|she|him|her|they|them)\b|"
    r"\bhow old (?:is|was) the (?:president|prime minister|king|queen)\s*[?.!]*$|"
    r"\bwhat(?:'s|\s+is) (?:his|her|their) age\b|"
    r"\bwhen (?:was|is) (?:he|she|they) born\b|"
    r"\bwhen (?:was|is) the (?:president|prime minister|king|queen) born\s*[?.!]*$|"
    r"\b(?:his|her|their) (?:date of birth|birthday)\b",
    re.I,
)

_WHO_FOLLOWUP_RE = re.compile(
    r"^who(?:'s|\s+is|\s+was)\s+(?:he|she|they|him|her|them)\s*[?.!]*$", re.I
)

_AGE_QUESTION_RE = re.compile(
    r"^how old (?:is|are|was|were)\s+(.+?)[?.!]*$", re.I
)
_AGE_OF_RE = re.compile(
    r"^what(?:'s|\s+is)\s+the\s+age\s+of\s+(.+?)[?.!]*$", re.I
)
_AGE_POSSESSIVE_RE = re.compile(
    r"^what(?:'s|\s+is)\s+(.+?)'s\s+age\b[?.!]*$", re.I
)
_PRONOUN_SUBJECTS = {
    "he",
    "she",
    "him",
    "her",
    "they",
    "them",
    "i",
    "me",
    "we",
    "us",
    "you",
}

_GENERIC_FACT_RE = re.compile(
    r"^(?:who|what|when|where|why|how|which|whose)\b", re.I
)
_NON_FACT_RE = re.compile(
    r"^(?:"
    r"what(?:'s| is) (?:this|that|it|up|new|next|going on|wrong|the matter)\b|"
    r"what(?:'s| is) your\b|"
    r"what are you\b|who are you\b|who am i\b|who is (?:this|that)\b|"
    r"how are you\b|how old are you\b|where are you\b|how do you feel\b|"
    r"how (?:do|can|could|should|would) (?:i|we)\b|"
    r"what (?:can|could|should) (?:i|we|you)\b|"
    r"what (?:time|day|date) (?:is it|is it today)\b|"
    r"what(?:'s| is) the (?:time|date|day|weather|news|headlines?|latest|traffic|price|exchange rate)\b|"
    r"what day is (?:it|today)\b|"
    r"(?:how(?:'s| is)|what(?:'s| is)) (?:the )?weather\b|"
    r"is it (?:raining|sunny|hot|cold)\b|"
    r"how much (?:is|does|do|are)\b|"
    r"what(?:'s| is) (?:on|in) my\b|"
    r"where(?:'s| is) my\b|"
    r"when(?:'s| is) my\b|"
    r"what(?:'s| is) the best\b|"
    r"should i\b"
    r")",
    re.I,
)


_META_ANSWER_RES: dict[str, list[str]] = {
    "capabilities": [
        r"\bwhat can you do\b",
        r"\bwhat do you do\b",
        r"\bwhat can you help me with\b",
        r"\bwhat can you help with\b",
        r"\bhow can you help\b",
        r"\bcan you help me\b",
        r"\bwhat are your capabilities\b",
        r"^help$",
    ],
    "languages": [
        r"\bhow many languages?\b",
        r"\bwhat languages?\b",
        r"\bwhich languages?\b",
        r"\bdo you speak\b",
        r"\bcan you speak\b",
    ],
    "privacy": [
        r"\bdo you use the internet\b",
        r"\bis this private\b",
        r"\bwhere does my data go\b",
        r"\bis you (?:recording|recording me|listening)\b",
        r"\bdo you (?:record|recording|listen|reading)\b",
    ],
    "identity": [
        r"\bwho are you\b",
        r"\bwhat are you\b",
        r"\bwhats your name\b",
        r"\bwhat is your name\b",
    ],
    "learning": [
        r"\bwhat have you learned\b",
        r"\bwhat did you learn\b",
        r"\bwhat have i taught you\b",
        r"\bwhat did i teach you\b",
        r"\bshow me what you learned\b",
    ],
}


def _meta_answer_for(text: str) -> str | None:
    """Return a well-scoped assistant topic for self-questions, if any.

    Topics such as "how many languages can you speak?" or "what can you do?" have
    curated, honest demo answers. Routing them here keeps the generative teacher
    model from inventing off-topic replies during the live demo.
    """
    low = (text or "").lower()
    for topic, patterns in _META_ANSWER_RES.items():
        for pattern in patterns:
            if re.search(pattern, low, re.I):
                return topic
    return None


def _generic_search_query(text: str) -> str:
    """Turn a natural question into a search phrase Wikipedia can rank.

    Full questions work well for many lookups, but some forms (“what causes
    earthquakes”, “how do vaccines work”) rank mythology or narrow sub-articles
    above the obvious topic. These small rewrites keep the query public and
    deterministic.
    """
    value = (text or "").strip(" ?.!")
    rules = (
        (r"^what causes\s+(.+)$", r"\1"),
        (r"^who invented\s+(.+)$", r"invention of \1"),
        (r"^who discovered\s+(.+)$", r"discovery of \1"),
        (
            r"^how (?:do|does|did)\s+(?:you\s+)?(?:make|cook|prepare)\s+(.+)$",
            r"\1",
        ),
        (r"^how (?:do|does|did)\s+(.+?)\s+work\??$", r"\1"),
        (
            r"^how (?:tall|big|long|far|deep|high|hot|cold|fast|heavy|old)\s+"
            r"(?:is|are|was|were)\s+(.+)$",
            r"\1",
        ),
    )
    for pattern, replacement in rules:
        match = re.match(pattern, value, re.I)
        if match:
            return match.expand(replacement).strip(" ?.!")
    return value


def _fact_lookup(text: str, ctx: dict[str, Any] | None = None) -> dict | None:
    """Detect simple public-facts questions before personal contacts.

    These patterns only ever match public-facts questions ("who is the president
    of Uganda", "what is the capital of Kenya", "what is KFC in full"), never a
    person the user knows. Anything that sounds personal is left to the normal
    chat or contacts paths.

    Follow-ups such as "When did he get into power?" are answered from the last
    public fact in this conversation (the ctx ``last_fact``), so the assistant
    can build on "Who is the president of Uganda?" without repeating it.
    """
    text = (text or "").replace("’", "'").strip()
    low = text.lower()
    contacts = (ctx or {}).get("contacts") or []
    last_fact = (ctx or {}).get("last_fact") or {}

    def public(question: dict) -> dict | None:
        query = str(question.get("query") or "")
        # "US" is a country, not the pronoun "us". Keep this in sync with the
        # web tool's privacy guard.
        scan = re.sub(
            r"(?<!\w)U\.?S\.?A?\.?(?!\w)|(?<!\w)USA(?!\w)", "United States", query
        )
        if re.search(
            r"\b(?:my|our|your|his|her|their|me|i|we|us|he|she|him|them|they)\b",
            scan.lower(),
        ):
            # Personal or context questions never leave the device for a web lookup.
            return None
        return question

    def mentions_contact(value: str) -> bool:
        probe = f" {(value or '').lower()} "
        for contact in contacts:
            name = str(contact.get("name") or "").strip()
            if not name:
                continue
            if re.search(rf"(?<!\w){re.escape(name.lower())}(?!\w)", probe):
                return True
            for part in re.split(r"\s+", name):
                part = part.strip(".")
                if len(part) > 2 and re.search(
                    rf"\b{re.escape(part.lower())}\b", probe
                ):
                    return True
        return False

    def last_president_query() -> tuple[str, str, bool]:
        kind = str(last_fact.get("kind") or "")
        query = str(last_fact.get("query") or "").strip()
        topic = str(last_fact.get("topic") or "").strip()
        if kind == "president" and query:
            return query, topic, True
        if query.lower().startswith("president of "):
            return query, topic, True
        return "", "", False

    def last_public_subject() -> tuple[str, str]:
        query = str(last_fact.get("query") or "").strip()
        topic = str(last_fact.get("topic") or "").strip()
        source = last_fact.get("source") or {}
        source_title = str(source.get("title") or "").strip()
        if source_title and not source_title.lower().startswith(
            ("president of ", "capital of ")
        ):
            return source_title, topic or source_title
        if query and not query.lower().startswith(("president of ", "capital of ")):
            return query, topic or query
        return "", ""

    # --- follow-ups that reuse the last public fact ------------------------
    if (
        re.search(r"\bsince\s+when\b", low)
        or re.search(r"\bhow\s+long\s+(?:has|have|did|is)\b", low)
        or _TENURE_FOLLOWUP_RE.search(low)
    ):
        query, topic, ok = last_president_query()
        if ok:
            return {
                "kind": "president",
                "query": query,
                "topic": topic,
                "follow_up": True,
                "follow_up_kind": "tenure",
            }
        return None

    if _AGE_FOLLOWUP_RE.search(low):
        query, topic, ok = last_president_query()
        if ok:
            return {
                "kind": "age",
                "query": query,
                "topic": topic,
                "follow_up": True,
                "follow_up_kind": "age",
            }
        subject, subject_topic = last_public_subject()
        if subject:
            return {
                "kind": "age",
                "query": subject,
                "topic": subject_topic or subject,
                "follow_up": True,
                "follow_up_kind": "age",
            }
        return None

    if _WHO_FOLLOWUP_RE.match(text):
        query, topic, ok = last_president_query()
        if ok:
            return {
                "kind": "president",
                "query": query,
                "topic": topic,
                "follow_up": True,
                "follow_up_kind": "identity",
            }
        subject, subject_topic = last_public_subject()
        if subject:
            return public(
                {
                    "kind": "general",
                    "query": subject,
                    "topic": subject_topic or subject,
                    "follow_up": True,
                    "follow_up_kind": "identity",
                }
            )
        return None

    # --- named public facts -------------------------------------------------
    president = re.match(
        r"^who(?:'s|\s+is)?\s+(?:the\s+)?(?:current\s+)?president\s+of\s+(.+?)[?.!]*$",
        text,
        re.I,
    )
    if president:
        return public(
            {"kind": "president", "query": f"President of {president.group(1).strip()}", "topic": president.group(1).strip()}
        )

    country_pres = re.match(
        r"^who(?:'s|\s+is)?\s+(.+?)'s\s+(?:the\s+)?(?:current\s+)?president\b",
        text,
        re.I,
    )
    if country_pres:
        return public(
            {"kind": "president", "query": f"President of {country_pres.group(1).strip()}", "topic": country_pres.group(1).strip()}
        )

    capital = re.match(
        r"^what(?:'s|\s+is)?\s+(?:the\s+)?capital\s+of\s+(.+?)[?.!]*$",
        text,
        re.I,
    )
    if capital:
        return public(
            {"kind": "capital", "query": f"capital of {capital.group(1).strip()}", "topic": capital.group(1).strip()}
        )

    full_form = re.match(
        r"^what(?:'s|\s+is)?\s+the\s+full\s+form\s+of\s+(.+?)[?.!]*$",
        text,
        re.I,
    )
    if full_form:
        return public(
            {"kind": "full_form", "query": full_form.group(1).strip(), "topic": full_form.group(1).strip()}
        )

    full_form_short = re.match(
        r"^what(?:'s|\s+is)?\s+(.+?)\s+in\s+full[?.!]*$",
        text,
        re.I,
    )
    if full_form_short:
        return public(
            {"kind": "full_form", "query": full_form_short.group(1).strip(), "topic": full_form_short.group(1).strip()}
        )

    stands_for = re.match(
        r"^what(?:'s|\s+is)?\s+(.+?)\s+stands\s+for\b",
        text,
        re.I,
    )
    if stands_for:
        return public(
            {"kind": "full_form", "query": stands_for.group(1).strip(), "topic": stands_for.group(1).strip()}
        )

    # --- ages --------------------------------------------------------------
    age_match = (
        _AGE_QUESTION_RE.match(text)
        or _AGE_OF_RE.match(text)
        or _AGE_POSSESSIVE_RE.match(text)
    )
    if age_match:
        subject = age_match.group(1).strip(" ?.!")
        subject = re.sub(r"^(?:the|a|an)\s+", "", subject, flags=re.I).strip()
        if not subject or subject.lower() in _PRONOUN_SUBJECTS:
            return None
        if mentions_contact(subject):
            return None
        office = re.match(r"president\s+of\s+(.+)$", subject, re.I)
        if office:
            country = office.group(1).strip()
            return public(
                {
                    "kind": "age",
                    "query": f"President of {country}",
                    "topic": country,
                }
            )
        if re.fullmatch(r"(?:president|prime minister|king|queen)", subject, re.I):
            return None
        return public({"kind": "age", "query": subject, "topic": subject})

    # --- general public questions ------------------------------------------
    about = re.match(
        r"^(?:tell me about|what do you know about|do you know about)\s+(.+?)[?.!]*$",
        text,
        re.I,
    )
    if about:
        subject = about.group(1).strip()
        if subject and not mentions_contact(subject) and not _looks_like_calc(subject):
            return public({"kind": "general", "query": subject, "topic": subject})
        return None

    if (
        _GENERIC_FACT_RE.match(text)
        and len(text) >= 10
        and not _NON_FACT_RE.match(low)
        and not _looks_like_calc(text)
    ):
        if not mentions_contact(text):
            query = _generic_search_query(text)
            return public({"kind": "general", "query": query, "topic": query})
    return None


def _looks_like_calc(expression: str) -> bool:
    """Cheap heuristic: does this “answer” look like arithmetic?"""
    text = (expression or "").strip()
    if not re.search(r"\d", text):
        return False
    if re.search(r"%", text, re.I) and re.search(r"\bof\b", text, re.I):
        return True
    return bool(re.search(r"[+\-*/^]", text))


def _segment_plan(
    segment: str,
    language: str,
    ctx: dict[str, Any],
    contacts: list[dict],
    now: datetime,
    original: str,
) -> PlanPart | None:
    s = segment.strip()
    low = s.lower()
    calls: list[dict] = []

    localized = _localized_segment(s, language, contacts, now)
    if localized is not None:
        return localized

    # --- alarm -------------------------------------------------------------
    alarm = re.match(
        r"^(?:please\s+)?(?:set|create|put)\s+(?:an?\s+)?alarm\s+(?:for\s+|at\s+)?(.+)$",
        s,
        re.I,
    ) or re.match(r"^(?:please\s+)?wake me(?:\s+up)?\s+(?:at\s+)?(.+)$", s, re.I)
    if alarm:
        when = parse_when(alarm.group(1), now, default_am=True)
        if not when:
            return PlanPart(
                kind="alarm",
                clarification="What time should I set the alarm for?",
            )
        calls.append({"tool": "alarms.create", "args": {"time": when.strftime("%H:%M"), "label": "Alarm"}})
        return PlanPart(
            kind="alarm",
            meta={"_calls": calls, "time": when.isoformat(timespec="seconds")},
            reason=f"You asked me to set an alarm for {when.strftime('%H:%M')}.",
        )

    # --- reminder ----------------------------------------------------------
    reminder = (
        re.match(r"^(?:please\s+)?remind me(?:\s+to|\s+about)?\s+(.+)$", s, re.I)
        or re.match(r"^(?:please\s+)?remember to\s+(.+)$", s, re.I)
        or re.match(r"^(?:please\s+)?(?:set|create|add)\s+(?:a\s+)?reminder(?:\s+to|\s+for)?\s+(.+)$", s, re.I)
        or re.match(r"^(?:please\s+)?add\s+(.+?)\s+to\s+(?:my\s+)?calendar$", s, re.I)
        or re.match(r"^(?:please\s+)?schedule\s+(.+)$", s, re.I)
    )
    if reminder:
        body = reminder.group(1)
        when = parse_when(body, now)
        defaulted = False
        if not when:
            when = (now + timedelta(hours=1)).replace(second=0, microsecond=0)
            defaulted = True
        title = _title_from(body)
        calls.append(
            {
                "tool": "calendar.create",
                "args": {
                    "title": title,
                    "start_at": when.isoformat(timespec="seconds"),
                    "duration_min": 30,
                },
            }
        )
        return PlanPart(
            kind="reminder",
            meta={
                "_calls": calls,
                "title": title,
                "start_at": when.isoformat(timespec="seconds"),
                "defaulted_time": defaulted,
                "text": s,
            },
            reason=f"You asked me to set a reminder: {title}.",
        )

    # --- note --------------------------------------------------------------
    note = (
        re.match(
            r"^(?:please\s+)?(?:add|create|make|write|jot)\s+(?:a\s+)?note(?:\s+that|\s+saying|\s+to)?[:\s]+(.+)$",
            s,
            re.I,
        )
        or re.match(r"^(?:please\s+)?note\s+(?:that\s+)?[:\s]*(.+)$", s, re.I)
        or re.match(r"^(?:please\s+)?write down\s+(.+)$", s, re.I)
        or re.match(r"^(?:please\s+)?jot down\s+(.+)$", s, re.I)
    )
    if note:
        body = note.group(1).strip(" .,:;-")
        title = _title_from(body, fallback="Note")
        calls.append(
            {"tool": "notes.create", "args": {"title": title, "body": body}}
        )
        return PlanPart(
            kind="note",
            meta={"_calls": calls, "title": title, "body": body, "text": s},
            reason=f"You asked me to add a note: {title}.",
        )

    # --- send a message directly ------------------------------------------
    send = (
        re.match(
            r"^(?:please\s+)?send\s+(?:a\s+)?(?:message|text|sms)\s+to\s+(.+?)\s+(?:saying|that|:)\s*(.+)$",
            s,
            re.I,
        )
        or re.match(
            r"^(?:please\s+)?send\s+(.+?)\s+(?:a\s+)?(?:message|text|sms)\s+(?:saying|that|:)\s*(.+)$",
            s,
            re.I,
        )
        or re.match(r"^(?:please\s+)?text\s+(.+?)\s+(?:saying|that|:)\s*(.+)$", s, re.I)
    )
    if send:
        target = _clean_target(send.group(1)).replace(" on whatsapp", "")
        body = send.group(2).strip()
        calls.append(
            {
                "tool": "messages.send",
                "args": {"name": target, "body": body, "channel": "whatsapp" if "whatsapp" in low else "sms"},
            }
        )
        return PlanPart(
            kind="send_message",
            meta={
                "_calls": calls,
                "preview": {"to": target, "body": body},
                "text": s,
            },
            reason=f"You asked me to send a message to {target}.",
        )

    # --- call --------------------------------------------------------------
    call_match = re.match(r"^(?:please\s+)?(?:call|phone|ring)\s+(.+)$", s, re.I)
    if call_match:
        target = _clean_target(call_match.group(1))
        contact = _find_contact(target, contacts)
        if not target:
            return PlanPart(kind="call", clarification="Who should I call?")
        calls.append(
            {
                "tool": "phone.call",
                "args": {"name": contact["name"] if contact else target},
            }
        )
        name = contact["name"] if contact else target
        return PlanPart(
            kind="call",
            meta={"_calls": calls, "name": name, "text": s},
            reason=f"You asked me to call {sentence_name(name)}.",
        )

    # --- messages inbox ----------------------------------------------------
    if any(re.search(pattern, low) for pattern in _READ_PATTERNS):
        contact = _find_contact(s, contacts)
        unread_only = "all" not in low
        calls.append(
            {
                "tool": "messages.list",
                "args": {
                    "unread_only": unread_only,
                    "limit": 10,
                    **({"contact": contact["name"]} if contact else {}),
                },
            }
        )
        return PlanPart(
            kind="messages_summary",
            meta={
                "_calls": calls,
                "contact": contact["name"] if contact else None,
                "text": s,
            },
            reason=(
                f"You asked me to check your messages from {sentence_name(contact['name'])}."
                if contact
                else "You asked me to check your messages."
            ),
        )

    # --- Message draft -----------------------------------------------------
    # This explicit request must run before the generic draft-a-reply rule:
    # "open a message draft for Amina" contains both "draft" and a contact, so
    # the reply rule would otherwise claim it and ask for messages.read.
    # The UI presents a neutral web draft panel. The tool id stays apps.open
    # for compatibility with the existing consent/scopes data.
    draft = re.match(
        r"^(?:please\s+)?(?:open|prepare|start)\s+(?:a\s+)?message\s+draft"
        r"(?:\s+(?:with|for|to)\s+(.+))?$",
        s,
        re.I,
    )
    if draft:
        name = _clean_target(draft.group(1) or "")
        contact = _find_contact(name, contacts) if name else None
        resolved = contact["name"] if contact else name or None
        calls.append({"tool": "apps.open", "args": {"name": resolved}})
        return PlanPart(
            kind="whatsapp",
            meta={"_calls": calls, "name": resolved, "text": s},
            reason=(
                f"You asked me to prepare a message draft for {sentence_name(resolved)}."
                if resolved
                else "You asked me to prepare a message draft."
            ),
        )

    # --- draft a reply -----------------------------------------------------
    if _DRAFT_RE.search(low) and (_DRAFT_TARGET_RE.search(low) or _find_contact(s, contacts)):
        provided = _provided_message(s)
        contact = _find_contact(s, contacts)
        reply_lang = _reply_language(original, language)
        meta = {
            "provided_text": provided,
            "contact": contact["name"] if contact else None,
            "tone": _tone(original),
            "reply_language": reply_lang,
            "text": s,
        }
        if not provided:
            calls.append(
                {
                    "tool": "messages.list",
                    "args": {
                        "unread_only": True,
                        "limit": 1,
                        **({"contact": contact["name"]} if contact else {}),
                    },
                }
            )
        target = contact["name"] if contact else None
        return PlanPart(
            kind="draft_replies",
            meta={"_calls": calls, **meta},
            reason=(
                f"You asked me to help you reply to {sentence_name(target)}."
                if target
                else "You asked me to help you reply to a message."
            ),
        )

    # --- WhatsApp ----------------------------------------------------------
    wa = re.match(
        r"^(?:please\s+)?open\s+whatsapp(?:\s+(?:chat\s+)?(?:with|for)\s+(.+))?$", s, re.I
    )
    if wa:
        name = (wa.group(1) or "").strip()
        contact = _find_contact(name, contacts) if name else None
        resolved = contact["name"] if contact else name or None
        calls.append({"tool": "apps.open", "args": {"name": resolved}})
        return PlanPart(
            kind="whatsapp",
            meta={"_calls": calls, "name": resolved, "text": s},
            reason=(
                f"You asked me to prepare a message draft for {sentence_name(resolved)}."
                if resolved
                else "You asked me to prepare a message draft."
            ),
        )

    wa2 = re.match(
        r"^(?:please\s+)?message\s+(.+?)\s+(?:on|via)\s+whatsapp(?:\s+(?:saying|that)[:\s]+(.+))?$",
        s,
        re.I,
    )
    if wa2:
        name = _clean_target(wa2.group(1))
        body = (wa2.group(2) or "").strip()
        contact = _find_contact(name, contacts)
        resolved = contact["name"] if contact else name
        calls.append({"tool": "apps.open", "args": {"name": resolved, "body": body}})
        return PlanPart(
            kind="whatsapp",
            meta={"_calls": calls, "name": resolved, "body": body, "text": s},
            reason=f"You asked me to prepare a message for {sentence_name(resolved)}.",
        )

    # --- simple calculation ------------------------------------------------
    # Arithmetic runs before the public-fact lookup so "what is 15% of 200?"
    # cannot be mistaken for a natural-language Wikipedia question.
    calc_expr = re.match(r"^what(?:'s|\s+is)?\s+(.+?)[?.!]*$", s, re.I)
    if calc_expr and _looks_like_calc(calc_expr.group(1)):
        expression = calc_expr.group(1).strip()
        calls.append({"tool": "calc.calculate", "args": {"expression": expression}})
        return PlanPart(
            kind="calculate",
            meta={
                "_calls": calls,
                "expression": expression,
                "text": s,
            },
            reason=f'You asked me to calculate "{expression}".',
        )

    # --- well-scoped assistant questions -----------------------------------
    # Self-capability and language questions ("how many languages can you speak?",
    # "what can you do?") get curated answers instead of a generative reply, so
    # the teacher model never invents an off-topic response for them.
    meta_topic = _meta_answer_for(s)
    if meta_topic:
        return PlanPart(
            kind="chat",
            meta={"text": s, "meta_answer": meta_topic},
            reason="You asked me a question about myself.",
        )

    # --- public fact lookup -----------------------------------------------
    # Simple public-facts questions run before personal contacts so a question
    # like "Who is the president of Uganda?" never becomes a contact lookup.
    fact = _fact_lookup(s, ctx)
    if fact is not None:
        calls.append({"tool": "web.lookup", "args": {"query": fact["query"], "kind": fact["kind"]}})
        is_follow_up = bool(fact.get("follow_up"))
        return PlanPart(
            kind="web_lookup",
            meta={
                "_calls": calls,
                "query": fact["query"],
                "topic": fact["topic"],
                "fact_kind": fact["kind"],
                "follow_up": is_follow_up,
                "follow_up_kind": fact.get("follow_up_kind") or "",
                "preview": {"kind": "web", "query": fact["query"], "site": "Wikipedia"},
                "text": s,
            },
            reason=(
                f'I remember you asked about “{fact["query"]}” — here is the follow-up.'
                if is_follow_up
                else f'I need to look up “{fact["query"]}” on Wikipedia.'
            ),
        )

    # --- contacts ----------------------------------------------------------
    contact_lookup = (
        re.match(r"^(?:please\s+)?(?:who is|find|look up|search for|number for)\s+(.+)$", s, re.I)
        or re.match(r"^what(?:'s|\s+is)\s+(.+?)'s\s+(?:number|phone)\b", s, re.I)
    )
    if contact_lookup:
        query = _clean_target(contact_lookup.group(1))
        query = re.sub(r"^(?:my|the)\s+", "", query, flags=re.I)
        if query.lower() in _PRONOUN_SUBJECTS or len(query) < 2:
            return None
        calls.append({"tool": "contacts.search", "args": {"query": query}})
        return PlanPart(
            kind="contacts",
            meta={"_calls": calls, "query": query, "text": s},
            reason=f"You asked me to look up “{query}” in your contacts.",
        )

    # --- study / explain ---------------------------------------------------
    if re.search(
        r"\b(explain|help me understand|what does .+ mean|summari[sz]e (?:this|the following)|quiz me|study|assignment|homework)\b",
        low,
    ):
        content = s
        if ":" in s and len(s.split(":", 1)[1]) > 20:
            content = s.split(":", 1)[1].strip()
        quoted = re.search(r"[\"“](.+?)[\"”]", s, re.S)
        if quoted:
            content = quoted.group(1).strip()
        return PlanPart(
            kind="study",
            meta={"text": content, "prompt": s},
            reason="You asked me to explain something.",
        )

    # --- translate ---------------------------------------------------------
    translate = re.match(
        r"^(?:please\s+)?translate\s+(.+?)\s+(?:to|into)\s+(english|swahili|kiswahili|luganda)\s*$",
        s,
        re.I,
    )
    if translate:
        target = translate.group(2).lower()
        target = "sw" if target == "kiswahili" else ("lg" if target == "luganda" else ("sw" if target == "swahili" else "en"))
        return PlanPart(
            kind="translate",
            meta={"text": translate.group(1).strip(), "target": target, "prompt": s},
            reason="You asked me to translate something.",
        )

    return PlanPart(kind="chat", meta={"text": s}, reason="")
