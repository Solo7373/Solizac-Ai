"""Build token shards for relational dialogue fine-tuning.

The output is a normal tokenized dataset that ``src/train.py`` can consume. It
mixes rendered dialogue with a replay sample of the original Wikipedia tokens so
the tiny model learns a conversational format without forgetting English.

Run ``scripts/validate_dialogue.py`` first. This script assumes the quality gate
has already passed and only checks the structural minimum needed for training.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path
from typing import Any

import numpy as np
from tokenizers import Tokenizer

from common import (
    atomic_write_json,
    data_root,
    load_config,
    read_json,
    run_id,
    sha256_file,
    utc_iso,
)


def project_path(config: dict[str, Any], value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return Path(config["_project_root"]) / path


def load_dialogues(paths: list[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        text = path.read_text(encoding="utf-8-sig")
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


def check_structure(row: dict[str, Any], index: int) -> None:
    dialogue_id = row.get("id", f"row_{index}")
    turns = row.get("turns")
    if not isinstance(turns, list) or len(turns) < 2:
        raise ValueError(f"{dialogue_id}: needs at least two turns")
    for turn_index, turn in enumerate(turns):
        if not isinstance(turn, dict):
            raise ValueError(f"{dialogue_id}: turn {turn_index + 1} is not an object")
        if turn.get("role") not in {"user", "assistant"}:
            raise ValueError(f"{dialogue_id}: turn {turn_index + 1} has an invalid role")
        if not isinstance(turn.get("text"), str) or not turn["text"].strip():
            raise ValueError(f"{dialogue_id}: turn {turn_index + 1} has no text")
        if "\n" in turn["text"] or "\r" in turn["text"]:
            raise ValueError(f"{dialogue_id}: turn {turn_index + 1} must be one line")
    if turns[0]["role"] != "user" or turns[-1]["role"] != "assistant":
        raise ValueError(f"{dialogue_id}: dialogue must start with user and end with assistant")


def render(row: dict[str, Any]) -> str:
    lines = []
    for turn in row["turns"]:
        role = "User" if turn["role"] == "user" else "Assistant"
        lines.append(f"{role}: {turn['text'].strip()}")
    return "\n".join(lines)


def tokenize_rows(
    rows: list[dict[str, Any]], tokenizer: Tokenizer, eos_id: int
) -> tuple[list[np.ndarray], list[int], int]:
    texts = [render(row) for row in rows]
    encodings = tokenizer.encode_batch(texts, add_special_tokens=False)
    sequences: list[np.ndarray] = []
    lengths: list[int] = []
    text_bytes = 0
    for text, encoding in zip(texts, encodings):
        ids = list(encoding.ids)
        if not ids:
            raise ValueError("A dialogue produced no tokens")
        sequences.append(np.asarray(ids + [eos_id], dtype=np.uint16))
        lengths.append(len(ids) + 1)
        text_bytes += len(text.encode("utf-8"))
    return sequences, lengths, text_bytes


def sample_wiki(
    manifest: dict[str, Any],
    split: str,
    target_tokens: int,
    eos_id: int,
    rng: random.Random,
) -> tuple[list[np.ndarray], int]:
    if target_tokens <= 0:
        return [], 0
    records = manifest["splits"][split]["shards"]
    arrays = [
        np.memmap(record["path"], dtype=np.uint16, mode="r", shape=(record["tokens"],))
        for record in records
    ]
    if not arrays:
        return [], 0
    sequences: list[np.ndarray] = []
    collected = 0
    attempts = 0
    max_attempts = max(1000, target_tokens * 2)
    while collected < target_tokens and attempts < max_attempts:
        attempts += 1
        shard = arrays[rng.randrange(len(arrays))]
        if len(shard) < 130:
            continue
        length = rng.randint(120, min(320, len(shard) - 2))
        offset = rng.randrange(0, len(shard) - length - 1)
        chunk = np.asarray(shard[offset : offset + length], dtype=np.uint16)
        sequence = np.concatenate(
            [chunk, np.asarray([eos_id], dtype=np.uint16)]
        )
        sequences.append(sequence)
        collected += len(sequence)
    return sequences, collected


def split_rows(
    rows: list[dict[str, Any]], val_every: int, seed: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if len(rows) < 4:
        raise ValueError("Need at least four dialogues to create a train/validation split")
    order = list(range(len(rows)))
    random.Random(seed).shuffle(order)
    val_count = max(2, round(len(rows) / max(2, val_every)))
    val_count = min(val_count, len(rows) - 2)
    val_indices = set(order[:val_count])
    train_rows = [row for index, row in enumerate(rows) if index not in val_indices]
    val_rows = [row for index, row in enumerate(rows) if index in val_indices]
    return train_rows, val_rows


def write_split(
    output: Path,
    split: str,
    tokens: np.ndarray,
    max_tokens_per_shard: int,
    block_size: int,
    eos_id: int,
) -> dict[str, Any]:
    if len(tokens) < block_size + 2:
        pad = np.full(block_size + 2 - len(tokens), eos_id, dtype=np.uint16)
        tokens = np.concatenate([tokens, pad])
    total = len(tokens)
    ranges: list[tuple[int, int]] = []
    start = 0
    while start < total:
        end = min(start + max_tokens_per_shard, total)
        ranges.append((start, end))
        start = end
    if len(ranges) > 1 and ranges[-1][1] - ranges[-1][0] < block_size + 2:
        ranges[-2] = (ranges[-2][0], total)
        ranges.pop()
    split_dir = output / split
    split_dir.mkdir(parents=True, exist_ok=True)
    shards: list[dict[str, Any]] = []
    for index, (start, end) in enumerate(ranges):
        chunk = np.asarray(tokens[start:end], dtype=np.uint16)
        path = split_dir / f"{split}-{index:05d}.bin"
        with path.open("wb") as handle:
            chunk.tofile(handle)
            handle.flush()
        shards.append(
            {
                "file": path.name,
                "path": str(path),
                "tokens": int(chunk.size),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "dtype": "uint16",
            }
        )
    return {"shards": shards, "tokens": int(total), "bytes": 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/dialogue.json")
    parser.add_argument("--dialogues", nargs="+", default=None)
    parser.add_argument("--tokenizer-dir", default=None)
    parser.add_argument("--wiki-tokenized-dir", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--dialogue-tokens", type=int, default=None)
    parser.add_argument("--wiki-tokens", type=int, default=None)
    parser.add_argument("--wiki-val-tokens", type=int, default=None)
    parser.add_argument("--val-every", type=int, default=None)
    parser.add_argument("--max-tokens-per-shard", type=int, default=None)
    parser.add_argument("--seed", type=int, default=1337)
    parser.add_argument("--no-wiki", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    config = load_config(args.config)
    root = data_root(config)
    dialogue_cfg = config.get("dialogue", {})
    best = read_json(root / "models" / "BEST.json") or {}
    if not best.get("checkpoint") or not best.get("tokenizer_dir"):
        raise SystemExit("models/BEST.json is missing a checkpoint or tokenizer directory")

    tokenizer_dir = Path(args.tokenizer_dir or best["tokenizer_dir"])
    tokenizer = Tokenizer.from_file(str(tokenizer_dir / "tokenizer.json"))
    eos_id = tokenizer.token_to_id("<|endoftext|>")
    if eos_id is None:
        raise SystemExit("Tokenizer has no <|endoftext|> token")
    vocab_size = tokenizer.get_vocab_size(with_added_tokens=True)

    dialogue_paths = [
        project_path(config, value)
        for value in (
            args.dialogues
            or (
                [dialogue_cfg["seed"]]
                if isinstance(dialogue_cfg.get("seed"), str)
                else dialogue_cfg.get("seed", ["data/dialogue/seed.jsonl"])
            )
        )
    ]
    rows = load_dialogues(dialogue_paths)
    for index, row in enumerate(rows, 1):
        check_structure(row, index)

    target_dialogue_tokens = int(
        args.dialogue_tokens
        or dialogue_cfg.get("target_dialogue_tokens", 120_000)
    )
    target_wiki_tokens = 0 if args.no_wiki else int(
        args.wiki_tokens
        if args.wiki_tokens is not None
        else dialogue_cfg.get("target_wiki_tokens", 120_000)
    )
    target_wiki_val_tokens = 0 if args.no_wiki else int(
        args.wiki_val_tokens
        if args.wiki_val_tokens is not None
        else dialogue_cfg.get("target_wiki_val_tokens", 2_000)
    )
    val_every = int(args.val_every or dialogue_cfg.get("val_every", 10))
    max_tokens_per_shard = int(
        args.max_tokens_per_shard
        or dialogue_cfg.get("max_tokens_per_shard", 2_000_000)
    )
    block_size = int(config.get("model", {}).get("block_size", 160))

    train_rows, val_rows = split_rows(rows, val_every, args.seed)
    train_sequences, train_lengths, train_text_bytes = tokenize_rows(
        train_rows, tokenizer, eos_id
    )
    val_sequences, val_lengths, val_text_bytes = tokenize_rows(
        val_rows, tokenizer, eos_id
    )
    dialogue_tokens = sum(train_lengths)
    if dialogue_tokens == 0:
        raise SystemExit("No dialogue tokens were produced")
    repeats = max(1, math.ceil(target_dialogue_tokens / dialogue_tokens))
    train_dialogue = [
        sequence for _ in range(repeats) for sequence in train_sequences
    ]

    rng = random.Random(args.seed)
    wiki_manifest: dict[str, Any] | None = None
    wiki_dir = Path(args.wiki_tokenized_dir or best.get("tokenized_dir", ""))
    wiki_train_sequences: list[np.ndarray] = []
    wiki_val_sequences: list[np.ndarray] = []
    wiki_train_tokens = 0
    wiki_val_tokens = 0
    if target_wiki_tokens > 0:
        wiki_manifest = read_json(wiki_dir / "dataset.json")
        if not wiki_manifest or wiki_manifest.get("status") != "complete":
            raise SystemExit(f"Wiki tokenized dataset is missing or incomplete: {wiki_dir}")
        wiki_train_sequences, wiki_train_tokens = sample_wiki(
            wiki_manifest, "train", target_wiki_tokens, eos_id, rng
        )
        wiki_val_sequences, wiki_val_tokens = sample_wiki(
            wiki_manifest, "val", target_wiki_val_tokens, eos_id, rng
        )

    train_mix = train_dialogue + wiki_train_sequences
    val_mix = val_sequences + wiki_val_sequences
    rng.shuffle(train_mix)
    rng.shuffle(val_mix)
    train_tokens = np.concatenate(train_mix)
    val_tokens = np.concatenate(val_mix)

    train_dialogue_bytes = train_text_bytes * repeats
    val_dialogue_bytes = val_text_bytes
    train_wiki_bytes = 0
    val_wiki_bytes = 0
    if wiki_manifest is not None:
        train_wiki_bytes = int(
            wiki_train_tokens
            / max(1e-9, wiki_manifest["splits"]["train"].get("tokens_per_byte", 0.25))
        )
        val_wiki_bytes = int(
            wiki_val_tokens
            / max(1e-9, wiki_manifest["splits"]["val"].get("tokens_per_byte", 0.25))
        )

    summary = {
        "dialogues": len(rows),
        "train_dialogues": len(train_rows),
        "val_dialogues": len(val_rows),
        "dialogue_tokens": int(sum(len(sequence) for sequence in train_dialogue)),
        "wiki_tokens": int(wiki_train_tokens),
        "wiki_val_tokens": int(wiki_val_tokens),
        "train_tokens": int(len(train_tokens)),
        "val_tokens": int(len(val_tokens)),
        "dialogue_repeats": repeats,
        "tokenizer": str(tokenizer_dir),
        "wiki_tokenized_dir": str(wiki_dir) if wiki_manifest is not None else None,
    }
    if args.dry_run:
        summary["status"] = "dry-run"
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    dataset_id = f"{run_id()}_dlg"
    tokenizer_sha = best.get("tokenizer_sha256") or ""
    output = (
        Path(args.output_dir)
        if args.output_dir
        else root / "dialogue" / f"{dataset_id}_{tokenizer_sha[:8]}"
    )
    if output.exists():
        raise SystemExit(f"Refusing to overwrite an existing dataset: {output}")
    output.mkdir(parents=True)

    train_info = write_split(
        output,
        "train",
        train_tokens,
        max_tokens_per_shard,
        block_size,
        eos_id,
    )
    val_info = write_split(
        output,
        "val",
        val_tokens,
        max_tokens_per_shard,
        block_size,
        eos_id,
    )
    train_info["bytes"] = int(train_dialogue_bytes + train_wiki_bytes)
    train_info["tokens_per_byte"] = round(
        train_info["tokens"] / max(1, train_info["bytes"]), 6
    )
    val_info["bytes"] = int(val_dialogue_bytes + val_wiki_bytes)
    val_info["tokens_per_byte"] = round(
        val_info["tokens"] / max(1, val_info["bytes"]), 6
    )

    dataset = {
        "status": "complete",
        "dataset_id": dataset_id,
        "created_at": utc_iso(),
        "derived_from": {
            "checkpoint": best["checkpoint"],
            "wiki_tokenized_dir": str(wiki_dir) if wiki_manifest is not None else None,
            "dialogues": [str(path) for path in dialogue_paths],
        },
        "tokenizer_sha256": tokenizer_sha,
        "vocab_size": vocab_size,
        "dtype": "uint16",
        "eos_id": eos_id,
        "eos_token": "<|endoftext|>",
        "max_tokens_per_shard": max_tokens_per_shard,
        "splits": {"train": train_info, "val": val_info},
        "total_tokens": train_info["tokens"] + val_info["tokens"],
        "total_shards": len(train_info["shards"]) + len(val_info["shards"]),
        "directory": str(output),
    }
    atomic_write_json(output / "dataset.json", dataset)
    atomic_write_json(output / "mix.json", summary)
    atomic_write_json(
        root / "dialogue" / "LATEST.json",
        {
            "dataset_id": dataset_id,
            "directory": str(output),
            "init_checkpoint": best["checkpoint"],
            "tokenizer_dir": str(tokenizer_dir),
            "created_at": dataset["created_at"],
            "train_tokens": train_info["tokens"],
            "val_tokens": val_info["tokens"],
        },
    )
    summary.update(
        {
            "status": "complete",
            "dataset_id": dataset_id,
            "directory": str(output),
            "train_tokens": train_info["tokens"],
            "val_tokens": val_info["tokens"],
            "train_shards": len(train_info["shards"]),
            "val_shards": len(val_info["shards"]),
        }
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        import traceback

        traceback.print_exc()
        raise SystemExit(1)
