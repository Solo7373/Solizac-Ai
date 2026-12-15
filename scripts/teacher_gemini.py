"""Generate Solizac relational dialogue batches with the Gemini teacher.

Same data contract as the ChatGPT teacher: one JSON object per line, alternating
``user`` / ``assistant`` turns starting with a user turn and ending with an
assistant turn. Assistant replies stay short and blunt.

This calls the Gemini ``generateContent`` REST endpoint with ``httpx`` (no extra
SDK install required beyond the existing prototype dependencies), so the teacher
is interchangeable with the ChatGPT teacher in the distillation loop.

Environment:
    GEMINI_API_KEY  - required teacher key.
    GEMINI_MODEL    - optional, default ``gemini-3.8-flash``.
    GEMINI_BASE_URL - optional, default
                      ``https://generativelanguage.googleapis.com/v1beta``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import httpx

DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
ENDPOINT = "{base}/models/{model}:generateContent"

SYSTEM_INSTRUCTION = (
    "You are the teacher for Solizac, a local-first personal assistant for a young "
    "Ugandan student and small business owner named Joan. Solizac is blunt, dry, "
    "direct and a little rude - never cruel, never corporate. It can help with "
    "messages, replies, reminders, notes, calls and WhatsApp, but it never claims a "
    "device action without permission. The target voice is short and direct: answer "
    "first, then at most one useful question. No customer-service warmth. Never use "
    "phrases like \"I'm happy to help\", \"of course\", \"I'm sorry to hear that\", "
    "\"no worries\", \"take care\" or \"how can I help\". A little rude means teasing or "
    "impatience, not insults. Never comment on the user's intelligence, body, family, "
    "identity or worth. No slurs, threats or harassment."
)

JSON_SCHEMA_HINT = (
    "Output a JSON array of exactly the requested number of dialogue objects. "
    "Each object: {\"id\":\"en_gemini_<number>\",\"language\":\"en\",\"tags\":[\"<category>\"],"
    "\"turns\":[{\"role\":\"user\",\"text\":\"...\"},{\"role\":\"assistant\",\"text\":\"...\"}]}. "
    "No markdown, no code fences, no commentary."
)


def teacher_prompt(count: int) -> str:
    return (
        "Create "
        f"{count} short Solizac dialogues as a JSON array. "
        "Categories to draw from: greeting, mood, small_talk, tired, consent, privacy, "
        "boundary, support, multi_turn. Every dialogue must follow the data contract: "
        "2-8 turns, alternating user/assistant, starting with a user turn and ending "
        "with an assistant turn; one line per dialogue; assistant replies of one to "
        "three short sentences, usually under 20 words, at most one question. "
        "For multi_turn dialogues, make the later turns depend on what the user just "
        "said: follow-ups, corrections, clarifications, topic shifts or the assistant's "
        "own earlier questions. Do not make the assistant forget the thread. "
        + JSON_SCHEMA_HINT
    )


def _strip_code_fence(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def call_teacher(
    prompt: str,
    *,
    api_key: str,
    model: str,
    base_url: str,
    timeout: float = 120.0,
) -> str:
    url = ENDPOINT.format(base=base_url.rstrip("/"), model=model)
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.9,
            # Gemini 3.x flash spends part of the budget on hidden "thinking"
            # tokens by default, which can truncate the JSON response. Turn it
            # off; models that do not accept the setting are retried without it.
            "thinkingConfig": {"thinkingBudget": 0},
        },
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
    }
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            response = client.post(
                url,
                headers={"Content-Type": "application/json"},
                params={"key": api_key},
                json=payload,
            )
            if response.status_code == 400 and "thinking" in response.text.lower():
                payload["generationConfig"].pop("thinkingConfig", None)
                response = client.post(
                    url,
                    headers={"Content-Type": "application/json"},
                    params={"key": api_key},
                    json=payload,
                )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        try:
            detail = exc.response.text
        except Exception:  # pragma: no cover - defensive
            detail = ""
        raise RuntimeError(f"Gemini teacher request failed ({exc.response.status_code}): {detail}") from exc
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Gemini teacher returned no candidates: {data}")
    parts = candidates[0].get("content", {}).get("parts") or []
    text = "".join(part.get("text") or "" for part in parts if isinstance(part, dict))
    if not text.strip():
        raise RuntimeError("Gemini teacher returned an empty response.")
    return _strip_code_fence(text)


def generate_dialogues(
    count: int = 50,
    *,
    api_key: str,
    model: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_BASE_URL,
    timeout: float = 120.0,
) -> list[dict[str, Any]]:
    prompt = teacher_prompt(count)
    text = call_teacher(
        prompt, api_key=api_key, model=model, base_url=base_url, timeout=timeout
    )
    payload = json.loads(text)
    if not isinstance(payload, list) or not payload:
        raise ValueError("Gemini teacher did not return a JSON array of dialogues.")
    return [row for row in payload if isinstance(row, dict)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=50, help="Number of dialogues to generate.")
    parser.add_argument("--out", type=str, default="", help="Output JSONL path.")
    parser.add_argument("--model", type=str, default=os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL)
    parser.add_argument("--key", type=str, default="", help="Gemini API key (defaults to GEMINI_API_KEY).")
    parser.add_argument(
        "--base-url",
        type=str,
        default=os.environ.get("GEMINI_BASE_URL") or DEFAULT_BASE_URL,
    )
    args = parser.parse_args(argv)

    api_key = args.key or os.environ.get("GEMINI_API_KEY") or ""
    if not api_key:
        print("GEMINI_API_KEY is not set.", file=sys.stderr)
        return 2

    out_path = Path(args.out) if args.out else Path("data/dialogue/gemini_batch_01.jsonl")
    dialogues = generate_dialogues(
        args.count, api_key=api_key, model=args.model, base_url=args.base_url
    )
    lines = [json.dumps(row, ensure_ascii=False) for row in dialogues]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(dialogues)} Gemini-teacher dialogues to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
