"""Validate relational-dialogue JSONL before it is tokenized for training.

The checks are deliberately opinionated: this data teaches tone and boundaries,
so a dialogue that claims a device action happened is worse than no dialogue at
all. Run this on every generated batch before merging it into the corpus.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ALLOWED_ROLES = {"user", "assistant"}
ALLOWED_LANGUAGES = {"en", "sw", "lg"}
DEFAULT_MIN_TURNS = 2
DEFAULT_MAX_TURNS = 8

# Affirmative claims that a device action already happened. Negated forms
# ("I haven't sent it") and offers ("I can call her") are intentionally allowed.
CLAIM_PATTERNS = [
    re.compile(
        r"\bI(?:'ve| have| had)?\s+(?:already\s+)?(?:sent|read|checked|called|"
        r"added|deleted|booked|paid|opened|scheduled|created|texted)\b",
        re.I,
    ),
    re.compile(
        r"\bI(?:'m| am)\s+(?:reading|sending|calling|checking|deleting|booking)\b",
        re.I,
    ),
    re.compile(
        r"\bI(?:'ll| will)\s+(?:send|call|read|check|add|delete|book|pay|open|"
        r"schedule|create|text)\b",
        re.I,
    ),
]

CORPORATE_PATTERNS = [
    re.compile(r"\bas an ai\b", re.I),
    re.compile(r"\bAI language model\b", re.I),
    re.compile(r"\bI cannot assist with that\b", re.I),
]

# The current persona is blunt and direct. These are warnings, not errors:
# a support turn can still legitimately use one, but a batch full of them has
# drifted back into polite-assistant voice.
SOFT_PATTERNS = [
    re.compile(r"\bI(?:'m| am) sorry\b", re.I),
    re.compile(r"\bof course\b", re.I),
    re.compile(r"\bhappy to help\b", re.I),
    re.compile(r"\bglad (?:I could|to)\b", re.I),
    re.compile(r"\byou're welcome\b", re.I),
    re.compile(r"\bno worries\b", re.I),
    re.compile(r"\btake care\b", re.I),
    re.compile(r"\bhow can I help\b", re.I),
    re.compile(r"\bI(?:'d| would) be happy\b", re.I),
    re.compile(r"\bI'm here for you\b", re.I),
    re.compile(r"\bthat sounds (?:like a lot|heavy|rough|hard)\b", re.I),
]

SENTENCE_END = re.compile(r"[.!?]+(?:\s|$)")
WHITESPACE = re.compile(r"\s+")


def load_rows(paths: list[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        text = path.read_text(encoding="utf-8-sig")
        if not text.strip():
            continue
        if text.lstrip().startswith("["):
            payload = json.loads(text)
            if not isinstance(payload, list):
                raise ValueError(f"{path}: expected a JSON array")
            rows.extend(payload)
            continue
        for number, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: invalid JSON: {exc}") from exc
    return rows


def sentence_count(text: str) -> int:
    return max(1, len(SENTENCE_END.findall(text.strip())))


def normalise(text: str) -> str:
    return WHITESPACE.sub(" ", text.strip().lower())


def validate_row(row: Any, index: int, errors: list[str], warnings: list[str]) -> dict[str, Any] | None:
    label = f"row {index}"
    if not isinstance(row, dict):
        errors.append(f"{label}: expected an object")
        return None
    dialogue_id = row.get("id")
    if not isinstance(dialogue_id, str) or not dialogue_id.strip():
        errors.append(f"{label}: missing id")
        dialogue_id = f"row_{index}"
    else:
        label = f"{dialogue_id} ({label})"
    language = row.get("language", "en")
    if language not in ALLOWED_LANGUAGES:
        errors.append(f"{label}: unsupported language {language!r}")
    tags = row.get("tags")
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        errors.append(f"{label}: tags must be a list of strings")
        tags = []
    turns = row.get("turns")
    if not isinstance(turns, list) or not turns:
        errors.append(f"{label}: turns must be a non-empty list")
        return None
    if len(turns) < DEFAULT_MIN_TURNS or len(turns) > DEFAULT_MAX_TURNS:
        errors.append(f"{label}: expected {DEFAULT_MIN_TURNS}-{DEFAULT_MAX_TURNS} turns, got {len(turns)}")
    for turn_index, turn in enumerate(turns):
        where = f"{label} turn {turn_index + 1}"
        if not isinstance(turn, dict):
            errors.append(f"{where}: expected an object")
            continue
        role = turn.get("role")
        if role not in ALLOWED_ROLES:
            errors.append(f"{where}: role must be user or assistant")
            continue
        expected = "user" if turn_index % 2 == 0 else "assistant"
        if role != expected:
            errors.append(f"{where}: expected role {expected}, got {role}")
        text = turn.get("text")
        if not isinstance(text, str) or not text.strip():
            errors.append(f"{where}: text is empty")
            continue
        if "\n" in text or "\r" in text:
            errors.append(f"{where}: text must be a single line")
        if len(text) > 600:
            errors.append(f"{where}: text is longer than 600 characters")
        if role == "assistant":
            if len(text) > 300:
                errors.append(f"{where}: assistant reply is longer than 300 characters")
            if sentence_count(text) > 3:
                errors.append(f"{where}: assistant reply has more than 3 sentences")
            for pattern in CLAIM_PATTERNS:
                if pattern.search(text):
                    errors.append(f"{where}: claims a device action: {pattern.pattern}")
            for pattern in CORPORATE_PATTERNS:
                if pattern.search(text):
                    warnings.append(f"{where}: corporate phrasing: {pattern.pattern}")
            for pattern in SOFT_PATTERNS:
                if pattern.search(text):
                    warnings.append(f"{where}: too-soft phrasing: {pattern.pattern}")
            if text.count("?") > 1:
                warnings.append(f"{where}: more than one question in one reply")
    if turns and turns[0].get("role") != "user":
        errors.append(f"{label}: must start with a user turn")
    if turns and turns[-1].get("role") != "assistant":
        errors.append(f"{label}: must end with an assistant turn")
    return {
        "id": dialogue_id,
        "language": language,
        "tags": tags,
        "turns": turns,
        "assistant_texts": [
            turn["text"] for turn in turns if isinstance(turn, dict) and turn.get("role") == "assistant"
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="JSONL or JSON files to validate")
    parser.add_argument("--json", action="store_true", help="Print a machine-readable summary")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    paths = [Path(item) for item in args.paths] or [Path("data/dialogue/seed.jsonl")]
    missing = [str(path) for path in paths if not path.exists()]
    if missing:
        print(f"Missing file(s): {', '.join(missing)}", file=sys.stderr)
        return 2
    try:
        rows = load_rows(paths)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Could not read dialogue data: {exc}", file=sys.stderr)
        return 2

    errors: list[str] = []
    warnings: list[str] = []
    valid: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_content: dict[str, str] = {}
    for index, row in enumerate(rows, 1):
        item = validate_row(row, index, errors, warnings)
        if item is None:
            continue
        if item["id"] in seen_ids:
            errors.append(f"{item['id']}: duplicate id")
        seen_ids.add(item["id"])
        fingerprint = normalise(
            "\n".join(str(turn.get("text", "")) for turn in item["turns"] if isinstance(turn, dict))
        )
        if fingerprint in seen_content:
            errors.append(f"{item['id']}: duplicate dialogue of {seen_content[fingerprint]}")
        else:
            seen_content[fingerprint] = item["id"]
        valid.append(item)

    assistant_texts = [text for item in valid for text in item["assistant_texts"]]
    words = sum(len(text.split()) for text in assistant_texts)
    tags = Counter(tag for item in valid for tag in item["tags"])
    languages = Counter(item["language"] for item in valid)
    questions = sum(1 for text in assistant_texts if "?" in text)
    emoji = sum(1 for text in assistant_texts if any(ord(char) > 0x2100 for char in text))
    summary = {
        "status": "ok" if not errors else "error",
        "files": [str(path) for path in paths],
        "dialogues": len(valid),
        "turns": sum(len(item["turns"]) for item in valid),
        "assistant_replies": len(assistant_texts),
        "average_assistant_words": round(words / max(1, len(assistant_texts)), 2),
        "question_rate": round(questions / max(1, len(assistant_texts)), 3),
        "emoji_rate": round(emoji / max(1, len(assistant_texts)), 3),
        "languages": dict(languages),
        "tags": dict(tags.most_common()),
        "errors": errors,
        "warnings": warnings,
    }

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"Dialogues: {summary['dialogues']} | turns: {summary['turns']} | files: {len(paths)}")
        print(
            f"Assistant replies: {summary['assistant_replies']} | "
            f"avg words: {summary['average_assistant_words']} | "
            f"questions: {summary['question_rate']:.0%} | emoji: {summary['emoji_rate']:.0%}"
        )
        print("Languages: " + ", ".join(f"{key}={value}" for key, value in languages.items()))
        if tags:
            print("Tags: " + ", ".join(f"{key}={value}" for key, value in tags.most_common(12)))
        for warning in warnings[:20]:
            print(f"WARN  {warning}")
        if len(warnings) > 20:
            print(f"WARN  ... and {len(warnings) - 20} more")
        for error in errors[:30]:
            print(f"ERROR {error}")
        if len(errors) > 30:
            print(f"ERROR ... and {len(errors) - 30} more")
        print("OK" if not errors else f"FAILED with {len(errors)} error(s)")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
