"""Convert clean text into compact uint16 token shards for fast batch reads."""
from __future__ import annotations

import argparse
import json
import os
import time
import traceback
from pathlib import Path
from typing import Generator

import numpy as np
from tokenizers import Tokenizer

from common import (
    PowerGuard,
    atomic_write_json,
    atomic_write_text,
    data_root,
    format_duration,
    human_bytes,
    load_config,
    prune_old_version_dirs,
    read_json,
    run_id,
    setup_logger,
    sha256_file,
    utc_iso,
    write_latest,
)


def iter_paragraphs(path: Path) -> Generator[str, None, None]:
    buffer: list[str] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.rstrip("\n")
            if line:
                buffer.append(line)
            elif buffer:
                yield " ".join(buffer)
                buffer.clear()
    if buffer:
        yield " ".join(buffer)


def _write_shard(
    split_dir: Path,
    split: str,
    index: int,
    data: np.ndarray,
    tokenizer_hash: str,
    logger,
) -> dict:
    filename = f"{split}-{index:05d}.bin"
    path = split_dir / filename
    with path.open("wb") as handle:
        data.tofile(handle)
        handle.flush()
        os.fsync(handle.fileno())
    digest = sha256_file(path)
    record = {
        "file": filename,
        "path": str(path),
        "tokens": int(data.size),
        "bytes": path.stat().st_size,
        "sha256": digest,
        "dtype": "uint16",
        "tokenizer_sha256": tokenizer_hash,
    }
    logger.info("  wrote %s: %d tokens (%s)", filename, data.size, human_bytes(record["bytes"]))
    return record


def tokenize_dataset(
    config: dict,
    logger,
    dataset_dir: Path,
    tokenizer_dir: Path,
    timeout_minutes: float,
) -> dict:
    root = data_root(config)
    dataset_stats = read_json(dataset_dir / "stats.json")
    tokenizer_report = read_json(tokenizer_dir / "report.json")
    if not dataset_stats or dataset_stats.get("status") != "complete":
        raise RuntimeError("Clean dataset is incomplete")
    if not tokenizer_report or tokenizer_report.get("status") != "complete":
        raise RuntimeError("Tokenizer is incomplete")
    if tokenizer_report["dataset_id"] != dataset_stats["dataset_id"]:
        raise RuntimeError("Tokenizer was trained on a different dataset version")

    tokenizer = Tokenizer.from_file(str(tokenizer_dir / "tokenizer.json"))
    vocab_size = tokenizer.get_vocab_size(with_added_tokens=True)
    if vocab_size > 65535:
        raise RuntimeError("This pipeline expects a uint16 vocabulary (<=65535 tokens)")
    eos_id = int(tokenizer_report["eos_id"])
    tokenizer_hash = tokenizer_report["tokenizer_sha256"]
    tokenized_id = run_id()
    output = root / "tokenized" / f"{tokenized_id}_{tokenizer_hash[:8]}"
    if output.exists():
        raise RuntimeError(f"Refusing to overwrite token shards: {output}")
    output.mkdir(parents=True)
    logger.info("Creating token shards %s", output.name)
    logger.info("Tokenizer: %s | dataset: %s", tokenizer_dir.name, dataset_dir.name)
    started = time.monotonic()
    deadline = started + timeout_minutes * 60
    max_tokens = int(config["tokenized"]["max_tokens_per_shard"])
    splits = {
        "train": dataset_dir / "train.txt",
        "val": dataset_dir / "val.txt",
    }
    manifest: dict = {
        "status": "complete",
        "tokenized_id": tokenized_id,
        "created_at": utc_iso(),
        "dataset_id": dataset_stats["dataset_id"],
        "tokenizer_id": tokenizer_report["tokenizer_id"],
        "tokenizer_dir": str(tokenizer_dir),
        "tokenizer_sha256": tokenizer_hash,
        "vocab_size": vocab_size,
        "dtype": "uint16",
        "eos_id": eos_id,
        "eos_token": tokenizer_report["eos_token"],
        "max_tokens_per_shard": max_tokens,
        "splits": {},
        "files": {},
    }

    for split, text_path in splits.items():
        if not text_path.exists():
            raise RuntimeError(f"Missing split text file: {text_path}")
        split_dir = output / split
        split_dir.mkdir(parents=True, exist_ok=True)
        buffer = np.empty(max_tokens, dtype=np.uint16)
        fill = 0
        shards: list[dict] = []
        paragraphs = 0
        tokens_added = 0
        batch: list[str] = []
        last_log = time.monotonic()
        logger.info("Tokenizing %s (%s)", split, human_bytes(text_path.stat().st_size))

        def flush() -> None:
            nonlocal fill
            if fill == 0:
                return
            shards.append(
                _write_shard(
                    split_dir,
                    split,
                    len(shards),
                    buffer[:fill].copy(),
                    tokenizer_hash,
                    logger,
                )
            )
            fill = 0

        def process_batch() -> None:
            nonlocal fill, paragraphs, tokens_added
            if not batch:
                return
            encodings = tokenizer.encode_batch(batch, add_special_tokens=False)
            for paragraph, encoding in zip(batch, encodings):
                ids = encoding.ids
                needed = len(ids) + 1
                if fill + needed > max_tokens:
                    flush()
                if needed > max_tokens:
                    logger.warning(
                        "Skipping a paragraph longer than one shard (%d tokens)", needed
                    )
                    paragraphs += 1
                    continue
                buffer[fill : fill + len(ids)] = ids
                fill += len(ids)
                buffer[fill] = eos_id
                fill += 1
                paragraphs += 1
                tokens_added += needed
                if fill == max_tokens:
                    flush()
            batch.clear()

        for paragraph in iter_paragraphs(text_path):
            if time.monotonic() > deadline:
                raise TimeoutError(f"Tokenization of {split} exceeded its time budget")
            batch.append(paragraph)
            if len(batch) >= 512:
                process_batch()
            if time.monotonic() - last_log > 30:
                logger.info(
                    "  %s: %d paragraphs, %d tokens, %d shards",
                    split,
                    paragraphs,
                    tokens_added,
                    len(shards),
                )
                last_log = time.monotonic()
        process_batch()
        flush()
        if not shards:
            raise RuntimeError(f"Split {split} produced no token shards")
        manifest["splits"][split] = {
            "paragraphs": paragraphs,
            "tokens": int(sum(item["tokens"] for item in shards)),
            "bytes": int(text_path.stat().st_size),
            "tokens_per_byte": round(
                sum(item["tokens"] for item in shards) / max(1, text_path.stat().st_size),
                6,
            ),
            "shards": shards,
        }
        manifest["files"][split] = {
            "text_path": str(text_path),
            "text_sha256": dataset_stats["files"][split]["sha256"],
            "text_bytes": text_path.stat().st_size,
        }
        logger.info(
            "%s complete: %d tokens in %d shard(s), %.3f tokens/byte",
            split,
            manifest["splits"][split]["tokens"],
            len(shards),
            manifest["splits"][split]["tokens_per_byte"],
        )

    manifest["elapsed_seconds"] = round(time.monotonic() - started, 2)
    manifest["total_tokens"] = sum(
        manifest["splits"][split]["tokens"] for split in manifest["splits"]
    )
    manifest["total_shards"] = sum(
        len(manifest["splits"][split]["shards"]) for split in manifest["splits"]
    )
    manifest["directory"] = str(output)
    atomic_write_json(output / "dataset.json", manifest)

    # Verify the first and last token ids, and decode a small sample.
    first_shard = Path(manifest["splits"]["train"]["shards"][0]["path"])
    sample = np.fromfile(first_shard, dtype=np.uint16, count=80)
    decoded = tokenizer.decode(sample.tolist(), skip_special_tokens=False)
    verification = [
        f"tokenized_id: {tokenized_id}",
        f"dataset_id: {dataset_stats['dataset_id']}",
        f"tokenizer_id: {tokenizer_report['tokenizer_id']}",
        f"vocab_size: {vocab_size}",
        f"eos_id: {eos_id}",
        f"train_tokens: {manifest['splits']['train']['tokens']:,}",
        f"val_tokens: {manifest['splits']['val']['tokens']:,}",
        f"max_id_in_sample: {int(sample.max())}",
        f"min_id_in_sample: {int(sample.min())}",
        f"sample_decoded: {decoded!r}",
    ]
    atomic_write_text(output / "verification.txt", "\n".join(verification) + "\n")
    write_latest(
        root / "tokenized",
        {
            "tokenized_id": tokenized_id,
            "directory": str(output),
            "dataset_id": dataset_stats["dataset_id"],
            "tokenizer_id": tokenizer_report["tokenizer_id"],
            "tokenizer_sha256": tokenizer_hash,
            "status": "complete",
            "created_at": manifest["created_at"],
        },
    )
    removed = prune_old_version_dirs(
        root / "tokenized", int(config["tokenized"].get("keep_versions", 2))
    )
    if removed:
        logger.info("Pruned older tokenized versions: %s", ", ".join(removed))
    logger.info(
        "Token shards ready in %s: %s tokens, %d shards",
        format_duration(time.monotonic() - started),
        f"{manifest['total_tokens']:,}",
        manifest["total_shards"],
    )
    print(json.dumps({"status": "complete", "tokenized_id": tokenized_id, "directory": str(output)}))
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--dataset-dir", required=True)
    parser.add_argument("--tokenizer-dir", required=True)
    parser.add_argument("--timeout-minutes", type=float, default=30)
    args = parser.parse_args(argv)
    config = load_config(args.config)
    root = data_root(config)
    logger = setup_logger("tokenize", root / "tokenized" / "tokenize.log")
    try:
        with PowerGuard(logger):
            tokenize_dataset(
                config,
                logger,
                Path(args.dataset_dir),
                Path(args.tokenizer_dir),
                args.timeout_minutes,
            )
        return 0
    except Exception:
        logger.error("Tokenization failed:\n%s", traceback.format_exc())
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
