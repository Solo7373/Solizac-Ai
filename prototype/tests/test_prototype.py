"""End-to-end tests for the Solizac prototype.

The tests use a throwaway SQLite file per test. They never touch the demo
database in ``prototype/data`` or any real device data.

Run with:

    D:\\AI\\venv\\Scripts\\python.exe -m unittest discover -s prototype/tests -v
"""
from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest
import wave
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import httpx

os.environ.setdefault("SOLIZAC_BACKEND", "demo")

from fastapi.testclient import TestClient

from prototype import (
    account,
    attachments,
    auth,
    backup,
    compose,
    config,
    consent,
    db,
    llm,
    orchestrator,
    planner,
    templates,
    verification,
)
from prototype.app import create_app
from prototype.planner import ToolCall
from prototype.tools import registry, web


class PrototypeCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "solizac-test.db"
        db.configure(self.db_path)
        db.init()
        self.session_id = orchestrator.ensure_session(None, "en")["id"]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    async def ask(self, text: str, language: str = "en") -> dict:
        return await orchestrator.handle_chat(self.session_id, text, language)

    async def decide(self, response: dict, decision: str = "once") -> dict:
        return await orchestrator.decide_permission(
            self.session_id, response["permission"]["id"], decision
        )

    def audit_events(self) -> list[dict]:
        return orchestrator.audit_list(self.session_id, 200)

    def audit_json(self) -> str:
        return json.dumps(self.audit_events(), ensure_ascii=False)


class ConsentFlowTests(PrototypeCase):
    async def test_denial_never_reads_messages(self) -> None:
        response = await self.ask("Check my unread messages.")
        self.assertEqual(response["type"], "permission_required")
        self.assertEqual(
            [scope["id"] for scope in response["permission"]["scopes"]],
            ["messages.read"],
        )

        denied = await self.decide(response, "deny")
        self.assertEqual(denied["type"], "answer")
        self.assertIn("won't access", denied["reply"])

        events = [event["event"] for event in self.audit_events()]
        self.assertIn("permission.requested", events)
        self.assertIn("permission.denied", events)
        self.assertNotIn("tool.completed", events)
        self.assertEqual(orchestrator.grants_list(self.session_id), [])

        # A denial is not remembered as consent.
        again = await self.ask("Check my unread messages again.")
        self.assertEqual(again["type"], "permission_required")

    async def test_once_grant_is_consumed_after_one_task(self) -> None:
        response = await self.ask("Check my unread messages.")
        approved = await self.decide(response, "once")

        self.assertEqual(approved["type"], "answer")
        self.assertIn("3 unread messages", approved["reply"])
        self.assertEqual(orchestrator.grants_list(self.session_id), [])

        completed = [
            event
            for event in self.audit_events()
            if event["event"] == "tool.completed"
        ]
        self.assertTrue(completed)
        self.assertEqual(completed[0]["scope"], "messages.read")

        again = await self.ask("Check my unread messages.")
        self.assertEqual(again["type"], "permission_required")

    async def test_session_grant_is_revocable(self) -> None:
        response = await self.ask("Check my unread messages.")
        await self.decide(response, "session")

        grants = orchestrator.grants_list(self.session_id)
        self.assertEqual(len(grants), 1)
        self.assertEqual(grants[0]["scope"], "messages.read")
        self.assertEqual(grants[0]["mode"], "session")

        allowed = await self.ask("Check my unread messages after the grant.")
        self.assertEqual(allowed["type"], "answer")

        self.assertTrue(orchestrator.revoke_grant(self.session_id, grants[0]["id"]))
        revoked = await self.ask("Check my unread messages after revoking.")
        self.assertEqual(revoked["type"], "permission_required")

        events = [event["event"] for event in self.audit_events()]
        self.assertIn("permission.revoked", events)

    async def test_multi_action_needs_one_scoped_consent(self) -> None:
        response = await self.ask(
            "Remind me to call Mama at 5pm and add a note to buy milk."
        )
        self.assertEqual(response["type"], "permission_required")
        self.assertEqual(
            {scope["id"] for scope in response["permission"]["scopes"]},
            {"calendar.write", "notes.write"},
        )

        approved = await self.decide(response, "once")
        self.assertEqual(approved["type"], "answer")
        self.assertIn("Reminder set", approved["reply"])
        self.assertIn("Note added", approved["reply"])

        device = orchestrator.device_state(self.session_id)
        self.assertIn("Buy milk", [note["title"] for note in device["notes"]])
        self.assertIn("Call Mama", [event["title"] for event in device["events"]])
        self.assertEqual(orchestrator.grants_list(self.session_id), [])

        completed = [
            event
            for event in self.audit_events()
            if event["event"] == "tool.completed"
        ]
        self.assertEqual(
            {event["scope"] for event in completed},
            {"calendar.write", "notes.write"},
        )

    async def test_direct_tool_call_without_grant_is_blocked(self) -> None:
        with self.assertRaises(consent.PermissionDenied):
            registry.execute(
                ToolCall("messages.list", {"unread_only": True}),
                self.session_id,
                "task_without_consent",
            )

        events = [event["event"] for event in self.audit_events()]
        self.assertIn("tool.denied", events)
        self.assertNotIn("tool.completed", events)


class ActionTests(PrototypeCase):
    async def test_sending_a_message_needs_consent_and_hides_body_from_audit(self) -> None:
        unique_body = "Meet me at the shop at 4pm — code TANGERINE-42."
        before = len(orchestrator.device_state(self.session_id)["outbox"])

        response = await orchestrator.handle_action(
            self.session_id,
            "messages.send",
            {"name": "Amina K.", "body": unique_body, "channel": "sms"},
        )
        self.assertEqual(response["type"], "permission_required")
        self.assertEqual(
            [scope["id"] for scope in response["permission"]["scopes"]],
            ["messages.send"],
        )
        self.assertEqual(len(orchestrator.device_state(self.session_id)["outbox"]), before)

        approved = await self.decide(response, "once")
        self.assertEqual(approved["type"], "answer")
        self.assertIn("Sent to Amina K.", approved["reply"])

        outbox = orchestrator.device_state(self.session_id)["outbox"]
        self.assertEqual(len(outbox), before + 1)
        self.assertEqual(outbox[0]["body"], unique_body)
        self.assertNotIn(unique_body, self.audit_json())

    async def test_call_and_message_draft_return_ui_actions(self) -> None:
        call = await self.ask("Call Mama.")
        self.assertEqual(call["type"], "permission_required")
        called = await self.decide(call, "once")
        self.assertEqual(called["type"], "answer")
        self.assertEqual(called["ui"][0]["type"], "call")
        self.assertEqual(orchestrator.device_state(self.session_id)["calls"][0]["name"], "Mama")

        # The UI now calls this a message draft. The internal action type stays
        # "whatsapp" so the existing stored consent/scopes contract is stable.
        draft = await self.ask("Open a message draft for Amina.")
        self.assertEqual(draft["type"], "permission_required")
        opened = await self.decide(draft, "once")
        self.assertEqual(opened["type"], "answer")
        self.assertEqual(opened["ui"][0]["type"], "whatsapp")
        self.assertEqual(opened["ui"][0]["name"], "Amina K.")

    async def test_memory_can_be_written_and_deleted(self) -> None:
        response = await self.ask(
            "Remember that I prefer cold calls in the afternoon."
        )
        self.assertEqual(response["type"], "answer")
        self.assertIn("I'll remember", response["reply"])

        memories = orchestrator.list_memories(self.session_id)
        saved = [item for item in memories if "cold calls" in item["text"]]
        self.assertEqual(len(saved), 1)

        self.assertTrue(orchestrator.delete_memory(saved[0]["id"], self.session_id))
        remaining = orchestrator.list_memories(self.session_id)
        self.assertFalse(any("cold calls" in item["text"] for item in remaining))

        events = [event["event"] for event in self.audit_events()]
        self.assertIn("memory.saved", events)
        self.assertIn("memory.deleted", events)

    async def test_taught_rule_is_stored_and_applied_to_drafts(self) -> None:
        taught = await self.ask(
            "Teach me: when a customer asks for a discount, say no discounts, "
            "but delivery is free."
        )
        self.assertEqual(taught["type"], "answer")
        self.assertIn("Learned", taught["reply"])

        rules = [
            item
            for item in orchestrator.list_memories(self.session_id)
            if item["source"] == "lesson"
        ]
        self.assertEqual(len(rules), 1)
        self.assertIn("discount", rules[0]["text"].lower())

        reply = await self.ask(
            'Help me reply to this message: "Do you offer a discount on the '
            'denim jacket?"'
        )
        self.assertEqual(reply["type"], "answer")
        joined = " ".join(draft["text"] for draft in reply["drafts"]).lower()
        self.assertIn("no discounts", joined)
        self.assertIn("delivery", joined)

        learned = await self.ask("What have you learned?")
        self.assertIn("discount", learned["reply"].lower())
        self.assertIn("delivery", learned["reply"].lower())

        events = [event["event"] for event in self.audit_events()]
        self.assertIn("lesson.saved", events)

        self.assertTrue(orchestrator.delete_memory(rules[0]["id"], self.session_id))
        events = [event["event"] for event in self.audit_events()]
        self.assertIn("lesson.deleted", events)

    async def test_taught_rule_keeps_the_pronoun_capitalised(self) -> None:
        await self.ask(
            "Teach me: when a customer asks for a discount, say I don't offer discounts."
        )
        reply = await self.ask(
            'Help me reply to this message: "Any discount on this jacket?"'
        )
        self.assertEqual(reply["type"], "answer")
        self.assertIn("I don't offer discounts", reply["drafts"][0]["text"])
        self.assertNotIn("i don't offer discounts", reply["drafts"][0]["text"])

    async def test_draft_language_override_is_honoured(self) -> None:
        response = await self.ask(
            "Help me reply to Amina in Luganda about the denim jacket."
        )
        self.assertEqual(response["type"], "permission_required")
        approved = await self.decide(response, "once")

        self.assertEqual(approved["type"], "answer")
        self.assertIn("Wano waliwo", approved["reply"])
        self.assertEqual(len(approved["drafts"]), 3)
        joined = " ".join(draft["text"] for draft in approved["drafts"]).lower()
        self.assertIn("jaketi", joined)
        self.assertIn("denim", joined)
        self.assertEqual(approved["message_preview"]["from"], "Amina K.")


class WebFactTests(PrototypeCase):
    async def test_web_fact_lookup_is_automatic_and_cited(self) -> None:
        payload = {
            "ok": True,
            "kind": "president",
            "query": "President of Uganda",
            "topic": "Uganda",
            "answer": (
                "The current president of Uganda is Yoweri Museveni, in office since "
                "29 January 1986."
            ),
            "sources": [
                {
                    "title": "President of Uganda",
                    "url": "https://en.wikipedia.org/wiki/President_of_Uganda",
                    "site": "Wikipedia",
                }
            ],
            "fetched_at": "2026-12-02T09:30:00+03:00",
            "cached": False,
        }
        with mock.patch("prototype.tools.web.lookup", return_value=payload) as mock_lookup:
            response = await self.ask("Who is the president of Uganda?")
        self.assertEqual(response["type"], "answer")
        mock_lookup.assert_called_once()
        self.assertIn("Yoweri Museveni", response["reply"])
        self.assertIn("Source: Wikipedia", response["reply"])
        self.assertEqual(response["sources"][0]["title"], "President of Uganda")
        events = [event["event"] for event in self.audit_events()]
        self.assertIn("tool.completed", events)

    async def test_follow_up_answers_from_previous_fact(self) -> None:
        payload = {
            "ok": True,
            "kind": "president",
            "query": "President of Uganda",
            "topic": "Uganda",
            "answer": (
                "The current president of Uganda is Yoweri Museveni. "
                "In office since 29 January 1986."
            ),
            "sources": [
                {
                    "title": "President of Uganda",
                    "url": "https://en.wikipedia.org/wiki/President_of_Uganda",
                    "site": "Wikipedia",
                }
            ],
            "fetched_at": "2026-12-03T11:00:00+03:00",
            "cached": False,
        }
        with mock.patch("prototype.tools.web.lookup", return_value=payload):
            first = await self.ask("Who is the president of Uganda?")
            self.assertEqual(first["type"], "answer")
            follow_up = await self.ask("When did he get into power?")
        self.assertEqual(follow_up["type"], "answer")
        self.assertIn("got into power on 29 January 1986", follow_up["reply"])
        self.assertIn("Source: Wikipedia", follow_up["reply"])
        self.assertTrue(follow_up["message"]["meta"].get("follow_up"))

    async def test_web_fact_failure_fails_closed_without_guessing(self) -> None:
        with mock.patch(
            "prototype.tools.web.lookup",
            side_effect=web.WebLookupError("unreachable", "no network"),
        ):
            failed = await self.ask("What is KFC in full?")
        self.assertEqual(failed["type"], "answer")
        self.assertIn("couldn't", failed["reply"].lower())
        self.assertIn("guess", failed["reply"].lower())
        self.assertEqual(failed["sources"], [])

    async def test_personal_fact_question_never_touches_the_internet(self) -> None:
        with mock.patch("prototype.tools.web.lookup") as mock_lookup:
            response = await self.ask("Who is the president of my country?")
        self.assertEqual(response["type"], "permission_required")
        self.assertEqual(
            [scope["id"] for scope in response["permission"]["scopes"]],
            ["contacts.read"],
        )
        mock_lookup.assert_not_called()




    async def test_age_question_is_automatic_and_cited(self) -> None:
        payload = {
            "ok": True,
            "kind": "age",
            "query": "President of Uganda",
            "topic": "Yoweri Museveni",
            "person": "Yoweri Museveni",
            "birth_date": "1944-09-15",
            "age": 82,
            "answer": "Yoweri Museveni is 82 years old (born 15 September 1944).",
            "sources": [
                {
                    "title": "Yoweri Museveni",
                    "url": "https://en.wikipedia.org/wiki/Yoweri_Museveni",
                    "site": "Wikipedia",
                }
            ],
            "fetched_at": "2026-12-03T11:30:00+03:00",
            "cached": False,
        }
        with mock.patch("prototype.tools.web.lookup", return_value=payload) as mock_lookup:
            response = await self.ask("How old is the president of Uganda?")
        self.assertEqual(response["type"], "answer")
        mock_lookup.assert_called_once()
        self.assertEqual(mock_lookup.call_args.args, ("President of Uganda", "age"))
        self.assertIn("82 years old", response["reply"])
        self.assertIn("15 September 1944", response["reply"])
        self.assertIn("Source: Wikipedia", response["reply"])
        self.assertEqual(response["sources"][0]["title"], "Yoweri Museveni")

    async def test_age_follow_up_uses_previous_president_fact(self) -> None:
        president = {
            "ok": True,
            "kind": "president",
            "query": "President of Uganda",
            "topic": "Uganda",
            "answer": (
                "The current president of Uganda is Yoweri Museveni. "
                "In office since 29 January 1986."
            ),
            "sources": [
                {
                    "title": "President of Uganda",
                    "url": "https://en.wikipedia.org/wiki/President_of_Uganda",
                    "site": "Wikipedia",
                }
            ],
            "fetched_at": "2026-12-03T11:00:00+03:00",
            "cached": False,
        }
        age = {
            "ok": True,
            "kind": "age",
            "query": "President of Uganda",
            "topic": "Yoweri Museveni",
            "person": "Yoweri Museveni",
            "birth_date": "1944-09-15",
            "age": 82,
            "answer": "Yoweri Museveni is 82 years old (born 15 September 1944).",
            "sources": [
                {
                    "title": "Yoweri Museveni",
                    "url": "https://en.wikipedia.org/wiki/Yoweri_Museveni",
                    "site": "Wikipedia",
                }
            ],
            "fetched_at": "2026-12-03T11:30:00+03:00",
            "cached": False,
        }
        with mock.patch(
            "prototype.tools.web.lookup", side_effect=[president, age]
        ) as mock_lookup:
            first = await self.ask("Who is the president of Uganda?")
            self.assertEqual(first["type"], "answer")
            follow_up = await self.ask("How old is he?")
        self.assertEqual(follow_up["type"], "answer")
        self.assertEqual(mock_lookup.call_args.args, ("President of Uganda", "age"))
        self.assertIn("82 years old", follow_up["reply"])
        self.assertIn("Source: Wikipedia", follow_up["reply"])
        self.assertTrue(follow_up["message"]["meta"].get("follow_up"))
        self.assertEqual(follow_up["message"]["meta"].get("follow_up_kind"), "age")

    async def test_generic_public_question_is_automatic_and_cited(self) -> None:
        payload = {
            "ok": True,
            "kind": "general",
            "query": "Why is the sky blue?",
            "topic": "Diffuse sky radiation",
            "answer": (
                "Diffuse sky radiation is solar radiation reaching the Earth's "
                "surface after being scattered by the atmosphere."
            ),
            "sources": [
                {
                    "title": "Diffuse sky radiation",
                    "url": "https://en.wikipedia.org/wiki/Diffuse_sky_radiation",
                    "site": "Wikipedia",
                }
            ],
            "fetched_at": "2026-12-03T11:30:00+03:00",
            "cached": False,
        }
        with mock.patch("prototype.tools.web.lookup", return_value=payload) as mock_lookup:
            response = await self.ask("Why is the sky blue?")
        self.assertEqual(response["type"], "answer")
        self.assertEqual(
            mock_lookup.call_args.args, ("Why is the sky blue", "general")
        )
        self.assertIn("Diffuse sky radiation", response["reply"])
        self.assertIn("Source: Wikipedia", response["reply"])

    async def test_personal_generic_question_never_touches_the_internet(self) -> None:
        with mock.patch("prototype.tools.web.lookup") as mock_lookup:
            response = await self.ask("What is my name?")
        self.assertEqual(response["type"], "answer")
        mock_lookup.assert_not_called()
        self.assertNotIn("small local prototype", response["reply"].lower())


class WebParsingTests(PrototypeCase):
    def test_birth_date_formats(self) -> None:
        samples = {
            "15 September 1944": date(1944, 9, 15),
            "{{birth date|1944|9|15|df=y}}": date(1944, 9, 15),
            "{{birth date and age|1944|09|15}}": date(1944, 9, 15),
            "September 15, 1944": date(1944, 9, 15),
            "1944-09-15": date(1944, 9, 15),
        }
        for value, expected in samples.items():
            with self.subTest(value=value):
                self.assertEqual(web._parse_birth_date(value), expected)

    def test_age_changes_on_birthday(self) -> None:
        birth = date(1944, 9, 15)
        self.assertEqual(web._age_on(birth, date(2026, 9, 14)), 81)
        self.assertEqual(web._age_on(birth, date(2026, 9, 15)), 82)

    def test_age_lookup_resolves_president_and_birth_date(self) -> None:
        pages = [
            {
                "title": "President of Uganda",
                "fullurl": "https://en.wikipedia.org/wiki/President_of_Uganda",
                "extract": "The president of Uganda is the head of state.",
                "ns": 0,
                "index": 1,
            }
        ]
        wikitexts = {
            "President of Uganda": (
                "| incumbent = [[Yoweri Museveni]]\n"
                "| incumbent_since = 29 January 1986"
            ),
            "Yoweri Museveni": "| birth_date = 15 September 1944",
        }
        with mock.patch(
            "prototype.tools.web._search_public", return_value=pages
        ), mock.patch(
            "prototype.tools.web._fetch_wikitext",
            side_effect=lambda title: wikitexts.get(title, ""),
        ):
            payload = web.lookup("President of Uganda", "age")
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["kind"], "age")
        self.assertEqual(payload["person"], "Yoweri Museveni")
        self.assertEqual(payload["birth_date"], "1944-09-15")
        self.assertIn(
            f"{web._age_on(date(1944, 9, 15))} years old", payload["answer"]
        )
        self.assertIn("15 September 1944", payload["answer"])
        self.assertEqual(payload["sources"][0]["title"], "Yoweri Museveni")

    def test_age_lookup_without_birth_date_fails_closed(self) -> None:
        pages = [
            {
                "title": "Yoweri Museveni",
                "fullurl": "https://en.wikipedia.org/wiki/Yoweri_Museveni",
                "extract": "Yoweri Museveni is a Ugandan politician.",
                "ns": 0,
                "index": 1,
            }
        ]
        with mock.patch(
            "prototype.tools.web._search_public", return_value=pages
        ), mock.patch(
            "prototype.tools.web._fetch_wikitext",
            return_value="| office = President of Uganda",
        ):
            with self.assertRaises(web.WebLookupError) as caught:
                web.lookup("Yoweri Museveni", "age")
        self.assertEqual(caught.exception.code, "not_found")


class BackendTests(PrototypeCase):
    def test_gemini_backend_without_key_is_not_available(self) -> None:
        backend = llm.GeminiBackend(api_key="", model="gemini-3.8-flash")
        self.assertEqual(backend.name, "gemini")
        self.assertEqual(backend.model, "gemini-3.8-flash")
        self.assertFalse(asyncio.run(backend.available()))
        with self.assertRaises(llm.LLMError):
            asyncio.run(
                backend.complete(
                    "You are Solizac.",
                    "Hi.",
                    max_tokens=100,
                    temperature=0.5,
                )
            )

    async def test_gemini_backend_disables_thinking_for_short_replies(self) -> None:
        captured: dict = {}

        class FakeResponse:
            status_code = 200
            text = ""

            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict:
                return {
                    "candidates": [{"content": {"parts": [{"text": "Fine."}]}}]
                }

        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *exc) -> bool:
                return False

            async def post(self, url, **kwargs) -> FakeResponse:
                captured["payload"] = kwargs["json"]
                return FakeResponse()

        with mock.patch("prototype.llm.httpx.AsyncClient", FakeClient):
            backend = llm.GeminiBackend(
                api_key="test-key",
                model="gemini-3.5-flash",
                url="https://example.test",
            )
            reply = await backend.complete("You are Solizac.", "Hi.", max_tokens=64)

        self.assertEqual(reply, "Fine.")
        generation = captured["payload"]["generationConfig"]
        self.assertEqual(generation["thinkingConfig"], {"thinkingBudget": 0})

    async def test_gemini_teacher_retries_and_falls_back_to_next_model(self) -> None:
        calls: list[str] = []

        class FakeResponse:
            status_code = 200
            text = ""

            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict:
                return {"candidates": [{"content": {"parts": [{"text": "Fine."}]}}]}

        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *exc) -> bool:
                return False

            async def post(self, url, **kwargs) -> FakeResponse:
                model = url.rsplit("/models/", 1)[1].split(":", 1)[0]
                calls.append(model)
                if model == "gemini-flash-latest":
                    return FakeResponse()
                raise RuntimeError("teacher unavailable")

        with mock.patch("prototype.llm.httpx.AsyncClient", FakeClient), mock.patch.object(
            llm, "TEACHER_BACKOFF_SECONDS", 0.01
        ):
            backend = llm.GeminiBackend(
                api_key="test-key",
                model="gemini-2.5-flash",
                url="https://example.test",
            )
            reply = await backend.complete("You are Solizac.", "Hi.", max_tokens=64)

        self.assertEqual(reply, "Fine.")
        self.assertTrue(
            any(model == "gemini-flash-latest" for model in calls),
            f"expected a teacher model fallback, got calls={calls}",
        )

    async def test_gemini_rotates_keys_and_keeps_key_out_of_url(self) -> None:
        llm.reset_gemini_state()
        calls: list[tuple[str, bool]] = []

        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *exc) -> bool:
                return False

            async def post(self, url, **kwargs):
                key = kwargs["headers"]["x-goog-api-key"]
                calls.append((key, "params" in kwargs))
                request = httpx.Request("POST", url)
                if key == "key-a":
                    return httpx.Response(
                        429,
                        headers={"retry-after": "60"},
                        request=request,
                    )
                return httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {"content": {"parts": [{"text": "Fine."}]}}
                        ]
                    },
                    request=request,
                )

        with mock.patch("prototype.llm.httpx.AsyncClient", FakeClient):
            backend = llm.GeminiBackend(
                api_keys=["key-a", "key-b"],
                model="gemini-3.5-flash",
                url="https://example.test",
            )
            reply = await backend.complete("You are Solizac.", "Hi.", max_tokens=64)
            self.assertEqual(reply, "Fine.")

            # The first key is parked, so the next request must skip it.
            calls.clear()
            await backend.complete("You are Solizac.", "Hi again.", max_tokens=64)

        self.assertEqual([key for key, _ in calls], ["key-b"])
        self.assertFalse(any(has_params for _, has_params in calls))
        self.assertEqual(backend.key_pool.available_count(), 1)

    async def test_gemini_parks_a_rejected_key_and_uses_the_next(self) -> None:
        llm.reset_gemini_state()
        seen: list[str] = []

        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *exc) -> bool:
                return False

            async def post(self, url, **kwargs):
                key = kwargs["headers"]["x-goog-api-key"]
                seen.append(key)
                request = httpx.Request("POST", url)
                if key == "bad-key":
                    return httpx.Response(403, request=request)
                return httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {"content": {"parts": [{"text": "Fine."}]}}
                        ]
                    },
                    request=request,
                )

        with mock.patch("prototype.llm.httpx.AsyncClient", FakeClient):
            backend = llm.GeminiBackend(
                api_keys=["bad-key", "good-key"],
                model="gemini-3.5-flash",
                url="https://example.test",
            )
            reply = await backend.complete("You are Solizac.", "Hi.", max_tokens=64)

        self.assertEqual(reply, "Fine.")
        self.assertEqual(seen, ["bad-key", "good-key"])
        self.assertEqual(backend.key_pool.cooling_count(), 1)

    async def test_gemini_extra_keys_are_read_from_config(self) -> None:
        llm.reset_gemini_state()
        with mock.patch.object(config, "GEMINI_API_KEY", "primary"), mock.patch.object(
            config, "GEMINI_EXTRA_KEYS", ("second", "third")
        ):
            backend = llm.GeminiBackend()
        self.assertEqual(backend.key_pool.keys, ["primary", "second", "third"])

    def test_gemini_reads_retry_delay_and_daily_quotas(self) -> None:
        request = httpx.Request("POST", "https://example.test")
        per_minute = httpx.Response(
            429,
            text='{"error":{"details":[{"retryDelay":"17s"}]}}',
            request=request,
        )
        per_day = httpx.Response(
            429,
            text='{"error":{"details":[{"retryDelay":"30s"}],'
            '"quotaId":"GenerateRequestsPerDayPerProjectPerModel"}}',
            request=request,
        )
        self.assertEqual(llm._retry_after_seconds(per_minute), 17.0)
        # A daily quota does not recover in seconds; park the key for an hour.
        self.assertEqual(llm._retry_after_seconds(per_day), 3600.0)

    async def test_gemini_teacher_stops_at_the_total_time_budget(self) -> None:
        calls: list[str] = []

        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *exc) -> bool:
                return False

            async def post(self, url, **kwargs):
                calls.append(url)
                raise AssertionError("budget exhausted before any request")

        with mock.patch("prototype.llm.httpx.AsyncClient", FakeClient), mock.patch.object(
            llm, "TEACHER_TOTAL_BUDGET_SECONDS", 0.01
        ):
            backend = llm.GeminiBackend(
                api_key="test-key",
                model="gemini-3.5-flash",
                url="https://example.test",
            )
            with self.assertRaises(llm.LLMError):
                await backend.complete("You are Solizac.", "Hi.", max_tokens=64)

        self.assertEqual(calls, [])

    async def test_solizac_backend_uses_our_api_contract(self) -> None:
        captured: dict = {}

        class FakeResponse:
            status_code = 200

            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict:
                return {"reply": "Solizac speaking."}

        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *exc) -> bool:
                return False

            async def post(self, url, **kwargs) -> FakeResponse:
                captured["url"] = url
                captured["headers"] = kwargs["headers"]
                captured["payload"] = kwargs["json"]
                return FakeResponse()

        with mock.patch("prototype.llm.httpx.AsyncClient", FakeClient):
            backend = llm.SolizacBackend(
                api_key="test-key",
                model="solizac-1",
                url="https://api.solizac.test",
            )
            reply = await backend.complete(
                "You are Solizac.", "Hi.", max_tokens=64, temperature=0.4
            )

        self.assertEqual(reply, "Solizac speaking.")
        self.assertEqual(captured["url"], "https://api.solizac.test/v1/chat")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(captured["payload"]["model"], "solizac-1")
        self.assertEqual(captured["payload"]["messages"][0]["content"], "Hi.")

    async def test_solizac_backend_accepts_openai_style_reply(self) -> None:
        class FakeResponse:
            status_code = 200

            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict:
                return {"choices": [{"message": {"content": "Fine."}}]}

        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *exc) -> bool:
                return False

            async def post(self, url, **kwargs) -> FakeResponse:
                return FakeResponse()

        with mock.patch("prototype.llm.httpx.AsyncClient", FakeClient):
            backend = llm.SolizacBackend(url="https://api.solizac.test")
            reply = await backend.complete("system", "hello")

        self.assertEqual(reply, "Fine.")

    async def test_provider_registry_selects_solizac_and_labels_fallback(self) -> None:
        with mock.patch.object(config, "PROVIDER", "solizac"), mock.patch.object(
            config, "SOLIZAC_API_URL", "https://api.solizac.test"
        ):
            backend = await llm.get_backend(force=True)
            self.assertEqual(backend.name, "solizac")
            self.assertEqual(backend.requested, "solizac")
            self.assertFalse(backend.fallback)

        with mock.patch.object(config, "PROVIDER", "gemini"), mock.patch.object(
            config, "GEMINI_API_KEY", ""
        ):
            backend = await llm.get_backend(force=True)
            self.assertEqual(backend.name, "demo")
            self.assertEqual(backend.requested, "gemini")
            self.assertTrue(backend.fallback)
        await llm.get_backend(force=True)

    def test_public_teacher_view_hides_vendor_model_and_key_material(self) -> None:
        backend = llm.GeminiBackend(
            api_key="super-secret-key", model="gemini-3.5-flash"
        )
        public = llm.public_describe(backend)
        payload = json.dumps(public).lower()
        self.assertEqual(public["name"], "solizac")
        self.assertEqual(public["label"], "Solizac Teacher")
        self.assertTrue(public["multi_model"])
        self.assertTrue(public["cloud"])
        self.assertNotIn("provider", public)
        self.assertNotIn("keys", public)
        self.assertNotIn("gemini", payload)
        self.assertNotIn("google", payload)
        self.assertNotIn("super-secret", payload)
        self.assertNotIn("last_error", public)

    async def test_draft_prompt_includes_learned_rules(self) -> None:
        captured: dict = {}

        class FakeBackend:
            name = "gemini"

            async def complete(
                self,
                system: str,
                user: str,
                max_tokens: int = 320,
                temperature: float = 0.6,
            ) -> str:
                captured["user"] = user
                return (
                    '{"replies":[{"tone":"polite","text":"No discounts."},'
                    '{"tone":"firm","text":"No."},'
                    '{"tone":"casual","text":"Nope."}]}'
                )

        plan = mock.Mock(
            kind="draft_replies",
            text="reply",
            meta={
                "provided_text": "Do you offer a discount?",
                "contact": None,
                "tone": "polite",
                "reply_language": "en",
            },
        )
        result = await compose.compose(
            plan,
            [],
            "en",
            FakeBackend(),
            ["[Rule] When a customer asks for a discount: no discounts"],
            [],
        )
        self.assertIn("[Rule]", captured["user"])
        self.assertEqual(len(result.drafts), 3)

    async def test_gemini_backend_answers_chat_from_the_model(self) -> None:
        class GeminiLikeBackend:
            name = "gemini"

            async def complete(
                self,
                system: str,
                user: str,
                max_tokens: int = 320,
                temperature: float = 0.6,
            ) -> str:
                return "You got it. Smallest thing first."

        plan = mock.Mock(kind="chat", text="Do you like jazz?")
        result = await compose.compose(
            plan, [], "en", GeminiLikeBackend(), [], []
        )
        self.assertEqual(result.text, "You got it. Smallest thing first.")


class ChatTests(PrototypeCase):
    async def test_english_greetings_and_small_talk(self) -> None:
        cases = [
            ("Hi", "Hey!"),
            ("Good morning", "Good morning"),
            ("How are you?", "doing well"),
            ("Who are you?", "Solizac"),
            ("Thanks!", "Anytime"),
            ("Tell me a joke", "notifications"),
            ("Bye", "See you"),
            ("I'm tired today", "breather"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                response = await self.ask(text)
                self.assertEqual(response["type"], "answer")
                self.assertIn(expected, response["reply"])
                self.assertEqual(response["ui"], [])

    async def test_what_is_this_asks_for_context(self) -> None:
        response = await self.ask("What is this?")
        self.assertEqual(response["type"], "answer")
        self.assertIn("Give me the topic", response["reply"])
        self.assertNotIn("Hey!", response["reply"])

    async def test_more_casual_small_talk(self) -> None:
        cases = [
            ("I'm happy today", "Love that"),
            ("I'm bored", "Boredom"),
            ("I'm hungry", "Same"),
            ("I'm back", "Welcome back"),
            ("Sorry", "No worries"),
            ("Good job", "Thank you"),
            ("What's new?", "still local"),
            ("Are you human?", "local software"),
            ("Can we chat?", "listening"),
            ("How's the weather?", "can't see outside"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                response = await self.ask(text)
                self.assertEqual(response["type"], "answer")
                self.assertIn(expected, response["reply"])
                self.assertEqual(response["ui"], [])

    async def test_unrecognized_question_is_honest_not_a_canned_demo(self) -> None:
        response = await self.ask("Do you like jazz?")
        self.assertEqual(response["type"], "answer")
        self.assertIn("don't know", response["reply"].lower())
        self.assertNotIn("small local prototype", response["reply"].lower())

    async def test_privacy_question_explains_the_wikipedia_exception(self) -> None:
        with mock.patch("prototype.tools.web.lookup") as mock_lookup:
            response = await self.ask("Do you use the internet?")
        self.assertEqual(response["type"], "answer")
        mock_lookup.assert_not_called()
        self.assertIn("Wikipedia", response["reply"])
        self.assertIn("stay on this laptop", response["reply"])
        self.assertIn("nothing personal is uploaded", response["reply"])

    async def test_capabilities_include_public_facts_and_arithmetic(self) -> None:
        response = await self.ask("What can you do?")
        self.assertEqual(response["type"], "answer")
        self.assertIn("Wikipedia", response["reply"])
        self.assertIn("arithmetic", response["reply"])

    async def test_language_question_gets_a_direct_answer(self) -> None:
        response = await self.ask("How many languages can you speak?")
        self.assertEqual(response["type"], "answer")
        reply = response["reply"].lower()
        self.assertIn("language", reply)
        self.assertIn("english", reply)
        self.assertNotIn("don't know", reply)
        self.assertEqual(response["ui"], [])

    async def test_swahili_small_talk(self) -> None:
        cases = [
            ("Habari yako?", "Niko salama"),
            ("Asante!", "Karibu"),
            ("Kwaheri", "Kwaheri"),
            ("Wewe ni nani?", "Solizac"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                response = await self.ask(text, "sw")
                self.assertEqual(response["type"], "answer")
                self.assertIn(expected, response["reply"])
                self.assertEqual(response["ui"], [])

    async def test_luganda_small_talk(self) -> None:
        cases = [
            ("Oli otya?", "Ndi bulungi"),
            ("Weebale", "Kale"),
            ("Weeraba", "Weeraba"),
            ("Ki kati", "Ki kati"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                response = await self.ask(text, "lg")
                self.assertEqual(response["type"], "answer")
                self.assertIn(expected, response["reply"])
                self.assertEqual(response["ui"], [])


class LanguageTests(PrototypeCase):
    async def test_swahili_message_check(self) -> None:
        response = await self.ask("Angalia ujumbe wangu.", "sw")
        self.assertEqual(response["type"], "permission_required")
        approved = await self.decide(response, "once")
        self.assertEqual(approved["type"], "answer")
        self.assertIn("Ujumbe 3", approved["reply"])

    async def test_swahili_draft_reply(self) -> None:
        response = await self.ask(
            "Nisaidie kujibu Amina kuhusu jaketi.", "sw"
        )
        self.assertEqual(response["type"], "permission_required")
        approved = await self.decide(response, "once")
        self.assertEqual(approved["type"], "answer")
        self.assertIn("Hapa kuna njia tatu", approved["reply"])
        joined = " ".join(draft["text"] for draft in approved["drafts"]).lower()
        self.assertIn("jaketi", joined)

    async def test_french_messages_summary_and_denial(self) -> None:
        summary = templates.messages_summary([], "fr", [])
        self.assertIn("Aucun message non lu", summary)

        denial_text = templates.denial("fr")
        self.assertIn("Aucun problème", denial_text)

        fallback = templates.translate_fallback("Please reply to Amina.", "fr")
        self.assertIn("modèle", fallback)

    async def test_french_draft_reply(self) -> None:
        drafts = templates._reply_set_demo("the denim jacket", "Amina K.", "fr")
        self.assertTrue(drafts)
        self.assertIn("Bonjour", drafts[0]["text"])
        self.assertIn("veste en jean", drafts[0]["text"].lower())

    async def test_french_permission_card_and_summary(self) -> None:
        response = await self.ask("Vérifie mes messages.", "fr")
        self.assertEqual(response["type"], "permission_required")
        self.assertIn("demandé de vérifier vos messages", response["permission"]["reason"])
        self.assertEqual(
            [scope["label"] for scope in response["permission"]["scopes"]],
            ["Lire les messages"],
        )
        approved = await self.decide(response, "once")
        self.assertEqual(approved["type"], "answer")
        self.assertIn("3 messages non lus", approved["reply"])

    async def test_french_memory_write_and_scenarios(self) -> None:
        response = await self.ask("Souviens-toi que je préfère les réponses polies.", "fr")
        self.assertEqual(response["type"], "answer")
        self.assertIn("retenir", response["reply"])
        memories = orchestrator.list_memories(self.session_id)
        self.assertTrue(
            any("je préfère les réponses polies" in item["text"] for item in memories)
        )

        scenarios = orchestrator.build_scenarios(self.session_id, "fr")
        labels = [scenario["label"] for scenario in scenarios]
        self.assertIn("Vérifier les messages", labels)
        self.assertIn("Planifier ma soirée", labels)

    async def test_luganda_call_and_note(self) -> None:
        call = await self.ask("Nkube Mama.", "lg")
        self.assertEqual(call["type"], "permission_required")
        called = await self.decide(call, "once")
        self.assertEqual(called["type"], "answer")
        self.assertIn("Nkuba Mama", called["reply"])

        note = await self.ask("Yongera ekiwandiiko okugula amata.", "lg")
        self.assertEqual(note["type"], "permission_required")
        saved = await self.decide(note, "once")
        self.assertEqual(saved["type"], "answer")
        self.assertIn("Ekiwandiiko", saved["reply"])
        notes = orchestrator.device_state(self.session_id)["notes"]
        self.assertIn("Okugula amata", [item["title"] for item in notes])

    async def test_luganda_memory_write(self) -> None:
        response = await self.ask("Jjukira nti njagala eddamu ennungi.", "lg")
        self.assertEqual(response["type"], "answer")
        self.assertIn("nnaakijjukira", response["reply"])
        memories = orchestrator.list_memories(self.session_id)
        self.assertTrue(
            any("njagala eddamu ennungi" in item["text"] for item in memories)
        )


class PlannerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ctx = {
            "contacts": [
                {
                    "id": 1,
                    "name": "Amina K.",
                    "phone": "+256 772 555 014",
                    "relationship": "customer",
                },
                {
                    "id": 2,
                    "name": "Mama",
                    "phone": "+256 772 555 001",
                    "relationship": "family",
                },
            ],
            "now": datetime(2026, 12, 2, 9, 0).astimezone(),
            "memories": [],
        }

    def test_multi_intent_keeps_plain_conjunction_inside_a_title(self) -> None:
        plan = planner.plan("Remind me to buy bread and milk.", "en", self.ctx)
        self.assertEqual(plan.kind, "reminder")
        self.assertEqual(plan.calls[0].args["title"], "Buy bread and milk")

    def test_multi_intent_splits_real_second_action(self) -> None:
        plan = planner.plan(
            "Remind me to call Mama at 5pm and add a note to buy milk.",
            "en",
            self.ctx,
        )
        self.assertEqual(plan.kind, "multi")
        self.assertEqual([part.kind for part in plan.parts], ["reminder", "note"])
        self.assertEqual(len(plan.calls), 2)
        self.assertEqual(
            plan.parts[0].meta["start_at"][11:16],
            "17:00",
        )

    def test_alarm_defaults_to_morning(self) -> None:
        plan = planner.plan("Set an alarm for 6:30.", "en", self.ctx)
        self.assertEqual(plan.calls[0].args["time"], "06:30")

    def test_reply_language_override(self) -> None:
        plan = planner.plan(
            "Help me reply to Amina in Luganda about the denim jacket.",
            "en",
            self.ctx,
        )
        self.assertEqual(plan.parts[0].meta["reply_language"], "lg")

    def test_french_call_reason_is_localized(self) -> None:
        plan = planner.plan("Appelle Maman.", "fr", self.ctx)
        self.assertEqual(plan.kind, "call")
        self.assertEqual(plan.calls[0].args["name"], "Mama")
        self.assertIn("demandé d'appeler Mama", plan.reason)

    def test_french_multi_intent_reason_is_localized(self) -> None:
        plan = planner.plan(
            "Rappelle-moi d'appeler Maman à 17h et ajoute une note pour acheter du lait.",
            "fr",
            self.ctx,
        )
        self.assertEqual(plan.kind, "multi")
        self.assertEqual([part.kind for part in plan.parts], ["reminder", "note"])
        self.assertIn("créer un rappel", plan.reason)
        self.assertIn("ajouter une note", plan.reason)

    def test_french_time_parsing_is_accent_insensitive(self) -> None:
        now = self.ctx["now"]
        self.assertEqual(
            planner.parse_when("dans 10 minutes", now).strftime("%H:%M"),
            "09:10",
        )
        self.assertEqual(
            planner.parse_when("demain a 15h30", now).strftime("%Y-%m-%d %H:%M"),
            "2026-12-03 15:30",
        )

    def test_teach_rule_parses_trigger_and_response(self) -> None:
        plan = planner.plan(
            "Teach me: when a customer asks for a discount, say no discounts, "
            "but delivery is free.",
            "en",
            self.ctx,
        )
        self.assertEqual(plan.kind, "lesson_write")
        self.assertEqual(plan.meta["trigger"], "a customer asks for a discount")
        self.assertEqual(plan.meta["response"], "no discounts, but delivery is free")

    def test_teach_me_to_speak_is_not_a_rule(self) -> None:
        plan = planner.plan("Teach me to speak Luganda.", "en", self.ctx)
        self.assertNotEqual(plan.kind, "lesson_write")

    def test_what_have_you_learned_is_a_meta_answer(self) -> None:
        plan = planner.plan("What have you learned?", "en", self.ctx)
        self.assertEqual(plan.kind, "chat")
        self.assertEqual(plan.meta.get("meta_answer"), "learning")

    def test_casual_whats_new_is_not_a_message_check(self) -> None:
        plan = planner.plan("What's new?", "en", self.ctx)
        self.assertEqual(plan.kind, "chat")

    def test_whats_new_in_the_inbox_is_a_message_check(self) -> None:
        plan = planner.plan("What's new in my inbox?", "en", self.ctx)
        self.assertEqual(plan.kind, "messages_summary")

    def test_language_question_is_answered_directly(self) -> None:
        plan = planner.plan("How many languages can you speak?", "en", self.ctx)
        self.assertEqual(plan.kind, "chat")
        self.assertEqual(plan.meta.get("meta_answer"), "languages")

    def test_capability_question_sets_meta_answer(self) -> None:
        plan = planner.plan("What can you do?", "en", self.ctx)
        self.assertEqual(plan.kind, "chat")
        self.assertEqual(plan.meta.get("meta_answer"), "capabilities")

    def test_unrelated_jazz_question_does_not_set_meta_answer(self) -> None:
        plan = planner.plan("Do you like jazz?", "en", self.ctx)
        self.assertEqual(plan.kind, "chat")
        self.assertFalse(plan.meta.get("meta_answer"))

    def test_swahili_translate_command(self) -> None:
        plan = planner.plan(
            "Tafsiri habari njema kwa Kiswahili.", "sw", self.ctx
        )
        self.assertEqual(plan.kind, "translate")
        self.assertEqual(plan.meta["target"], "sw")

    def test_luganda_translate_command(self) -> None:
        plan = planner.plan("Kyusa webale mu Luganda.", "lg", self.ctx)
        self.assertEqual(plan.kind, "translate")
        self.assertEqual(plan.meta["target"], "lg")

    def test_fact_question_uses_web_lookup_before_contacts(self) -> None:
        plan = planner.plan("Who is the president of Uganda?", "en", self.ctx)
        self.assertEqual(plan.kind, "web_lookup")
        self.assertEqual(plan.calls[0].tool, "web.lookup")
        self.assertEqual(plan.calls[0].args["kind"], "president")
        self.assertEqual(plan.calls[0].args["query"], "President of Uganda")

    def test_kfc_full_form_is_a_web_lookup(self) -> None:
        plan = planner.plan("What is KFC in full?", "en", self.ctx)
        self.assertEqual(plan.kind, "web_lookup")
        self.assertEqual(plan.calls[0].args["kind"], "full_form")
        self.assertEqual(plan.calls[0].args["query"], "KFC")

    def test_capital_question_uses_web_lookup(self) -> None:
        plan = planner.plan("What is the capital of Kenya?", "en", self.ctx)
        self.assertEqual(plan.kind, "web_lookup")
        self.assertEqual(plan.calls[0].args["kind"], "capital")

    def test_personal_fact_question_does_not_use_web_lookup(self) -> None:
        plan = planner.plan("Who is the president of my country?", "en", self.ctx)
        self.assertNotEqual(plan.kind, "web_lookup")

    def test_fact_follow_up_uses_last_fact_context(self) -> None:
        ctx = dict(self.ctx)
        ctx["last_fact"] = {
            "kind": "president",
            "query": "President of Uganda",
            "topic": "Uganda",
        }
        plan = planner.plan("When did he get into power?", "en", ctx)
        self.assertEqual(plan.kind, "web_lookup")
        self.assertEqual(plan.calls[0].tool, "web.lookup")
        self.assertEqual(plan.calls[0].args["kind"], "president")
        self.assertEqual(plan.calls[0].args["query"], "President of Uganda")
        self.assertTrue(plan.meta.get("follow_up"))

    def test_fact_follow_up_without_context_does_not_use_web_lookup(self) -> None:
        plan = planner.plan("When did he get into power?", "en", self.ctx)
        self.assertNotEqual(plan.kind, "web_lookup")

    def test_age_question_uses_age_lookup(self) -> None:
        plan = planner.plan("How old is the president of Uganda?", "en", self.ctx)
        self.assertEqual(plan.kind, "web_lookup")
        self.assertEqual(plan.calls[0].tool, "web.lookup")
        self.assertEqual(plan.calls[0].args["kind"], "age")
        self.assertEqual(plan.calls[0].args["query"], "President of Uganda")

    def test_age_follow_up_uses_last_fact_context(self) -> None:
        ctx = dict(self.ctx)
        ctx["last_fact"] = {
            "kind": "president",
            "query": "President of Uganda",
            "topic": "Uganda",
        }
        plan = planner.plan("How old is he?", "en", ctx)
        self.assertEqual(plan.kind, "web_lookup")
        self.assertEqual(plan.calls[0].args["kind"], "age")
        self.assertEqual(plan.calls[0].args["query"], "President of Uganda")
        self.assertTrue(plan.meta.get("follow_up"))
        self.assertEqual(plan.meta.get("follow_up_kind"), "age")

    def test_age_follow_up_without_context_does_not_use_web_lookup(self) -> None:
        plan = planner.plan("How old is he?", "en", self.ctx)
        self.assertNotEqual(plan.kind, "web_lookup")

    def test_identity_follow_up_uses_last_president_fact(self) -> None:
        ctx = dict(self.ctx)
        ctx["last_fact"] = {
            "kind": "president",
            "query": "President of Uganda",
            "topic": "Uganda",
        }
        plan = planner.plan("Who is he?", "en", ctx)
        self.assertEqual(plan.kind, "web_lookup")
        self.assertEqual(plan.calls[0].args["kind"], "president")
        self.assertEqual(plan.meta.get("follow_up_kind"), "identity")
        self.assertNotEqual(plan.kind, "contacts")

    def test_generic_public_question_uses_web_lookup(self) -> None:
        plan = planner.plan("Why is the sky blue?", "en", self.ctx)
        self.assertEqual(plan.kind, "web_lookup")
        self.assertEqual(plan.calls[0].args["kind"], "general")
        self.assertEqual(plan.calls[0].args["query"], "Why is the sky blue")

    def test_generic_question_rewrites_search_phrase(self) -> None:
        plan = planner.plan("What causes earthquakes?", "en", self.ctx)
        self.assertEqual(plan.kind, "web_lookup")
        self.assertEqual(plan.calls[0].args["kind"], "general")
        self.assertEqual(plan.calls[0].args["query"], "earthquakes")

    def test_known_contact_who_is_still_a_contact_lookup(self) -> None:
        plan = planner.plan("Who is Amina?", "en", self.ctx)
        self.assertEqual(plan.kind, "contacts")
        self.assertEqual(plan.calls[0].tool, "contacts.search")

    def test_simple_calculation_is_detected(self) -> None:
        plan = planner.plan("What is 15% of 200?", "en", self.ctx)
        self.assertEqual(plan.kind, "calculate")
        self.assertEqual(plan.calls[0].tool, "calc.calculate")
        self.assertEqual(plan.calls[0].args["expression"], "15% of 200")

    def test_multiplication_calculation_is_detected(self) -> None:
        plan = planner.plan("What is 250 * 4?", "en", self.ctx)
        self.assertEqual(plan.kind, "calculate")
        self.assertEqual(plan.calls[0].args["expression"], "250 * 4")


class AttachmentTests(PrototypeCase):
    async def test_document_upload_extracts_text_and_analyses_it(self) -> None:
        saved = attachments.save(self.session_id, "assignment.md", b"Mobile money changed small business.")
        self.assertEqual(saved["status"], "ready")
        self.assertIn("Mobile money", saved["text"])
        public = attachments.public(saved)
        self.assertNotIn("text", public)
        self.assertEqual(public["chars"], saved["chars"])

        answer = await orchestrator.handle_chat(
            self.session_id, "Summarise this.", "en", attachment_id=saved["id"]
        )
        self.assertEqual(answer["type"], "answer")
        self.assertIn("Local engine", answer["reply"])
        self.assertEqual(answer["message"]["kind"], "answer")
        self.assertEqual(answer["message"]["meta"]["attachment"]["status"], "analyzed")

        events = [event["event"] for event in self.audit_events()]
        self.assertIn("attachment.uploaded", events)
        self.assertIn("attachment.analyzed", events)

    async def test_cloud_attachment_requires_consent_then_analyses(self) -> None:
        saved = attachments.save(self.session_id, "note.txt", b"Small business owners need credit.")

        captured: dict = {}

        class FakeBackend:
            name = "gemini"
            label = "Solizac Teacher"
            fallback = False

            async def complete(self, system, user, max_tokens=320, temperature=0.6):
                captured["system"] = system
                captured["user"] = user
                return "The document argues small business credit matters."

        async def fake_get_backend():
            return FakeBackend()

        with mock.patch("prototype.orchestrator.get_backend", fake_get_backend):
            denied = await orchestrator.handle_chat(
                self.session_id, "Summarise.", "en", attachment_id=saved["id"]
            )
            self.assertEqual(denied["type"], "attachment_consent_required")
            self.assertEqual(denied["consent"]["provider"], "solizac")
            self.assertEqual(denied["consent"]["provider_label"], "Solizac Teacher")
            self.assertEqual(
                denied["attachment"]["status"], "ready"
            )
            self.assertNotIn("attachment.analyzed", [e["event"] for e in self.audit_events()])

            allowed = await orchestrator.handle_chat(
                self.session_id, "Summarise.", "en", attachment_id=saved["id"], cloud_consent=True
            )
            self.assertEqual(allowed["type"], "answer")
            self.assertIn("untrusted", captured["system"])
            self.assertIn("Small business owners need credit.", captured["user"])
            self.assertIn("Summarise.", captured["user"])

    async def test_unsupported_and_corrupt_attachments_fail_closed(self) -> None:
        with self.assertRaises(attachments.AttachmentError):
            attachments.save(self.session_id, "notes.exe", b"MZfake")
        with self.assertRaises(attachments.AttachmentError):
            attachments.save(self.session_id, "photo.png", b"\x89PNG\r\n")
        with self.assertRaises(attachments.AttachmentError):
            attachments.save(
                self.session_id,
                "huge.txt",
                b"x" * (config.ATTACHMENT_MAX_BYTES + 1),
            )

    async def test_audio_attachment_is_accepted_and_fails_closed_locally(self) -> None:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as clip:
            clip.setnchannels(1)
            clip.setsampwidth(2)
            clip.setframerate(8000)
            clip.writeframes(b"\x00\x00" * 800)
        saved = attachments.save(self.session_id, "voice-note.wav", buffer.getvalue())
        self.assertEqual(saved["kind"], "audio")
        self.assertEqual(saved["status"], "ready")
        answer = await orchestrator.handle_chat(
            self.session_id, "Transcribe this.", "en", attachment_id=saved["id"]
        )
        self.assertEqual(answer["type"], "answer")
        self.assertIn("Local engine", answer["reply"])
        events = [event["event"] for event in self.audit_events()]
        self.assertIn("attachment.uploaded", events)

    async def test_silent_audio_never_reaches_the_cloud_teacher(self) -> None:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as clip:
            clip.setnchannels(1)
            clip.setsampwidth(2)
            clip.setframerate(8000)
            clip.writeframes(b"\x00\x00" * 800)
        saved = attachments.save(self.session_id, "silent.wav", buffer.getvalue())

        class FakeBackend:
            name = "gemini"
            label = "Solizac Teacher"
            fallback = False

            async def complete_multimodal(self, **kwargs):  # pragma: no cover
                raise AssertionError("silent audio must not be sent to the cloud")

        async def fake_get_backend():
            return FakeBackend()

        with mock.patch("prototype.orchestrator.get_backend", fake_get_backend):
            answer = await orchestrator.handle_chat(
                self.session_id,
                "What did I say?",
                "en",
                attachment_id=saved["id"],
                cloud_consent=True,
            )
        self.assertEqual(answer["type"], "answer")
        self.assertIn("couldn't hear any speech", answer["reply"])

    async def test_attachment_delete_clears_the_extract(self) -> None:
        saved = attachments.save(self.session_id, "note.txt", b"hello world")
        deleted = await orchestrator.delete_attachment(self.session_id, saved["id"])
        self.assertTrue(deleted["attachment"]["deleted"])
        with self.assertRaises(attachments.AttachmentError):
            attachments.get(self.session_id, saved["id"])


class ScenarioTests(PrototypeCase):
    async def test_scenario_chip_can_come_from_session_history(self) -> None:
        scenarios = orchestrator.build_scenarios(self.session_id)
        self.assertTrue(any(scenario["id"] == "messages" for scenario in scenarios))

        db.execute(
            "INSERT INTO chat_messages "
            "(session_id, role, content, kind, language, meta_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                self.session_id,
                "assistant",
                "Here are three ways to reply.",
                "answer",
                "en",
                db.jdump(
                    {
                        "drafts": [{"tone": "polite", "text": "No discounts, delivery free."}],
                        "message_preview": {"from": "Amina K."},
                    }
                ),
                db.now_iso(),
            ),
        )
        contextual = orchestrator.build_scenarios(self.session_id)
        self.assertEqual(contextual[0]["id"], "reply_context")
        self.assertIn("Reply to Amina K.", contextual[0]["label"])


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "solizac-api.db"
        auth._RATE_BUCKETS.clear()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _sign_in(self, client: TestClient, email: str = "api@example.com") -> dict:
        user = auth.upsert_user("test", f"subject-{email}", email, "API Tester")
        token, _expires = auth.create_auth_session(user["id"])
        client.cookies.set(auth.COOKIE_NAME, token)
        return user

    def test_api_requires_sign_in(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            self.assertEqual(client.get("/api/health").status_code, 200)
            for path in ("/api/bootstrap", "/api/device", "/api/memories", "/api/grants"):
                self.assertEqual(client.get(path).status_code, 401, path)
            status = client.get("/api/auth/status").json()
            self.assertFalse(status["authenticated"])
            self.assertIsNone(status["user"])

    def test_health_reports_degraded_when_gemini_has_no_key(self) -> None:
        llm._cache = None
        try:
            with mock.patch.object(config, "PROVIDER", "gemini"), mock.patch.object(
                config, "GEMINI_API_KEY", ""
            ), mock.patch.object(config, "GEMINI_EXTRA_KEYS", ()):
                with TestClient(create_app(self.db_path)) as client:
                    health = client.get("/api/health").json()
                    readiness = client.get("/api/ready")
        finally:
            llm._cache = None
        self.assertEqual(health["status"], "degraded")
        self.assertFalse(health["ready"])
        self.assertEqual(health["teacher"]["status"], "degraded")
        self.assertEqual(health["teacher"]["label"], "Demo engine")
        self.assertTrue(health["teacher"]["fallback"])
        self.assertFalse(health["teacher"]["multi_model"])
        self.assertNotIn("provider", health)
        self.assertNotIn("gemini", json.dumps(health).lower())
        self.assertNotIn("google", json.dumps(health["teacher"]).lower())
        # Liveness stays 200; readiness is the status-only signal for monitors.
        self.assertEqual(readiness.status_code, 503)
        self.assertFalse(readiness.json()["ready"])
        self.assertEqual(readiness.json()["status"], "degraded")

    def test_readiness_endpoint_is_200_for_intentional_demo(self) -> None:
        llm._cache = None
        try:
            with mock.patch.object(config, "PROVIDER", "demo"):
                with TestClient(create_app(self.db_path)) as client:
                    readiness = client.get("/api/ready")
        finally:
            llm._cache = None
        self.assertEqual(readiness.status_code, 200)
        self.assertTrue(readiness.json()["ready"])
        self.assertEqual(readiness.json()["teacher"]["status"], "demo")

    def test_legal_pages_credit_and_operator_diagnostics(self) -> None:
        llm._cache = None
        try:
            with mock.patch.object(
                config, "CONTACT_EMAIL", "privacy@example.com"
            ), mock.patch.object(
                config, "OPERATOR_TOKEN", "operator-secret"
            ), mock.patch.object(
                config, "PROVIDER", "gemini"
            ), mock.patch.object(
                config, "GEMINI_API_KEY", "test-key"
            ), mock.patch.object(
                config, "GEMINI_EXTRA_KEYS", ()
            ):
                with TestClient(create_app(self.db_path)) as client:
                    index = client.get("/")
                    self.assertEqual(index.status_code, 200)
                    self.assertIn("Solomon Sserugo", index.text)
                    self.assertIn("/privacy", index.text)
                    self.assertIn("/terms", index.text)

                    privacy = client.get("/privacy")
                    self.assertEqual(privacy.status_code, 200)
                    self.assertIn("Google LLC", privacy.text)
                    self.assertIn("Brevo", privacy.text)
                    self.assertIn("privacy@example.com", privacy.text)
                    self.assertIn("Politique de confidentialité", privacy.text)

                    terms = client.get("/terms")
                    self.assertEqual(terms.status_code, 200)
                    self.assertIn("Solomon Sserugo", terms.text)
                    self.assertIn("Conditions d'utilisation", terms.text)

                    self.assertEqual(
                        client.get("/api/operator/teacher").status_code, 404
                    )
                    self.assertEqual(
                        client.get(
                            "/api/operator/teacher",
                            headers={"x-solizac-operator": "wrong"},
                        ).status_code,
                        404,
                    )

                    health = client.get("/api/health").json()
                    self.assertEqual(health["teacher"]["label"], "Solizac Teacher")
                    self.assertTrue(health["teacher"]["multi_model"])
                    self.assertNotIn("gemini", json.dumps(health).lower())

                    diagnostics = client.get(
                        "/api/operator/teacher",
                        headers={"x-solizac-operator": "operator-secret"},
                    )
                    self.assertEqual(diagnostics.status_code, 200)
                    payload = diagnostics.json()
                    self.assertEqual(payload["teacher"]["name"], "gemini")
                    self.assertIn("model", payload["teacher"])
        finally:
            llm._cache = None

    def test_bootstrap_chat_consent_audit_and_static_assets(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            self._sign_in(client)
            boot = client.get("/api/bootstrap", params={"language": "en"})
            self.assertEqual(boot.status_code, 200)
            payload = boot.json()
            self.assertEqual(payload["app"]["name"], "Solizac AI")
            self.assertEqual(payload["backend"]["name"], "demo")
            self.assertEqual(payload["device"]["unread_count"], 3)
            self.assertGreaterEqual(len(payload["scenarios"]), 5)
            self.assertEqual(payload["user"]["email"], "api@example.com")
            session_id = payload["session"]["id"]

            chat = client.post(
                "/api/chat",
                json={
                    "session_id": session_id,
                    "message": "Check my unread messages.",
                    "language": "en",
                },
            )
            self.assertEqual(chat.status_code, 200)
            chat_payload = chat.json()
            self.assertEqual(chat_payload["type"], "permission_required")
            self.assertNotIn("plan", chat_payload["permission"])
            request_id = chat_payload["permission"]["id"]

            decision = client.post(
                f"/api/permissions/{request_id}/decision",
                json={"session_id": session_id, "decision": "once"},
            )
            self.assertEqual(decision.status_code, 200)
            self.assertEqual(decision.json()["type"], "answer")
            self.assertIn("3 unread messages", decision.json()["reply"])

            audit = client.get("/api/audit", params={"session_id": session_id})
            self.assertEqual(audit.status_code, 200)
            events = [event["event"] for event in audit.json()["events"]]
            self.assertIn("tool.completed", events)

            device = client.get("/api/device")
            self.assertEqual(device.status_code, 200)
            self.assertEqual(len(device.json()["inbox"]), 5)

            index = client.get("/")
            self.assertEqual(index.status_code, 200)
            self.assertIn("Solizac", index.text)
            script = client.get("/static/app.js")
            self.assertEqual(script.status_code, 200)
            self.assertIn("sendMessage", script.text)
            # Guest onboarding keeps a chosen display name in this browser,
            # not in the account database.
            self.assertIn("guestNameForm", script.text)
            self.assertIn("solizac.guestName", script.text)
            self.assertIn("Hi, I'm Solizac.", script.text)
            self.assertIn("How should I call you?", script.text)
            self.assertIn("How can I help you today?", script.text)
            self.assertIn("Bonjour, je suis Solizac.", script.text)

            # Reopening the same session restores the transcript.
            again = client.get(
                "/api/bootstrap", params={"session_id": session_id, "language": "en"}
            )
            self.assertEqual(again.status_code, 200)
            self.assertGreaterEqual(len(again.json()["messages"]), 2)

    def test_second_account_cannot_reuse_another_session(self) -> None:
        with TestClient(create_app(self.db_path)) as client_a:
            self._sign_in(client_a, "first@example.com")
            boot_a = client_a.get("/api/bootstrap").json()
            session_a = boot_a["session"]["id"]
            orchestrator.save_memory("My code word is ORANGE.", session_a)

        with TestClient(create_app(self.db_path)) as client_b:
            self._sign_in(client_b, "second@example.com")
            boot_b = client_b.get(
                "/api/bootstrap", params={"session_id": session_a}
            ).json()
            self.assertNotEqual(boot_b["session"]["id"], session_a)
            self.assertFalse(
                any("ORANGE" in message["content"] for message in boot_b["messages"])
            )
            memories = client_b.get(
                "/api/memories", params={"session_id": session_a}
            ).json()["memories"]
            self.assertFalse(any("ORANGE" in item["text"] for item in memories))

            uploaded = client_b.post(
                f"/api/attachments?session_id={session_a}&filename=notes.txt",
                content=b"hello",
                headers={"Content-Type": "text/plain"},
            )
            self.assertEqual(uploaded.status_code, 200)
            self.assertNotEqual(uploaded.json()["session_id"], session_a)

    def test_cross_origin_write_is_blocked(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            self._sign_in(client)
            response = client.post(
                "/api/chat",
                json={"message": "Hello"},
                headers={"Origin": "https://evil.example"},
            )
            self.assertEqual(response.status_code, 403)
            self.assertIn("Cross-origin", response.json()["detail"])

    def test_google_sign_in_reports_missing_configuration(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            with mock.patch.object(config, "GOOGLE_CLIENT_ID", ""), mock.patch.object(
                config, "GOOGLE_CLIENT_SECRET", ""
            ):
                response = client.get("/auth/google/start", follow_redirects=False)
            self.assertEqual(response.status_code, 303)
            self.assertIn(
                "auth_error=google_not_configured", response.headers["location"]
            )

    def test_dev_login_sets_an_http_only_cookie(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            with mock.patch.object(config, "DEV_LOGIN", True):
                response = client.post("/auth/dev")
                self.assertEqual(response.status_code, 200)
                cookie = response.headers.get("set-cookie", "").lower()
                self.assertIn("httponly", cookie)
                self.assertIn("samesite=lax", cookie)
                status = client.get("/api/auth/status").json()
                self.assertTrue(status["authenticated"])
                self.assertEqual(status["user"]["email"], "dev@solizac.local")

    def test_demo_access_creates_disposable_seeded_guest_only_for_demo_provider(self) -> None:
        llm._cache = None
        try:
            with TestClient(create_app(self.db_path)) as client:
                with mock.patch.object(config, "DEMO_ACCESS", False), mock.patch.object(
                    config, "PROVIDER", "demo"
                ):
                    self.assertEqual(client.post("/auth/demo").status_code, 404)
                    self.assertFalse(
                        client.get("/api/auth/status").json()["demo_access"]
                    )

                # Explicitly configured, but a hosted provider must close the
                # no-signup path so anonymous traffic cannot spend API quota.
                with mock.patch.object(config, "DEMO_ACCESS", True), mock.patch.object(
                    config, "PROVIDER", "gemini"
                ):
                    llm._cache = None
                    self.assertEqual(client.post("/auth/demo").status_code, 404)
                    self.assertFalse(
                        client.get("/api/auth/status").json()["demo_access"]
                    )

                with mock.patch.object(config, "DEMO_ACCESS", True), mock.patch.object(
                    config, "PROVIDER", "demo"
                ), mock.patch.object(config, "SEED_DEMO", False), mock.patch.object(
                    config, "DEMO_MODE", False
                ):
                    llm._cache = None
                    self.assertTrue(
                        client.get("/api/auth/status").json()["demo_access"]
                    )
                    self.assertTrue(client.get("/api/health").json()["auth"]["demo_access"])

                    response = client.post("/auth/demo")
                    self.assertEqual(response.status_code, 200)
                    cookie = response.headers.get("set-cookie", "").lower()
                    self.assertIn("httponly", cookie)
                    self.assertIn("samesite=lax", cookie)

                    authed = client.get("/api/auth/status").json()
                    self.assertTrue(authed["authenticated"])
                    self.assertEqual(authed["user"]["name"], "Guest")
                    self.assertEqual(authed["user"]["email"], "")
                    self.assertTrue(authed["user"]["guest"])

                    boot = client.get("/api/bootstrap", params={"language": "en"}).json()
                    self.assertTrue(boot["auth"]["demo_mode"])
                    self.assertTrue(boot["auth"]["guest"])
                    self.assertEqual(boot["device"]["unread_count"], 3)
                    self.assertGreaterEqual(len(boot["scenarios"]), 5)
                    session_id = boot["session"]["id"]

                    reset = client.post(
                        "/api/demo/reset", params={"session_id": session_id}
                    )
                    self.assertEqual(reset.status_code, 200)
                    after = client.get("/api/bootstrap", params={"language": "en"}).json()
                    self.assertEqual(after["device"]["unread_count"], 3)

                    # Signing out and re-entering creates a fresh disposable
                    # workspace instead of reopening someone else's guest data.
                    client.post("/auth/logout")
                    self.assertEqual(client.post("/auth/demo").status_code, 200)
                    other = client.get("/api/auth/status").json()
                    self.assertNotEqual(other["user"]["id"], authed["user"]["id"])
        finally:
            llm._cache = None

    def test_email_code_creates_a_verified_personal_account(self) -> None:
        with (
            mock.patch.object(config, "OTP_DEBUG", True),
            mock.patch.object(config, "IS_PRODUCTION", False),
            mock.patch.object(config, "OTP_RESEND_SECONDS", 0),
            mock.patch.object(config, "SEED_DEMO", False),
        ):
            with TestClient(create_app(self.db_path)) as client:
                status = client.get("/api/auth/status").json()
                self.assertTrue(status["email_code"])
                self.assertFalse(status["authenticated"])

                start = client.post(
                    "/auth/email/start", json={"email": "Solomon@Example.com"}
                )
                self.assertEqual(start.status_code, 200)
                payload = start.json()
                self.assertEqual(payload["email"], "solomon@example.com")
                self.assertEqual(payload["channel"], "email")
                self.assertNotIn("solomon@example.com", payload["masked"])
                code = payload["debug_code"]
                self.assertRegex(code, r"^\d{6}$")

                verified = client.post(
                    "/auth/email/verify",
                    json={"email": "solomon@example.com", "code": code},
                )
                self.assertEqual(verified.status_code, 200)
                verified_payload = verified.json()
                self.assertTrue(verified_payload["needs_name"])
                self.assertEqual(verified_payload["suggested_name"], "Solomon")
                token = verified_payload["registration_token"]
                self.assertFalse(
                    client.get("/api/auth/status").json()["authenticated"]
                )

                registered = client.post(
                    "/auth/register",
                    json={
                        "registration_token": token,
                        "name": "  Solomon   Mukisa ",
                    },
                )
                self.assertEqual(registered.status_code, 200)
                cookie = registered.headers.get("set-cookie", "").lower()
                self.assertIn("httponly", cookie)
                self.assertIn("samesite=lax", cookie)

                status = client.get("/api/auth/status").json()
                self.assertTrue(status["authenticated"])
                self.assertEqual(status["user"]["name"], "Solomon Mukisa")
                self.assertEqual(status["user"]["first_name"], "Solomon")
                user_id = status["user"]["id"]

                boot = client.get("/api/bootstrap").json()
                self.assertEqual(boot["user"]["name"], "Solomon Mukisa")
                self.assertEqual(boot["messages"], [])
                self.assertEqual(boot["device"]["unread_count"], 0)

                # The same verified address signs straight back in, with no
                # duplicate account and no second name prompt.
                logout = client.post("/auth/logout")
                self.assertEqual(logout.status_code, 200)
                self.assertFalse(
                    client.get("/api/auth/status").json()["authenticated"]
                )

                again = client.post(
                    "/auth/email/start", json={"email": "solomon@example.com"}
                )
                self.assertEqual(again.status_code, 200)
                second_code = again.json()["debug_code"]
                second_verify = client.post(
                    "/auth/email/verify",
                    json={"email": "solomon@example.com", "code": second_code},
                )
                self.assertEqual(second_verify.status_code, 200)
                self.assertTrue(second_verify.json()["authenticated"])
                self.assertEqual(second_verify.json()["user"]["id"], user_id)
                self.assertNotIn("needs_name", second_verify.json())

                users = db.fetchall("SELECT email, email_verified FROM users")
                self.assertEqual(len(users), 1)
                self.assertEqual(users[0]["email_verified"], 1)

    def test_email_code_rejects_wrong_expired_and_reused_values(self) -> None:
        with (
            mock.patch.object(config, "OTP_DEBUG", True),
            mock.patch.object(config, "IS_PRODUCTION", False),
            mock.patch.object(config, "OTP_RESEND_SECONDS", 0),
            mock.patch.object(config, "OTP_MAX_ATTEMPTS", 4),
        ):
            with TestClient(create_app(self.db_path)) as client:
                start = client.post(
                    "/auth/email/start", json={"email": "codes@example.com"}
                )
                self.assertEqual(start.status_code, 200)
                code = start.json()["debug_code"]
                wrong = "000000" if code != "000000" else "111111"

                rejected = client.post(
                    "/auth/email/verify",
                    json={"email": "codes@example.com", "code": wrong},
                )
                self.assertEqual(rejected.status_code, 400)
                self.assertIn("match", rejected.json()["detail"].lower())

                accepted = client.post(
                    "/auth/email/verify",
                    json={"email": "codes@example.com", "code": code},
                )
                self.assertEqual(accepted.status_code, 200)
                self.assertTrue(accepted.json()["needs_name"])

                reused = client.post(
                    "/auth/email/verify",
                    json={"email": "codes@example.com", "code": code},
                )
                self.assertEqual(reused.status_code, 400)
                self.assertIn("no longer valid", reused.json()["detail"].lower())

                expired_start = client.post(
                    "/auth/email/start", json={"email": "expired@example.com"}
                )
                self.assertEqual(expired_start.status_code, 200)
                expired_code = expired_start.json()["debug_code"]
                db.execute(
                    "UPDATE verification_codes SET expires_at = ? "
                    "WHERE destination = ? AND consumed_at IS NULL",
                    ("2000-01-01T00:00:00+00:00", "expired@example.com"),
                )
                expired = client.post(
                    "/auth/email/verify",
                    json={"email": "expired@example.com", "code": expired_code},
                )
                self.assertEqual(expired.status_code, 400)
                self.assertIn("expired", expired.json()["detail"].lower())

                # The name token is single-use as well.
                register_start = client.post(
                    "/auth/email/start", json={"email": "once@example.com"}
                )
                once_code = register_start.json()["debug_code"]
                once_verify = client.post(
                    "/auth/email/verify",
                    json={"email": "once@example.com", "code": once_code},
                )
                token = once_verify.json()["registration_token"]
                first = client.post(
                    "/auth/register",
                    json={"registration_token": token, "name": "Once Only"},
                )
                self.assertEqual(first.status_code, 200)
                second = client.post(
                    "/auth/register",
                    json={"registration_token": token, "name": "Once Only"},
                )
                self.assertEqual(second.status_code, 400)
                self.assertIn("expired", second.json()["detail"].lower())

    def test_email_verification_fails_closed_without_smtp(self) -> None:
        with (
            mock.patch.object(config, "OTP_DEBUG", False),
            mock.patch.object(config, "IS_PRODUCTION", True),
            mock.patch.object(config, "EMAIL_PROVIDER", "auto"),
            mock.patch.object(config, "SMTP_HOST", ""),
            mock.patch.object(config, "SMTP_FROM", ""),
            mock.patch.object(config, "SMTP_USER", ""),
            mock.patch.object(config, "SMTP_PASSWORD", ""),
            mock.patch.object(config, "BREVO_API_KEY", ""),
            mock.patch.object(config, "EMAIL_FROM", ""),
        ):
            with TestClient(create_app(self.db_path)) as client:
                status = client.get("/api/auth/status").json()
                self.assertFalse(status["email_code"])
                response = client.post(
                    "/auth/email/start", json={"email": "person@example.com"}
                )
                self.assertEqual(response.status_code, 503)
                self.assertIn(
                    "not configured", response.json()["detail"].lower()
                )

    def test_email_provider_selection_prefers_brevo_and_respects_override(self) -> None:
        with (
            mock.patch.object(config, "EMAIL_PROVIDER", "auto"),
            mock.patch.object(config, "BREVO_API_KEY", "brevo-key"),
            mock.patch.object(config, "EMAIL_FROM", "codes@example.com"),
            mock.patch.object(config, "SMTP_HOST", "smtp.example.com"),
        ):
            self.assertEqual(verification.selected_email_provider(), "brevo")
            self.assertTrue(verification.email_configured())
        with (
            mock.patch.object(config, "EMAIL_PROVIDER", "smtp"),
            mock.patch.object(config, "BREVO_API_KEY", "brevo-key"),
            mock.patch.object(config, "EMAIL_FROM", "codes@example.com"),
            mock.patch.object(config, "SMTP_HOST", "smtp.example.com"),
        ):
            self.assertEqual(verification.selected_email_provider(), "smtp")
        with (
            mock.patch.object(config, "EMAIL_PROVIDER", "brevo"),
            mock.patch.object(config, "BREVO_API_KEY", ""),
            mock.patch.object(config, "EMAIL_FROM", "codes@example.com"),
            mock.patch.object(config, "SMTP_HOST", "smtp.example.com"),
        ):
            self.assertIsNone(verification.selected_email_provider())
            self.assertFalse(verification.email_configured())
        with (
            mock.patch.object(config, "EMAIL_PROVIDER", "pigeon"),
            mock.patch.object(config, "BREVO_API_KEY", "brevo-key"),
            mock.patch.object(config, "EMAIL_FROM", "codes@example.com"),
            mock.patch.object(config, "SMTP_HOST", "smtp.example.com"),
        ):
            self.assertIsNone(verification.selected_email_provider())

    def test_brevo_email_delivery_uses_https_api_without_leaking_code(self) -> None:
        captured: dict = {}

        class FakeResponse:
            status_code = 201

        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                captured["timeout"] = kwargs.get("timeout")

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *exc) -> bool:
                return False

            async def post(self, url, **kwargs) -> FakeResponse:
                captured["url"] = url
                captured["headers"] = kwargs["headers"]
                captured["payload"] = kwargs["json"]
                return FakeResponse()

        with (
            mock.patch.object(config, "OTP_DEBUG", False),
            mock.patch.object(config, "IS_PRODUCTION", True),
            mock.patch.object(config, "EMAIL_PROVIDER", "auto"),
            mock.patch.object(config, "BREVO_API_KEY", "brevo-test-key"),
            mock.patch.object(config, "EMAIL_FROM", "codes@example.com"),
            mock.patch.object(config, "SMTP_HOST", "smtp.example.com"),
            mock.patch.object(config, "SMTP_FROM", "smtp@example.com"),
            mock.patch.object(config, "OTP_RESEND_SECONDS", 0),
            mock.patch.object(config, "SEED_DEMO", False),
            mock.patch.object(verification.httpx, "AsyncClient", FakeClient),
        ):
            with TestClient(create_app(self.db_path)) as client:
                status = client.get("/api/auth/status").json()
                self.assertTrue(status["email_code"])
                start = client.post(
                    "/auth/email/start", json={"email": "Person@Example.com"}
                )
                self.assertEqual(start.status_code, 200)
                self.assertEqual(start.json()["masked"], "pe••••@example.com")
                self.assertNotIn("debug_code", start.json())

        self.assertEqual(captured["url"], verification.BREVO_API_URL)
        self.assertEqual(captured["headers"]["api-key"], "brevo-test-key")
        self.assertEqual(captured["payload"]["sender"]["email"], "codes@example.com")
        self.assertEqual(captured["payload"]["sender"]["name"], "Solizac AI")
        self.assertEqual(
            captured["payload"]["to"], [{"email": "person@example.com"}]
        )
        body = captured["payload"]["textContent"]
        match = re.search(r"\b(\d{6})\b", body)
        self.assertIsNotNone(match)
        code = match.group(1)
        self.assertNotIn(code, start.text)
        self.assertIn(code, captured["payload"]["htmlContent"])

    def test_brevo_failure_deletes_code_and_returns_generic_error(self) -> None:
        class FakeResponse:
            status_code = 401

        class FakeClient:
            def __init__(self, *args, **kwargs) -> None:
                pass

            async def __aenter__(self) -> "FakeClient":
                return self

            async def __aexit__(self, *exc) -> bool:
                return False

            async def post(self, url, **kwargs) -> FakeResponse:
                return FakeResponse()

        with (
            mock.patch.object(config, "OTP_DEBUG", False),
            mock.patch.object(config, "IS_PRODUCTION", True),
            mock.patch.object(config, "EMAIL_PROVIDER", "brevo"),
            mock.patch.object(config, "BREVO_API_KEY", "bad-key"),
            mock.patch.object(config, "EMAIL_FROM", "codes@example.com"),
            mock.patch.object(config, "OTP_RESEND_SECONDS", 0),
            mock.patch.object(verification.httpx, "AsyncClient", FakeClient),
        ):
            with TestClient(create_app(self.db_path)) as client:
                failed = client.post(
                    "/auth/email/start", json={"email": "person@example.com"}
                )
                self.assertEqual(failed.status_code, 503)
                detail = failed.json()["detail"].lower()
                self.assertIn("email delivery settings", detail)
                self.assertNotIn("brevo", detail)
                rows = db.fetchall(
                    "SELECT id FROM verification_codes WHERE destination = ?",
                    ("person@example.com",),
                )
                self.assertEqual(rows, [])

    def test_production_hides_api_docs(self) -> None:
        with mock.patch.object(config, "IS_PRODUCTION", True):
            with TestClient(create_app(self.db_path)) as client:
                self.assertEqual(client.get("/docs").status_code, 404)
                self.assertEqual(client.get("/openapi.json").status_code, 404)

    def test_demo_reset_is_disabled_outside_demo_mode(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            self._sign_in(client)
            with mock.patch.object(config, "DEMO_MODE", False):
                response = client.post("/api/demo/reset")
            self.assertEqual(response.status_code, 404)

    def test_reset_restores_the_fictional_demo_data(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            self._sign_in(client)
            boot = client.get("/api/bootstrap").json()
            session_id = boot["session"]["id"]
            client.post(
                "/api/chat",
                json={"session_id": session_id, "message": "Call Mama."},
            )
            reset = client.post("/api/demo/reset")
            self.assertEqual(reset.status_code, 200)
            self.assertTrue(reset.json()["ok"])

            fresh = client.get("/api/bootstrap").json()
            self.assertEqual(fresh["device"]["unread_count"], 3)
            self.assertTrue(fresh["messages"] == [])

    def test_attachment_upload_rejects_oversized_body_before_processing(self) -> None:
        with mock.patch.object(config, "ATTACHMENT_MAX_BYTES", 16):
            with TestClient(create_app(self.db_path)) as client:
                self._sign_in(client)
                boot = client.get("/api/bootstrap").json()
                session_id = boot["session"]["id"]
                response = client.post(
                    f"/api/attachments?session_id={session_id}&filename=notes.txt&language=en",
                    content=b"x" * 17,
                    headers={"Content-Type": "text/plain"},
                )
                self.assertEqual(response.status_code, 413)
                self.assertIn("too large", response.json()["detail"].lower())
                rows = db.fetchall(
                    "SELECT id FROM attachments WHERE session_id = ?", (session_id,)
                )
                self.assertEqual(rows, [])

    def test_attachments_upload_analyse_and_delete(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            self._sign_in(client)
            boot = client.get("/api/bootstrap").json()
            self.assertTrue(boot["attachments"]["enabled"])
            session_id = boot["session"]["id"]

            uploaded = client.post(
                f"/api/attachments?session_id={session_id}&filename=notes.txt&language=en",
                content=b"Small business owners need credit.",
                headers={"Content-Type": "text/plain"},
            )
            self.assertEqual(uploaded.status_code, 200)
            attachment = uploaded.json()["attachment"]
            self.assertEqual(attachment["status"], "ready")

            blocked = client.post(
                f"/api/attachments?session_id={session_id}&filename=notes.exe&language=en",
                content=b"MZfake",
                headers={"Content-Type": "application/octet-stream"},
            )
            self.assertEqual(blocked.status_code, 400)

            answer = client.post(
                "/api/chat",
                json={
                    "session_id": session_id,
                    "message": "Summarise.",
                    "attachment_id": attachment["id"],
                    "cloud_consent": False,
                },
            )
            self.assertEqual(answer.status_code, 200)
            self.assertEqual(answer.json()["type"], "answer")

            deleted = client.delete(f"/api/attachments/{attachment['id']}?session_id={session_id}")
            self.assertEqual(deleted.status_code, 200)
            missing = client.delete(f"/api/attachments/att_missing&session_id={session_id}")
            self.assertEqual(missing.status_code, 404)


class AccountLifecycleTests(unittest.TestCase):
    """The export and deletion promises are tested against two real accounts."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "solizac-account.db"
        db.configure(self.db_path)
        db.init()
        self.user = auth.register_email_user("mine@example.com", "Mine Tester")
        self.other = auth.register_email_user("other@example.com", "Other Tester")
        # Keep the fixture exact: the demo seed is a product feature, not data
        # this test wants to reason about.
        with mock.patch.object(config, "SEED_DEMO", False):
            self.session = auth.ensure_user_session(self.user["id"], "en")
            self.other_session = auth.ensure_user_session(self.other["id"], "en")
        self.token, _expires = auth.create_auth_session(self.user["id"])
        self._seed(self.session["id"], "mine")
        self._seed(self.other_session["id"], "other")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _seed(self, session_id: str, label: str) -> None:
        now = db.now_iso()
        db.execute(
            "INSERT INTO chat_messages (session_id, role, content, created_at) "
            "VALUES (?, 'user', ?, ?)",
            (session_id, f"private {label}", now),
        )
        db.execute(
            "INSERT INTO memories (session_id, text, created_at) VALUES (?, ?, ?)",
            (session_id, f"memory {label}", now),
        )
        db.execute(
            "INSERT INTO notes (session_id, title, body, created_at) "
            "VALUES (?, ?, ?, ?)",
            (session_id, f"note {label}", f"body {label}", now),
        )
        db.execute(
            "INSERT INTO audit (session_id, event, created_at) VALUES (?, 'test.event', ?)",
            (session_id, now),
        )

    def _count(self, table: str, session_id: str) -> int:
        row = db.fetchone(
            f"SELECT COUNT(*) AS n FROM {table} WHERE session_id = ?",
            (session_id,),
        )
        return int(row["n"]) if row else 0

    def test_every_session_scoped_table_is_covered(self) -> None:
        """A future workspace table must join the export/deletion list."""
        conn = db.connect()
        try:
            names = [
                row["name"]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name NOT LIKE 'sqlite_%'"
                )
            ]
            scoped = {
                name
                for name in names
                if any(
                    column["name"] == "session_id"
                    for column in conn.execute(f"PRAGMA table_info({name})")
                )
            }
        finally:
            conn.close()
        self.assertEqual(scoped, set(account.SESSION_TABLES))

    def test_export_is_scoped_and_excludes_security_material(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            client.cookies.set(auth.COOKIE_NAME, self.token)
            response = client.get("/api/account/export")

        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers["content-disposition"])
        payload = response.json()
        self.assertEqual(payload["account"]["email"], "mine@example.com")
        self.assertEqual(len(payload["workspaces"]), 1)
        workspace = payload["workspaces"][0]
        self.assertEqual(workspace["session"]["id"], self.session["id"])
        self.assertEqual(workspace["chat_messages"][0]["content"], "private mine")
        self.assertIn("memory mine", [row["text"] for row in workspace["memories"]])
        self.assertEqual(workspace["notes"][0]["title"], "note mine")

        serialized = json.dumps(payload)
        self.assertNotIn("private other", serialized)
        self.assertNotIn("memory other", serialized)
        self.assertNotIn("token_hash", serialized)
        self.assertNotIn("code_hash", serialized)
        self.assertTrue(payload["sign_in_methods"])

    def test_delete_erases_every_owned_table_and_clears_cookie(self) -> None:
        before = {
            table: self._count(table, self.other_session["id"])
            for table in account.SESSION_TABLES
        }
        now = db.now_iso()
        db.execute(
            "INSERT INTO verification_codes "
            "(id, channel, destination, code_hash, created_at, expires_at) "
            "VALUES ('vc_test', 'email', 'mine@example.com', 'hash', ?, ?)",
            (now, now),
        )
        db.execute(
            "INSERT INTO pending_registrations "
            "(token_hash, channel, destination, created_at, expires_at) "
            "VALUES ('pr_test', 'email', 'mine@example.com', ?, ?)",
            (now, now),
        )
        db.execute(
            "UPDATE users SET phone = '+254700000000' WHERE id = ?",
            (self.user["id"],),
        )
        db.execute(
            "INSERT INTO verification_codes "
            "(id, channel, destination, code_hash, created_at, expires_at) "
            "VALUES ('vc_phone', 'sms', '+254700000000', 'hash', ?, ?)",
            (now, now),
        )

        with TestClient(create_app(self.db_path)) as client:
            client.cookies.set(auth.COOKIE_NAME, self.token)
            response = client.request(
                "DELETE", "/api/account", json={"confirm": "Supprimer"}
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()["deleted"])
            status = client.get("/api/auth/status").json()

        self.assertFalse(status["authenticated"])
        self.assertIsNone(
            db.fetchone("SELECT id FROM users WHERE id = ?", (self.user["id"],))
        )
        self.assertIsNotNone(
            db.fetchone("SELECT id FROM users WHERE id = ?", (self.other["id"],))
        )
        self.assertEqual(
            db.fetchone(
                "SELECT COUNT(*) AS n FROM sessions WHERE user_id = ?",
                (self.user["id"],),
            )["n"],
            0,
        )
        self.assertEqual(
            db.fetchone(
                "SELECT COUNT(*) AS n FROM sessions WHERE user_id = ?",
                (self.other["id"],),
            )["n"],
            1,
        )
        for table in account.SESSION_TABLES:
            self.assertEqual(self._count(table, self.session["id"]), 0, table)
            self.assertEqual(
                self._count(table, self.other_session["id"]), before[table], table
            )
        self.assertEqual(
            db.fetchone(
                "SELECT COUNT(*) AS n FROM auth_sessions WHERE user_id = ?",
                (self.user["id"],),
            )["n"],
            0,
        )
        self.assertEqual(
            db.fetchone(
                "SELECT COUNT(*) AS n FROM user_identities WHERE user_id = ?",
                (self.user["id"],),
            )["n"],
            0,
        )
        self.assertEqual(
            db.fetchone(
                "SELECT COUNT(*) AS n FROM verification_codes "
                "WHERE destination = 'mine@example.com'"
            )["n"],
            0,
        )
        self.assertEqual(
            db.fetchone(
                "SELECT COUNT(*) AS n FROM verification_codes "
                "WHERE destination = '+254700000000'"
            )["n"],
            0,
        )
        self.assertEqual(
            db.fetchone(
                "SELECT COUNT(*) AS n FROM pending_registrations "
                "WHERE destination = 'mine@example.com'"
            )["n"],
            0,
        )

    def test_delete_requires_a_typed_confirmation(self) -> None:
        with TestClient(create_app(self.db_path)) as client:
            client.cookies.set(auth.COOKIE_NAME, self.token)
            refused = client.request(
                "DELETE", "/api/account", json={"confirm": "please"}
            )
            self.assertEqual(refused.status_code, 400)
            self.assertIsNotNone(
                db.fetchone("SELECT id FROM users WHERE id = ?", (self.user["id"],))
            )
            self.assertEqual(self._count("chat_messages", self.session["id"]), 1)

        with TestClient(create_app(self.db_path)) as client:
            self.assertEqual(client.get("/api/account/export").status_code, 401)
            self.assertEqual(
                client.request(
                    "DELETE", "/api/account", json={"confirm": "DELETE"}
                ).status_code,
                401,
            )


class BackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "solizac-backup.db"
        self.backups = Path(self._tmp.name) / "backups"
        db.configure(self.db_path)
        db.init()
        self.user = auth.register_email_user("backup@example.com", "Backup Tester")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_backup_restore_round_trip(self) -> None:
        target = backup.create_backup(self.db_path, self.backups, keep=2)
        backup.verify_backup(target)
        self.assertTrue(target.is_file())

        db.execute(
            "UPDATE users SET name = 'Changed' WHERE id = ?", (self.user["id"],)
        )
        self.assertEqual(
            db.fetchone("SELECT name FROM users WHERE id = ?", (self.user["id"],))[
                "name"
            ],
            "Changed",
        )

        safety = backup.restore_backup(target, self.db_path)
        restored = db.fetchone(
            "SELECT name FROM users WHERE id = ?", (self.user["id"],)
        )
        self.assertEqual(restored["name"], "Backup Tester")
        self.assertTrue(safety.is_file())
        backup.verify_backup(safety)

    def test_retention_and_corrupt_backup_detection(self) -> None:
        for _ in range(3):
            backup.create_backup(self.db_path, self.backups, keep=2)
        kept = list(self.backups.glob("*.db"))
        self.assertEqual(len(kept), 2)

        corrupt = self.backups / "corrupt.db"
        corrupt.write_text("not a sqlite database", encoding="utf-8")
        with self.assertRaises(backup.BackupError):
            backup.verify_backup(corrupt)
        with self.assertRaises(backup.BackupError):
            backup.create_backup(self.backups / "missing.db", self.backups)


def _load_preflight_module():
    name = "solizac_preflight"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[2] / "scripts" / "preflight.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class PreflightTests(unittest.TestCase):
    """The deployment preflight never prints secrets and catches launch blockers."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.preflight = _load_preflight_module()
        self.base = {
            "IS_PRODUCTION": True,
            "ENV": "production",
            "PUBLIC_URL": "https://solizac.example.com",
            "COOKIE_SECURE": True,
            "SEED_DEMO": False,
            "DEMO_MODE": False,
            "DEMO_ACCESS": False,
            "DEV_LOGIN": False,
            "OTP_DEBUG": False,
            "DB_PATH": self.root / "data" / "solizac.db",
            "BACKUP_ENABLED": True,
            "BACKUP_DIR": self.root / "backups",
            "BACKUP_KEEP": 7,
            "BACKUP_INTERVAL_HOURS": 24.0,
            "EMAIL_PROVIDER": "auto",
            "BREVO_API_KEY": "test-brevo-key",
            "EMAIL_FROM": "codes@example.com",
            "SMTP_HOST": "",
            "SMTP_FROM": "",
            "SMTP_USER": "",
            "SMTP_PASSWORD": "",
            "SMTP_SSL": False,
            "SMTP_STARTTLS": False,
            "SMTP_PORT": 587,
            "CONTACT_EMAIL": "support@example.com",
            "PROVIDER": "gemini",
            "GEMINI_API_KEY": "test-gemini-key",
            "GEMINI_EXTRA_KEYS": (),
            "GEMINI_MODEL": "gemini-3.8-flash",
            "GEMINI_MODEL_FALLBACKS": ("gemini-3.6-flash",),
            "SOLIZAC_API_URL": "https://api.example.com",
            "SOLIZAC_API_KEY": "",
            "OLLAMA_URL": "http://127.0.0.1:11434",
            "GOOGLE_CLIENT_ID": "",
            "GOOGLE_CLIENT_SECRET": "",
            "OPERATOR_TOKEN": "o" * 32,
        }

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, env_overrides: dict[str, str] | None = None, **overrides):
        values = {**self.base, **overrides}
        env = {
            "RENDER": "",
            "RENDER_SERVICE_ID": "",
            "RENDER_EXTERNAL_URL": "",
            "SOLIZAC_SMTP_SSL": "0",
            "SOLIZAC_SMTP_STARTTLS": "1",
        }
        if env_overrides:
            env.update(env_overrides)
        with (
            mock.patch.multiple(config, **values),
            mock.patch.dict(os.environ, env),
        ):
            checks = self.preflight.run_checks()
        by_name = {check.name: check for check in checks}
        return by_name, self.preflight.summarize(checks)

    def test_ready_configuration_passes_without_printing_secrets(self) -> None:
        checks, report = self._run()
        self.assertTrue(report["ok"])
        self.assertEqual(report["summary"]["failed"], 0)
        self.assertEqual(report["summary"]["warnings"], 0)
        self.assertEqual(checks["email_delivery"].status, "pass")
        self.assertIn("Brevo", checks["email_delivery"].detail)
        rendered = self.preflight.render_text(list(checks.values()))
        serialized = json.dumps(report) + rendered
        self.assertNotIn("test-brevo-key", serialized)
        self.assertNotIn("test-gemini-key", serialized)

    def test_launch_blockers_fail_preflight(self) -> None:
        checks, report = self._run(
            IS_PRODUCTION=False,
            ENV="development",
            PUBLIC_URL="http://localhost:8765",
            COOKIE_SECURE=False,
            EMAIL_PROVIDER="brevo",
            BREVO_API_KEY="",
            PROVIDER="gemini",
            GEMINI_API_KEY="",
            GOOGLE_CLIENT_ID="client-only",
            GOOGLE_CLIENT_SECRET="",
            CONTACT_EMAIL="",
            OPERATOR_TOKEN="tiny-op-token",
        )
        self.assertFalse(report["ok"])
        for name in (
            "environment",
            "public_url",
            "session_cookie",
            "email_delivery",
            "contact_email",
            "teacher",
            "google_signin",
        ):
            self.assertEqual(checks[name].status, "fail", name)
        self.assertEqual(checks["operator_diagnostics"].status, "warn")
        text = self.preflight.render_text(list(checks.values()))
        self.assertIn("NOT READY", text)
        self.assertNotIn("tiny-op-token", json.dumps(report) + text)

    def test_zero_cost_demo_preview_without_email_passes_with_warnings(self) -> None:
        checks, report = self._run(
            env_overrides={"RENDER": "true"},
            BACKUP_ENABLED=False,
            EMAIL_PROVIDER="auto",
            BREVO_API_KEY="",
            EMAIL_FROM="",
            SMTP_HOST="",
            CONTACT_EMAIL="",
            PROVIDER="demo",
            DB_PATH=self.root / "ephemeral" / "solizac.db",
            DEMO_ACCESS=True,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["summary"]["failed"], 0)
        self.assertEqual(checks["email_delivery"].status, "warn")
        self.assertEqual(checks["contact_email"].status, "warn")
        self.assertEqual(checks["demo_access"].status, "warn")
        self.assertEqual(checks["teacher"].status, "warn")

        mismatch, mismatch_report = self._run(DEMO_ACCESS=True, PROVIDER="gemini")
        self.assertFalse(mismatch_report["ok"])
        self.assertEqual(mismatch["demo_access"].status, "fail")

    def test_free_preview_on_render_warns_instead_of_blocking(self) -> None:
        checks, report = self._run(
            env_overrides={"RENDER": "true"},
            BACKUP_ENABLED=False,
            EMAIL_PROVIDER="smtp",
            BREVO_API_KEY="",
            EMAIL_FROM="codes@gmail.com",
            SMTP_HOST="smtp.gmail.com",
            SMTP_PORT=587,
            SMTP_STARTTLS=True,
            PROVIDER="demo",
            DB_PATH=self.root / "ephemeral" / "solizac.db",
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["summary"]["failed"], 0)
        for name in ("persistent_disk", "backups", "email_delivery", "teacher"):
            self.assertEqual(checks[name].status, "warn", name)


def _load_health_module():
    name = "solizac_check_health"
    if name in sys.modules:
        return sys.modules[name]
    path = Path(__file__).resolve().parents[2] / "scripts" / "check_health.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class HealthCheckTests(unittest.TestCase):
    """The external health script catches degraded JSON, not just HTTP 200."""

    def setUp(self) -> None:
        self.health = _load_health_module()
        self.healthy_payload = {
            "status": "ok",
            "teacher": {
                "status": "teacher",
                "online": True,
                "cloud": True,
                "fallback": False,
                "multi_model": True,
            },
            "auth": {"email_code": True, "google": False, "demo_access": True},
        }

    def test_health_url_normalizes_and_rejects_invalid_schemes(self) -> None:
        self.assertEqual(
            self.health.health_url("https://solizac.example.com/"),
            "https://solizac.example.com/api/health",
        )
        self.assertEqual(
            self.health.health_url("https://solizac.example.com/api/health"),
            "https://solizac.example.com/api/health",
        )
        for bad in ("solizac.example.com", "ftp://solizac.example.com", ""):
            with self.assertRaises(ValueError):
                self.health.health_url(bad)

    def test_evaluation_requires_ok_status_and_optional_configuration(self) -> None:
        healthy, detail = self.health.evaluate_payload(self.healthy_payload)
        self.assertTrue(healthy)
        self.assertIn("healthy", detail)

        healthy, _ = self.health.evaluate_payload(
            self.healthy_payload, require_email=True, require_teacher=True
        )
        self.assertTrue(healthy)

        degraded = {
            "status": "degraded",
            "teacher": {
                "status": "degraded",
                "online": False,
                "cloud": True,
                "fallback": True,
            },
            "auth": {"email_code": True},
        }
        healthy, detail = self.health.evaluate_payload(degraded)
        self.assertFalse(healthy)
        self.assertIn("unhealthy", detail)
        self.assertIn("degraded", detail)

        demo = {
            "status": "ok",
            "teacher": {
                "status": "demo",
                "online": False,
                "cloud": False,
                "fallback": False,
            },
            "auth": {"email_code": False},
        }
        healthy, _ = self.health.evaluate_payload(demo)
        self.assertTrue(healthy)
        healthy, detail = self.health.evaluate_payload(demo, require_teacher=True)
        self.assertFalse(healthy)
        self.assertIn("hosted teacher", detail)
        healthy, detail = self.health.evaluate_payload(demo, require_email=True)
        self.assertFalse(healthy)
        self.assertIn("email sign-in", detail)
        healthy, _ = self.health.evaluate_payload(["not", "an", "object"])
        self.assertFalse(healthy)

    def test_cli_exit_codes_and_json_output(self) -> None:
        stdout = io.StringIO()
        with (
            mock.patch.object(
                self.health, "fetch_health", return_value=self.healthy_payload
            ),
            contextlib.redirect_stdout(stdout),
        ):
            code = self.health.main(["https://solizac.example.com"])
        self.assertEqual(code, 0)
        self.assertIn("OK:", stdout.getvalue())

        stdout = io.StringIO()
        with (
            mock.patch.object(
                self.health, "fetch_health", return_value=self.healthy_payload
            ),
            contextlib.redirect_stdout(stdout),
        ):
            code = self.health.main(
                ["https://solizac.example.com", "--require-email", "--json"]
            )
        self.assertEqual(code, 0)
        report = json.loads(stdout.getvalue())
        self.assertTrue(report["ok"])
        self.assertEqual(report["auth"]["email_code"], True)
        self.assertEqual(report["auth"]["demo_access"], True)
        self.assertEqual(report["teacher"]["status"], "teacher")

        degraded = {**self.healthy_payload, "status": "degraded"}
        stdout = io.StringIO()
        with (
            mock.patch.object(self.health, "fetch_health", return_value=degraded),
            contextlib.redirect_stdout(stdout),
        ):
            code = self.health.main(["https://solizac.example.com"])
        self.assertEqual(code, 1)
        self.assertIn("FAIL:", stdout.getvalue())

        stderr = io.StringIO()
        with (
            mock.patch.object(self.health, "fetch_health", side_effect=OSError("down")),
            contextlib.redirect_stderr(stderr),
        ):
            code = self.health.main(["https://solizac.example.com"])
        self.assertEqual(code, 2)
        self.assertIn("could not reach", stderr.getvalue())

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.health.main(["not-a-url"])
        self.assertEqual(code, 2)
        self.assertIn("Config error", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
