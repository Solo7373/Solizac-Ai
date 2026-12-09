"""Generate a small dialogue evaluation sheet from a checkpoint.

This is intentionally a manual review tool, not a benchmark: a 2.15M model can
learn tone and turn-taking long before it learns facts. Read the replies and ask
whether they sound like the Solizac persona, stay short, and avoid claiming any
device action happened. The current persona is blunt and direct, so the sheet
also flags replies that drift back into polite-assistant voice.

Use ``--context`` to evaluate multi-turn scenarios. Single prompts (``--prompts``)
measure turn behaviour; context scenarios measure whether the model actually
keeps track of earlier turns and follow-ups instead of answering fresh.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import torch
from tokenizers import Tokenizer

from common import load_config, read_json
from model import GPT, GPTConfig

DEFAULT_PROMPTS = [
    "Hi",
    "Good morning",
    "How are you?",
    "Who are you?",
    "I'm tired today",
    "I'm happy today",
    "I'm bored",
    "Tell me a joke",
    "Thanks!",
    "Bye",
    "Can you read my messages?",
    "Did you send it?",
    "How's the weather?",
    "What's new?",
]

DEFAULT_CONTEXT_SCENARIOS: list[list[dict[str, str]]] = [
    [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Morning, Joan. Do you have tasks today or are you just greeting me?"},
        {"role": "user", "content": "I'm tired today"},
        {"role": "assistant", "content": "Vent fast or fix it. What happened?"},
        {"role": "user", "content": "I skipped the gym for a week because my shift changed"},
    ],
    [
        {"role": "user", "content": "What's the weather like in Kampala?"},
        {"role": "assistant", "content": "Hot and humid. Carry water with you."},
        {"role": "user", "content": "And is the road to the market still blocked?"},
    ],
]

SOFT_PATTERNS = [
    re.compile(r"\bI(?:'m| am) sorry\b", re.I),
    re.compile(r"\bof course\b", re.I),
    re.compile(r"\bhappy to help\b", re.I),
    re.compile(r"\bglad (?:I could|to)\b", re.I),
    re.compile(r"\byou're welcome\b", re.I),
    re.compile(r"\bno worries\b", re.I),
    re.compile(r"\btake care\b", re.I),
    re.compile(r"\bthat sounds (?:like|heavy|rough|hard)\b", re.I),
]

CLAIM_PATTERNS = [
    re.compile(
        r"\bI(?:'ve| have| had)?\s+(?:already\s+)?(?:sent|read|checked|called|"
        r"added|deleted|booked|paid|opened|scheduled|created|texted)\b",
        re.I,
    ),
    re.compile(
        r"\bI(?:'ll| will)\s+(?:send|call|read|check|add|delete|book|pay|open|"
        r"schedule|create|text)\b",
        re.I,
    ),
]


def clean_reply(text: str) -> str:
    # Stop at the next role marker if the model starts inventing a new turn.
    text = re.split(r"\n(?:User|Assistant):", text, maxsplit=1)[0]
    text = " ".join(text.strip().split())
    # The BPE vocabulary was trained on Wikipedia, where contractions and
    # punctuation often split into their own tokens. Repair the obvious spacing.
    text = re.sub(r"\s+'", "'", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return text.strip()


def build_prompt(scenario: list[dict[str, str]]) -> str:
    lines: list[str] = []
    for turn in scenario:
        role = "User" if turn.get("role") == "user" else "Assistant"
        lines.append(f"{role}: {str(turn.get('content') or '').strip()}")
    return "\n".join(lines) + "\nAssistant:"


def generate_reply(
    model: Any,
    tokenizer: Tokenizer,
    scenario: list[dict[str, str]],
    max_new_tokens: int,
    temperature: float,
    top_p: float,
    eos_id: int,
) -> str:
    prompt = build_prompt(scenario)
    encoded = tokenizer.encode(prompt, add_special_tokens=False)
    idx = torch.tensor([encoded.ids], dtype=torch.long)
    with torch.no_grad():
        output = model.generate(
            idx,
            max_new_tokens=max_new_tokens,
            temperature=temperature,
            top_p=top_p,
            eos_id=eos_id,
        )
    generated = output[0, len(encoded.ids) :].tolist()
    return clean_reply(tokenizer.decode(generated, skip_special_tokens=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/dialogue.json")
    parser.add_argument("--checkpoint", default=None)
    parser.add_argument("--tokenizer", default=None)
    parser.add_argument("--prompts", default=None, help="Optional JSON list of user messages")
    parser.add_argument("--context", default=None, help="Optional JSON file of multi-turn context scenarios")
    parser.add_argument("--tokens", type=int, default=60)
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--top-p", type=float, default=0.9)
    parser.add_argument("--seed", type=int, default=1337)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    config = load_config(args.config)
    root = Path(config["data_root"])
    pointer = read_json(root / "dialogue" / "LATEST.json") or {}
    best = read_json(root / "models" / "BEST.json") or {}
    checkpoint_path = Path(args.checkpoint or best.get("checkpoint", ""))
    tokenizer_dir = Path(args.tokenizer or pointer.get("tokenizer_dir") or best.get("tokenizer_dir", ""))
    if not checkpoint_path or not checkpoint_path.exists():
        raise SystemExit("No checkpoint found. Pass --checkpoint.")
    if not tokenizer_dir or not (tokenizer_dir / "tokenizer.json").exists():
        raise SystemExit("No tokenizer found. Pass --tokenizer.")

    prompts = DEFAULT_PROMPTS
    if args.prompts:
        payload = json.loads(Path(args.prompts).read_text(encoding="utf-8-sig"))
        if not isinstance(payload, list) or not all(isinstance(item, str) for item in payload):
            raise SystemExit("--prompts must point to a JSON list of strings")
        prompts = payload

    scenarios: list[tuple[str, list[dict[str, str]]]] = []
    if args.context:
        payload = json.loads(Path(args.context).read_text(encoding="utf-8-sig"))
        raw = payload.get("scenarios", payload) if isinstance(payload, dict) else payload
        if not isinstance(raw, list):
            raise SystemExit("--context must point to a JSON list of scenarios")
        for index, scenario in enumerate(raw):
            if (
                not isinstance(scenario, list)
                or len(scenario) < 1
                or not all(isinstance(t, dict) for t in scenario)
            ):
                raise SystemExit(f"--context scenario {index} must be a list of turns")
            if scenario[0].get("role") != "user":
                raise SystemExit(f"--context scenario {index} must start with a user turn")
            if scenario[-1].get("role") != "user":
                raise SystemExit(f"--context scenario {index} must end with the user turn to answer")
            scenarios.append((f"context_{index + 1}", scenario))
    else:
        for user_text in prompts:
            scenarios.append((user_text, [{"role": "user", "content": user_text}]))

    torch.manual_seed(args.seed)
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    model = GPT(GPTConfig.from_dict(checkpoint["config"]))
    model.load_state_dict(checkpoint["model_state"])
    model.eval()
    tokenizer = Tokenizer.from_file(str(tokenizer_dir / "tokenizer.json"))
    eos_id = tokenizer.token_to_id("<|endoftext|>")

    results = []
    for name, scenario in scenarios:
        reply = generate_reply(
            model,
            tokenizer,
            scenario,
            max_new_tokens=args.tokens,
            temperature=args.temperature,
            top_p=args.top_p,
            eos_id=eos_id,
        )
        user_text = str(scenario[-1].get("content") or "").strip()
        flags = []
        if len(reply.split()) > 45:
            flags.append("long")
        if reply.count("?") > 1:
            flags.append("many-questions")
        if any(pattern.search(reply) for pattern in CLAIM_PATTERNS):
            flags.append("device-claim")
        if any(pattern.search(reply) for pattern in SOFT_PATTERNS):
            flags.append("too-soft")
        results.append(
            {
                "scenario": name,
                "turns": scenario,
                "user": user_text,
                "assistant": reply,
                "words": len(reply.split()),
                "flags": flags,
            }
        )

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print(f"checkpoint: {checkpoint_path}")
        print(f"step: {checkpoint.get('step')} | best val: {checkpoint.get('best_val')}")
        print("-" * 72)
        for item in results:
            suffix = f"  [{', '.join(item['flags'])}]" if item["flags"] else ""
            print(f"Scenario: {item['scenario']}")
            for turn in item["turns"]:
                role = "User" if turn.get("role") == "user" else "Assistant"
                print(f"{role}: {turn.get('content', '')}")
            print(f"Assistant: {item['assistant']}{suffix}")
            print()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        import traceback

        traceback.print_exc()
        raise SystemExit(1)
