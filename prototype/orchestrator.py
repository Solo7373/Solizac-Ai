"""Chat orchestration: plan, ask, execute, answer.

This is the only place that combines the planner, the consent ledger and the
tools. The order is deliberate: plan -> check grants -> request permission ->
execute -> compose. A model response can never create a grant or call a tool
directly.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from . import attachments, compose, config, consent, db, planner, seed, templates
from .llm import get_backend, public_describe
from .planner import Plan, ToolCall, sentence_name
from .tools import registry


SCENARIOS = [
    {
        "id": "messages",
        "label": "Check messages",
        "icon": "mail",
        "prompt": "Check my unread messages and tell me what's urgent.",
    },
    {
        "id": "reply",
        "label": "Reply to Amina",
        "icon": "send",
        "prompt": "Help me reply to Amina about the denim jacket.",
    },
    {
        "id": "study",
        "label": "Explain assignment",
        "icon": "book",
        "prompt": (
            'Explain this assignment: "Discuss how mobile money has changed small '
            'business in Uganda. Use at least three examples and cite one source."'
        ),
    },
    {
        "id": "plan",
        "label": "Plan my evening",
        "icon": "calendar",
        "prompt": "Remind me to call Mama at 5pm and add a note to buy milk.",
    },
    {
        "id": "call",
        "label": "Call Mama",
        "icon": "phone",
        "prompt": "Call Mama.",
    },
    {
        "id": "whatsapp",
        "label": "Draft a message",
        "icon": "chat",
        "prompt": "Open a message draft for Amina.",
    },
    {
        "id": "memory",
        "label": "Remember a preference",
        "icon": "spark",
        "prompt": "Remember that I prefer polite replies.",
    },
    {
        "id": "teach",
        "label": "Teach a rule",
        "icon": "spark",
        "prompt": (
            "Teach me: when a customer asks for a discount, say no discounts, "
            "but delivery is free."
        ),
    },
    {
        "id": "hello",
        "label": "Say hello",
        "icon": "spark",
        "prompt": "Hi Solizac! How are you?",
    },
    {
        "id": "fact",
        "label": "Ask a fact",
        "icon": "globe",
        "prompt": "Who is the president of Uganda?",
    },
]


# French scenario copy keeps the demo strip usable after switching language.
# The ids, icons and prompts stay aligned with SCENARIOS by id.
_SCENARIO_FR = {
    "messages": {
        "label": "Vérifier les messages",
        "prompt": "Vérifie mes messages non lus et dis-moi ce qui est urgent.",
    },
    "reply": {
        "label": "Répondre à Amina",
        "prompt": "Aide-moi à répondre à Amina au sujet de la veste en jean.",
    },
    "study": {
        "label": "Expliquer un devoir",
        "prompt": (
            "Explique-moi ce devoir : « Discute de l'impact de l'argent mobile "
            "sur les petits commerces en Ouganda. Donne au moins trois exemples "
            "et cite une source. »"
        ),
    },
    "plan": {
        "label": "Planifier ma soirée",
        "prompt": (
            "Rappelle-moi d'appeler Maman à 17h et ajoute une note pour acheter "
            "du lait."
        ),
    },
    "call": {"label": "Appeler Maman", "prompt": "Appelle Maman."},
    "whatsapp": {
        "label": "Préparer un message",
        "prompt": "Ouvre un brouillon de message pour Amina.",
    },
    "memory": {
        "label": "Mémoriser une préférence",
        "prompt": "Souviens-toi que je préfère les réponses polies.",
    },
    "teach": {
        "label": "Apprendre une règle",
        "prompt": (
            "Apprends-moi : quand un client demande une remise, dis qu'il n'y a "
            "pas de remise, mais que la livraison est gratuite."
        ),
    },
    "hello": {"label": "Dire bonjour", "prompt": "Bonjour Solizac ! Comment vas-tu ?"},
    "fact": {
        "label": "Poser une question factuelle",
        "prompt": "Qui est le président de l'Ouganda ?",
    },
}


# --------------------------------------------------------------------------
# Sessions and bootstrap
# --------------------------------------------------------------------------


def build_scenarios(
    session_id: str,
    language: str = "en",
    demo_mode: bool | None = None,
) -> list[dict[str, Any]]:
    """Scenario chips for the demo strip, derived from session context.

    Hosted accounts start clean, so the curated demo strip is only returned
    when demo mode is enabled or the preview guest workspace is active. A reply
    draft discovered inside the session's own history still gets promoted to
    the top. French sessions get French labels and prompts so tapping a chip
    sends a command the planner understands.
    """
    scenarios = []
    show_demo = config.DEMO_MODE if demo_mode is None else demo_mode
    if show_demo:
        for scenario in SCENARIOS:
            item = dict(scenario)
            if language == "fr":
                item.update(_SCENARIO_FR.get(scenario["id"], {}))
            scenarios.append(item)
    rows = db.fetchall(
        "SELECT * FROM chat_messages WHERE session_id = ? AND kind = 'answer' "
        "ORDER BY id DESC LIMIT 40",
        (session_id,),
    )
    for row in rows:
        meta = db.jload(row.get("meta_json"), {}) or {}
        if not meta.get("drafts"):
            continue
        preview = meta.get("message_preview") or {}
        contact = preview.get("from")
        if not contact:
            continue
        scenarios.insert(
            0,
            {
                "id": "reply_context",
                "label": (
                    f"Répondre à {contact}" if language == "fr" else f"Reply to {contact}"
                ),
                "icon": "send",
                "prompt": (
                    f"Aide-moi à rédiger une réponse à {contact}."
                    if language == "fr"
                    else f"Help me draft a reply to {contact}."
                ),
            },
        )
        break
    return scenarios


def ensure_session(
    session_id: str | None = None, language: str | None = None
) -> dict[str, Any]:
    """Return a session, preserving its language unless a new one is supplied."""
    requested = language if language in {"en", "sw", "lg", "fr"} else None
    if session_id:
        row = db.fetchone("SELECT * FROM sessions WHERE id = ?", (session_id,))
        if row:
            effective = requested or row.get("language") or "en"
            db.execute(
                "UPDATE sessions SET last_seen_at = ?, language = ? WHERE id = ?",
                (db.now_iso(), effective, session_id),
            )
            return {
                "id": row["id"],
                "created_at": row["created_at"],
                "language": effective,
            }
    effective = requested or "en"
    new_id = "sess_" + uuid.uuid4().hex[:10]
    now = db.now_iso()
    db.execute(
        "INSERT INTO sessions (id, created_at, last_seen_at, language) VALUES (?, ?, ?, ?)",
        (new_id, now, now, effective),
    )
    if config.SEED_DEMO:
        seed.seed_for_session(new_id)
    consent.audit(new_id, "session.started")
    return {"id": new_id, "created_at": now, "language": effective}


async def bootstrap(
    session_id: str | None = None,
    language: str | None = None,
    persona: dict[str, Any] | None = None,
    demo_mode: bool | None = None,
) -> dict[str, Any]:
    session = ensure_session(session_id, language)
    persona = persona or seed.PERSONA
    backend = await get_backend()
    active = public_describe(backend)
    return {
        "app": {
            "name": config.APP_NAME,
            "version": config.VERSION,
            "privacy": (
                "All messages, contacts and workspace actions are simulated in this "
                "app's database. Hosted Solizac services are used only when selected."
            ),
        },
        "session": session,
        "persona": persona,
        "backend": active,
        "languages": config.LANGUAGES,
        "attachments": {
            "enabled": True,
            "max_bytes": config.ATTACHMENT_MAX_BYTES,
            "max_bytes_label": f"{config.ATTACHMENT_MAX_BYTES // (1024 * 1024)} MB",
            "max_chars": config.ATTACHMENT_MAX_CHARS,
            "ttl_minutes": config.ATTACHMENT_TTL_MINUTES,
            "formats": list(config.ATTACHMENT_FORMATS),
        },
        "messages": _messages(session["id"]),
        "memories": list_memories(session["id"]),
        "device": device_state(session["id"], persona),
        "scenarios": build_scenarios(
            session["id"], session["language"], demo_mode=demo_mode
        ),
        "grants": consent.list_grants(session["id"]),
        "web": {
            "enabled": config.WEB_LOOKUP_ENABLED,
            "source": "Wikipedia",
            "note": (
                "Simple public-fact questions are answered from Wikipedia "
                "automatically and cited. Only the public question is sent; no "
                "personal data is ever sent. Device actions stay permissioned."
            ),
        },
    }


def _message_payload(row: dict[str, Any]) -> dict[str, Any]:
    meta = db.jload(row.get("meta_json"), {})
    if row.get("kind") == "permission" and meta.get("request_id"):
        request = consent.get_request(meta["request_id"])
        if request:
            meta["permission"] = consent.public_request(request)
    enriched = dict(meta)
    attachment = enriched.get("attachment")
    if isinstance(attachment, dict) and attachment.get("id"):
        fresh = attachments.get_any(row.get("session_id") or "", attachment["id"])
        if fresh:
            enriched["attachment"] = attachments.public(fresh)
    return {
        "id": row["id"],
        "role": row["role"],
        "content": row["content"],
        "kind": row.get("kind", "text"),
        "language": row.get("language"),
        "meta": meta,
        "created_at": row["created_at"],
    }


def _messages(session_id: str) -> list[dict[str, Any]]:
    rows = db.fetchall(
        "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY id", (session_id,)
    )
    return [_message_payload(row) for row in rows]


def _add_message(
    session_id: str,
    role: str,
    content: str,
    kind: str = "text",
    language: str = "en",
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    message_id = db.execute(
        "INSERT INTO chat_messages "
        "(session_id, role, content, language, kind, meta_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (session_id, role, content, language, kind, db.jdump(meta or {}), db.now_iso()),
    )
    row = db.fetchone("SELECT * FROM chat_messages WHERE id = ?", (message_id,))
    return _message_payload(row) if row else {}


def _history(session_id: str, limit: int = 10) -> list[dict[str, str]]:
    rows = db.fetchall(
        "SELECT role, content FROM chat_messages WHERE session_id = ? "
        "AND (role = 'user' OR kind = 'answer') ORDER BY id DESC LIMIT ?",
        (session_id, limit),
    )
    return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]


def _plan_context(session_id: str) -> dict[str, Any]:
    contacts = db.fetchall(
        "SELECT * FROM contacts WHERE session_id = ? ORDER BY name", (session_id,)
    )
    memories = [item["text"] for item in list_memories(session_id)]
    rows = db.fetchall(
        "SELECT role, content, kind, meta_json FROM chat_messages "
        "WHERE session_id = ? AND (role = 'user' OR kind = 'answer') "
        "ORDER BY id DESC LIMIT 8",
        (session_id,),
    )
    history = [
        {"role": row["role"], "content": row["content"]}
        for row in reversed(rows)
    ]
    last_fact: dict[str, Any] | None = None
    for row in rows:
        if row.get("kind") != "answer":
            continue
        meta = db.jload(row.get("meta_json"), {}) or {}
        sources = meta.get("sources") or []
        if not sources:
            continue
        last_fact = {
            "kind": meta.get("fact_kind") or "web_lookup",
            "query": meta.get("query") or sources[0].get("title") or "",
            "topic": meta.get("topic") or sources[0].get("title") or "",
            "source": sources[0],
        }
        break
    return {
        "contacts": contacts,
        "now": datetime.now().astimezone(),
        "memories": memories,
        "history": history,
        "last_fact": last_fact,
    }


def _permission_required(
    session_id: str, plan: Plan, language: str
) -> dict[str, Any]:
    """Create one scoped request for the whole task and show it in the chat."""
    scopes = registry.scopes_for(plan.calls)
    fallback_reason = (
        "J'ai besoin de votre permission pour faire cela."
        if language == "fr"
        else "I need your permission to do that."
    )
    reason = plan.reason or fallback_reason
    request = consent.create_request(
        session_id,
        plan.task_id,
        scopes,
        plan.to_dict(),
        reason,
    )
    message = _add_message(
        session_id,
        "assistant",
        reason,
        "permission",
        language,
        {"request_id": request["id"]},
    )
    return {
        "type": "permission_required",
        "session_id": session_id,
        "permission": consent.public_request(request),
        "message": message,
    }


AUTOMATIC_TOOLS = {"web.lookup", "calc.calculate"}


def _is_automatic(plan: Plan) -> bool:
    """Simple public-facts lookups and arithmetic need no permission card.

    Both are safe without consent: the public-facts path refuses personal
    questions before any lookup, and the calculator is a deterministic AST
    evaluation of an expression the user typed. Device actions still ask.
    """
    return (
        plan.kind in {"web_lookup", "calculate"}
        and len(plan.calls) == 1
        and plan.calls[0].tool in AUTOMATIC_TOOLS
    )


# --------------------------------------------------------------------------
# Chat flow
# --------------------------------------------------------------------------


async def save_attachment(
    session_id: str | None,
    filename: str,
    data: bytes,
    mime: str = "application/octet-stream",
    language: str = "en",
) -> dict[str, Any]:
    session = ensure_session(session_id, language)
    row = attachments.save(session["id"], filename, data, mime)
    return {
        "type": "attachment",
        "session_id": session["id"],
        "attachment": attachments.public(row),
        "ttl_minutes": config.ATTACHMENT_TTL_MINUTES,
    }


async def delete_attachment(
    session_id: str | None, attachment_id: str, language: str = "en"
) -> dict[str, Any]:
    session = ensure_session(session_id, language)
    result = attachments.delete(session["id"], attachment_id, reason="user")
    return {"type": "ok", "session_id": session["id"], "attachment": result}


async def handle_chat(
    session_id: str | None,
    text: str,
    language: str = "en",
    attachment_id: str | None = None,
    cloud_consent: bool = False,
) -> dict[str, Any]:
    session = ensure_session(session_id, language)
    text = (text or "").strip()
    backend = await get_backend()
    attachment: dict[str, Any] | None = None
    if attachment_id:
        attachment = attachments.get(session["id"], attachment_id)
        public = public_describe(backend)
        cloud = public["cloud"] and not public["fallback"]
        if cloud and not cloud_consent:
            # Analysis goes to the hosted teacher only after explicit consent.
            # The extracted text has already been handled locally, briefly.
            return {
                "type": "attachment_consent_required",
                "session_id": session["id"],
                "attachment": attachments.public(attachment),
                "consent": {
                    "provider": public["name"],
                    "provider_label": public["label"],
                    "scopes": [
                        {
                            "id": "attachment.analyze",
                            "label": "Document analysis",
                            "description": (
                                f"Read the extracted text of your document for an "
                                f"analysis with {public['label']}."
                            ),
                        }
                    ],
                    "reason": (
                        "Solizac Teacher runs on a hosted service. Your original "
                        "file is processed in memory and is not stored; only the "
                        "extracted text is uploaded and analysed."
                    ),
                },
            }
    if not text and not attachment:
        return {"type": "error", "error": "empty_message"}
    if not text and attachment:
        text = f"Analyse {attachment['name']} and give me the key points."

    _add_message(
        session["id"],
        "user",
        text,
        language=language,
        kind="attachment" if attachment else "text",
        meta={"attachment": attachments.public(attachment)} if attachment else None,
    )
    if attachment:
        return await _answer_attachment(
            session["id"], attachment, text, language, backend
        )

    plan = planner.plan(text, session["language"], _plan_context(session["id"]))

    if plan.clarification:
        reply = templates.clarification(plan.clarification, session["language"])
        message = _add_message(session["id"], "assistant", reply, "answer", session["language"])
        return _answer(session["id"], message, reply)

    if plan.kind == "memory_write":
        reply = save_memory(plan.meta.get("memory", ""), session["id"])
        message = _add_message(
            session["id"],
            "assistant",
            reply,
            "answer",
            session["language"],
            {"ui": [{"type": "memory_refresh"}]},
        )
        return _answer(
            session["id"], message, reply, ui=[{"type": "memory_refresh"}]
        )

    if plan.kind == "memory_forget":
        reply, deleted = forget_memory(plan.meta.get("query", ""), session["id"])
        ui = [{"type": "memory_refresh"}] if deleted else []
        message = _add_message(
            session["id"], "assistant", reply, "answer", session["language"], {"ui": ui}
        )
        return _answer(session["id"], message, reply, ui=ui)

    if plan.kind == "lesson_write":
        reply = save_lesson(
            plan.meta.get("trigger", ""),
            plan.meta.get("response", ""),
            session["id"],
        )
        ui = [{"type": "memory_refresh"}]
        message = _add_message(
            session["id"],
            "assistant",
            reply,
            "answer",
            session["language"],
            {"ui": ui},
        )
        return _answer(session["id"], message, reply, ui=ui)

    if _is_automatic(plan):
        # Simple public facts and arithmetic run without a permission card, but
        # they still go through the tool layer (and its audit trail).
        return await _execute_and_reply(session["id"], plan, session["language"])

    scopes = registry.scopes_for(plan.calls)
    missing = consent.missing_scopes(session["id"], scopes, plan.task_id)
    if missing:
        return _permission_required(session["id"], plan, session["language"])

    return await _execute_and_reply(session["id"], plan, session["language"])


async def _execute_and_reply(
    session_id: str, plan: Plan, language: str
) -> dict[str, Any]:
    # Re-check the full plan before the first action. This prevents a partial
    # multi-action run if a grant disappeared between planning and execution.
    missing = consent.missing_scopes(
        session_id, registry.scopes_for(plan.calls), plan.task_id
    )
    if missing and not _is_automatic(plan):
        return _permission_required(session_id, plan, language)

    automatic = _is_automatic(plan)
    results = [
        registry.execute(call, session_id, plan.task_id, automatic=automatic)
        for call in plan.calls
    ]

    consent.consume_task_grants(session_id, plan.task_id)
    memories = [item["text"] for item in list_memories(session_id)]
    backend = await get_backend()
    composed = await compose.compose(
        plan,
        results,
        language,
        backend,
        memories,
        _history(session_id),
    )
    reply = composed.text or "Done."
    meta = {
        "drafts": composed.drafts,
        "ui": composed.ui,
        "message_preview": composed.message_preview,
        "sources": composed.sources or [],
    }
    if plan.kind == "web_lookup":
        meta["query"] = plan.meta.get("query")
        meta["topic"] = plan.meta.get("topic")
        meta["fact_kind"] = plan.meta.get("fact_kind")
        meta["follow_up"] = bool(plan.meta.get("follow_up"))
        meta["follow_up_kind"] = plan.meta.get("follow_up_kind") or ""
    message = _add_message(
        session_id, "assistant", reply, "answer", language, meta
    )
    return _answer(
        session_id,
        message,
        reply,
        drafts=composed.drafts,
        ui=composed.ui,
        message_preview=composed.message_preview,
        sources=composed.sources,
    )


async def _answer_attachment(
    session_id: str,
    attachment: dict[str, Any],
    request: str,
    language: str,
    backend: Any,
) -> dict[str, Any]:
    if attachment.get("kind") == "image":
        composed = await compose.compose_image(backend, attachment, request, language)
    elif attachment.get("kind") == "audio":
        composed = await compose.compose_audio(backend, attachment, request, language)
    else:
        composed = await compose.compose_attachment(backend, attachment, request, language)
    # Record the engine that actually answered, not the one that was merely
    # selected. A local fallback must never be audited as a cloud reading.
    provider = composed.engine or "local"
    cloud = bool(getattr(backend, "cloud", False)) and provider == getattr(
        backend, "label", ""
    )
    updated = attachments.mark_analyzed(session_id, attachment["id"], provider)
    consent.audit(
        session_id,
        "attachment.analyzed",
        scope="attachment.local",
        target="document",
        detail={
            "format": attachment["extension"].lstrip("."),
            "chars": attachment["chars"],
            "provider": provider,
            "cloud": cloud,
        },
    )
    message = _add_message(
        session_id,
        "assistant",
        composed.text,
        "answer",
        language,
        {"attachment": attachments.public(updated)},
    )
    return _answer(
        session_id,
        message,
        composed.text,
        image_b64=composed.image_b64,
        image_mime=composed.image_mime,
    )


def _answer(
    session_id: str,
    message: dict[str, Any],
    reply: str,
    drafts: list[dict[str, str]] | None = None,
    ui: list[dict[str, Any]] | None = None,
    message_preview: dict[str, Any] | None = None,
    sources: list[dict[str, Any]] | None = None,
    image_b64: str = "",
    image_mime: str = "image/png",
) -> dict[str, Any]:
    return {
        "type": "answer",
        "session_id": session_id,
        "message": message,
        "reply": reply,
        "drafts": drafts,
        "ui": ui or [],
        "message_preview": message_preview,
        "sources": sources or [],
        "image_b64": image_b64,
        "image_mime": image_mime,
    }


async def decide_permission(
    session_id: str | None, request_id: str, decision: str
) -> dict[str, Any]:
    session = ensure_session(session_id)
    request = consent.get_request(request_id)
    if not request:
        raise ValueError("Permission request not found.")
    if request["session_id"] != session["id"]:
        raise ValueError("That permission request belongs to another session.")

    result = consent.decide_request(request_id, decision)
    decided = result["request"]
    if decided["status"] == "denied":
        reply = templates.denial(session["language"])
        message = _add_message(
            session["id"], "assistant", reply, "answer", session["language"]
        )
        return _answer(session["id"], message, reply)

    plan = Plan.from_dict(decided["plan"])
    plan.language = session["language"]
    return await _execute_and_reply(session["id"], plan, session["language"])


async def handle_action(
    session_id: str | None, action: str, args: dict[str, Any], language: str = "en"
) -> dict[str, Any]:
    session = ensure_session(session_id, language)
    if action not in {"messages.send"}:
        raise ValueError("Unsupported action.")

    preview = {
        "to": args.get("name", "the recipient"),
        "body": args.get("body", ""),
    }
    call = ToolCall(action, args)
    plan = Plan(
        kind="send_message",
        text=args.get("body", ""),
        language=session["language"],
        calls=[call],
        meta={"preview": preview},
        reason=f"You asked me to send a message to {sentence_name(preview['to'])}.",
    )
    scopes = registry.scopes_for(plan.calls)
    missing = consent.missing_scopes(session["id"], scopes, plan.task_id)
    if missing:
        return _permission_required(session["id"], plan, session["language"])
    return await _execute_and_reply(session["id"], plan, session["language"])


# --------------------------------------------------------------------------
# Memory
# --------------------------------------------------------------------------


def list_memories(session_id: str | None) -> list[dict[str, Any]]:
    if session_id:
        rows = db.fetchall(
            "SELECT * FROM memories WHERE session_id = ? ORDER BY id",
            (session_id,),
        )
    else:
        rows = db.fetchall(
            "SELECT * FROM memories WHERE session_id IS NULL ORDER BY id"
        )
    return [
        {
            "id": row["id"],
            "text": row["text"],
            "source": row["source"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def save_memory(text: str, session_id: str | None = None) -> str:
    text = (text or "").strip()
    if not text:
        return "I didn't catch what to remember."
    db.execute(
        "INSERT INTO memories (session_id, text, source, created_at) "
        "VALUES (?, ?, 'user', ?)",
        (session_id, text, db.now_iso()),
    )
    consent.audit(session_id, "memory.saved", detail={"chars": len(text)})
    language = _session_language(session_id)
    return templates.memory_saved(text, language)


def save_lesson(
    trigger: str, response: str, session_id: str | None = None
) -> str:
    """Store a taught rule as a lesson memory.

    The row is deliberately in the same table as memories: the user can see it
    and delete it from Trust Center, and the chat/draft prompts already read
    memories. The ``[Rule]`` prefix makes it identifiable without a schema
    migration.
    """
    trigger = (trigger or "").strip()
    response = (response or "").strip().strip(" .,:;-")
    if not response:
        return "I didn't catch the rule. Try: teach me: when a customer asks for a discount, say no discounts."
    if trigger and trigger != "general":
        text = f"[Rule] When {trigger}: {response}"
    else:
        trigger = "general"
        text = f"[Rule] {response}"
    db.execute(
        "INSERT INTO memories (session_id, text, source, created_at) "
        "VALUES (?, ?, 'lesson', ?)",
        (session_id, text, db.now_iso()),
    )
    consent.audit(
        session_id,
        "lesson.saved",
        detail={"trigger": trigger[:80], "chars": len(response)},
    )
    language = _session_language(session_id)
    return templates.lesson_saved(trigger, response, language)


def forget_memory(query: str, session_id: str | None = None) -> tuple[str, int]:
    query = (query or "").strip()
    language = _session_language(session_id)
    if not query:
        return templates.memory_forgotten(query, 0, language), 0
    scope = "session_id = ?" if session_id else "session_id IS NULL"
    scope_params: tuple[Any, ...] = (session_id,) if session_id else ()
    rows = db.fetchall(
        f"SELECT id FROM memories WHERE {scope} AND LOWER(text) LIKE ?",
        (*scope_params, f"%{query.lower()}%"),
    )
    if not rows:
        words = sorted(
            [word.strip(".,!?") for word in query.split() if len(word) > 3],
            key=len,
            reverse=True,
        )
        if words:
            rows = db.fetchall(
                f"SELECT id FROM memories WHERE {scope} AND LOWER(text) LIKE ?",
                (*scope_params, f"%{words[0].lower()}%"),
            )
    for row in rows:
        db.execute("DELETE FROM memories WHERE id = ?", (row["id"],))
    if rows:
        consent.audit(
            session_id, "memory.deleted", detail={"count": len(rows), "reason": "user_forget"}
        )
    return templates.memory_forgotten(query, len(rows), language), len(rows)


def delete_memory(memory_id: int, session_id: str | None = None) -> bool:
    row = db.fetchone("SELECT * FROM memories WHERE id = ?", (memory_id,))
    if not row:
        return False
    if session_id and row.get("session_id") != session_id:
        return False
    if not session_id and row.get("session_id") is not None:
        return False
    db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
    event = "lesson.deleted" if row.get("source") == "lesson" else "memory.deleted"
    consent.audit(session_id, event, detail={"count": 1, "reason": "panel"})
    return True


def _session_language(session_id: str | None) -> str:
    if not session_id:
        return "en"
    row = db.fetchone("SELECT language FROM sessions WHERE id = ?", (session_id,))
    return (row or {}).get("language") or "en"


# --------------------------------------------------------------------------
# Device state, audit, permissions
# --------------------------------------------------------------------------


def device_state(
    session_id: str, persona: dict[str, Any] | None = None
) -> dict[str, Any]:
    inbox = db.fetchall(
        "SELECT * FROM inbox WHERE session_id = ? ORDER BY received_at DESC",
        (session_id,),
    )
    unread = sum(1 for row in inbox if row["unread"])
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    return {
        "persona": persona or seed.PERSONA,
        "inbox": inbox,
        "unread_count": unread,
        "notes": db.fetchall(
            "SELECT * FROM notes WHERE session_id = ? ORDER BY id DESC", (session_id,)
        ),
        "alarms": db.fetchall(
            "SELECT * FROM alarms WHERE session_id = ? ORDER BY time", (session_id,)
        ),
        "events": db.fetchall(
            "SELECT * FROM events WHERE session_id = ? AND start_at >= ? "
            "ORDER BY start_at LIMIT 20",
            (session_id, now),
        ),
        "contacts": db.fetchall(
            "SELECT * FROM contacts WHERE session_id = ? ORDER BY name", (session_id,)
        ),
        "calls": db.fetchall(
            "SELECT * FROM calls WHERE session_id = ? ORDER BY id DESC LIMIT 10",
            (session_id,),
        ),
        "outbox": db.fetchall(
            "SELECT * FROM outbox WHERE session_id = ? ORDER BY id DESC LIMIT 10",
            (session_id,),
        ),
    }


def audit_list(session_id: str | None, limit: int = 80) -> list[dict[str, Any]]:
    return consent.recent_audit(session_id, limit)


def grants_list(session_id: str) -> list[dict[str, Any]]:
    return consent.list_grants(session_id)


def revoke_grant(session_id: str, grant_id: str) -> bool:
    return consent.revoke_grant(grant_id, session_id)


def permission_status(session_id: str, request_id: str) -> dict[str, Any]:
    request = consent.get_request(request_id)
    if not request or request["session_id"] != session_id:
        raise ValueError("Permission request not found.")
    return consent.public_request(request) or {}


def reset_demo(session_id: str, seed_demo: bool | None = None) -> None:
    db.reset(session_id, seed_demo=seed_demo)
