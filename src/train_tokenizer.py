"""Train a byte-level BPE tokenizer and produce an inspectable vocabulary report."""
from __future__ import annotations

import argparse
import json
import math
import os
import time
import traceback
from pathlib import Path

import numpy as np
from tokenizers import Tokenizer, decoders, models, pre_tokenizers, trainers
from tokenizers.pre_tokenizers import ByteLevel

from common import (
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


def _sample_corpus(path: Path, max_bytes: int, logger) -> list[str]:
    size = path.stat().st_size
    if size <= max_bytes:
        logger.info("Tokenizer sample uses the whole %.2f MiB training file", size / 1024**2)
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            return [line.rstrip("\n") for line in handle if line.strip()]
    chunks = 256
    chunk_size = max(256 * 1024, max_bytes // chunks)
    if chunk_size >= size:
        chunk_size = size
    step = max(1, (size - chunk_size) // max(1, chunks - 1))
    lines: list[str] = []
    bytes_collected = 0
    with path.open("rb") as handle:
        for index in range(chunks):
            offset = index * step
            if offset >= size:
                break
            handle.seek(offset)
            block = handle.read(chunk_size)
            if not block:
                break
            text = block.decode("utf-8", errors="replace")
            if index > 0:
                text = text.split("\n", 1)[1] if "\n" in text else ""
            if index < chunks - 1:
                text = text.rsplit("\n", 1)[0] if "\n" in text else text
            for line in text.splitlines():
                line = line.strip()
                if line:
                    lines.append(line)
                    bytes_collected += len(line.encode("utf-8"))
            if bytes_collected >= max_bytes:
                break
    logger.info(
        "Tokenizer sample: %s from %d chunks of %s",
        human_bytes(bytes_collected),
        len(lines),
        human_bytes(chunk_size),
    )
    return lines


def train_tokenizer(config: dict, logger, dataset_dir: Path) -> dict:
    root = data_root(config)
    stats = read_json(dataset_dir / "stats.json")
    if not stats or stats.get("status") != "complete":
        raise RuntimeError(f"Dataset is incomplete: {dataset_dir}")
    train_path = dataset_dir / "train.txt"
    if not train_path.exists():
        raise RuntimeError(f"Missing clean training text: {train_path}")
    dataset_id = stats["dataset_id"]
    tokenizer_id = run_id()
    output = root / "tokenizer" / tokenizer_id
    if output.exists():
        raise RuntimeError(f"Refusing to overwrite tokenizer directory: {output}")
    output.mkdir(parents=True)
    logger.info("Training tokenizer version %s on dataset %s", tokenizer_id, dataset_id)

    cfg = config["tokenizer"]
    vocab_size = int(cfg["vocab_size"])
    special_tokens = list(cfg["special_tokens"])
    started = time.monotonic()
    sample_texts = _sample_corpus(
        train_path, int(cfg["sample_bytes"]), logger
    )
    if not sample_texts:
        raise RuntimeError("Tokenizer sample is empty")

    tokenizer = Tokenizer(models.BPE(unk_token="<|unk|>"))
    tokenizer.pre_tokenizer = ByteLevel(add_prefix_space=False, use_regex=True)
    tokenizer.decoder = decoders.ByteLevel()
    trainer = trainers.BpeTrainer(
        vocab_size=vocab_size,
        min_frequency=int(cfg["min_frequency"]),
        special_tokens=special_tokens,
        initial_alphabet=ByteLevel.alphabet(),
        show_progress=True,
    )
    tokenizer.train_from_iterator(sample_texts, trainer=trainer)
    logger.info("BPE training finished in %s", format_duration(time.monotonic() - started))

    # Validate exact byte-level round trips and collect vocabulary statistics.
    eos_id = tokenizer.token_to_id(cfg["eos_token"])
    unk_id = tokenizer.token_to_id("<|unk|>")
    pad_id = tokenizer.token_to_id("<|pad|>")
    if eos_id is None:
        raise RuntimeError("EOS token is missing after tokenizer training")
    counts = np.zeros(vocab_size, dtype=np.int64)
    total_tokens = 0
    total_chars = 0
    roundtrip_failures = 0
    encoded_sample: list[dict] = []
    batch_size = 500
    started_counting = time.monotonic()
    for start in range(0, len(sample_texts), batch_size):
        batch = sample_texts[start : start + batch_size]
        encodings = tokenizer.encode_batch(batch, add_special_tokens=False)
        for text, encoding in zip(batch, encodings):
            ids = encoding.ids
            total_tokens += len(ids)
            total_chars += len(text)
            counts += np.bincount(np.asarray(ids, dtype=np.int64), minlength=vocab_size)
            if tokenizer.decode(ids, skip_special_tokens=False) != text:
                roundtrip_failures += 1
            if len(encoded_sample) < 12:
                encoded_sample.append(
                    {
                        "text": text[:500],
                        "tokens": encoding.tokens[:120],
                        "ids": ids[:120],
                        "roundtrip_ok": tokenizer.decode(
                            ids, skip_special_tokens=False
                        )
                        == text,
                    }
                )
        if start and start % 5000 == 0:
            logger.info(
                "  counted %d / %d tokenizer sample paragraphs",
                start + len(batch),
                len(sample_texts),
            )
    if total_tokens == 0:
        raise RuntimeError("Tokenizer produced zero tokens")
    frequencies = sorted(
        ((int(count), index) for index, count in enumerate(counts)),
        reverse=True,
    )
    cumulative = 0
    coverage = {}
    for rank, (count, _index) in enumerate(frequencies, start=1):
        cumulative += count
        if rank in (100, 1000, 2000, 4000, 8000, 12000):
            coverage[str(rank)] = round(cumulative / total_tokens, 6)
    rare_cutoff = max(1, total_tokens // max(1, vocab_size))
    rare_types = int(((counts > 0) & (counts <= rare_cutoff)).sum())
    unused_types = int((counts == 0).sum())
    unknown_count = int(counts[unk_id]) if unk_id is not None else 0
    token_lengths = [
        len(tokenizer.id_to_token(index) or "")
        for index in range(vocab_size)
        if tokenizer.id_to_token(index)
    ]
    token_lengths.sort()

    tokenizer.save(str(output / "tokenizer.json"))
    tokenizer.save(str(output / "tokenizer.pretty.json"), pretty=True)
    tokenizer_hash = sha256_file(output / "tokenizer.json")
    report = {
        "status": "complete",
        "tokenizer_id": tokenizer_id,
        "dataset_id": dataset_id,
        "created_at": utc_iso(),
        "training_seconds": round(time.monotonic() - started, 2),
        "counting_seconds": round(time.monotonic() - started_counting, 2),
        "type": "byte-level BPE",
        "vocab_size": tokenizer.get_vocab_size(with_added_tokens=True),
        "target_vocab_size": vocab_size,
        "min_frequency": int(cfg["min_frequency"]),
        "special_tokens": {
            name: tokenizer.token_to_id(name) for name in special_tokens
        },
        "eos_token": cfg["eos_token"],
        "eos_id": eos_id,
        "pad_id": pad_id,
        "unk_id": unk_id,
        "sample": {
            "paragraphs": len(sample_texts),
            "bytes": total_chars,
            "tokens": total_tokens,
            "chars_per_token": round(total_chars / total_tokens, 3),
            "tokens_per_paragraph": round(total_tokens / len(sample_texts), 2),
            "unknown_tokens": unknown_count,
            "unknown_rate": round(unknown_count / total_tokens, 9),
            "roundtrip_failures": roundtrip_failures,
            "roundtrip_pass": roundtrip_failures == 0,
        },
        "vocabulary": {
            "used_types": int((counts > 0).sum()),
            "unused_types": unused_types,
            "rare_types": rare_types,
            "rare_cutoff_count": rare_cutoff,
            "coverage_by_top_k": coverage,
            "most_common": [
                {
                    "rank": rank,
                    "token": tokenizer.id_to_token(index),
                    "id": index,
                    "count": count,
                    "share": round(count / total_tokens, 6),
                }
                for rank, (count, index) in enumerate(frequencies[:40], start=1)
            ],
        },
        "token_lengths_chars": {
            "min": token_lengths[0] if token_lengths else 0,
            "median": token_lengths[len(token_lengths) // 2] if token_lengths else 0,
            "p90": token_lengths[int(len(token_lengths) * 0.9)] if token_lengths else 0,
            "max": token_lengths[-1] if token_lengths else 0,
        },
        "files": {
            "tokenizer": str(output / "tokenizer.json"),
            "pretty": str(output / "tokenizer.pretty.json"),
        },
        "tokenizer_sha256": tokenizer_hash,
    }
    atomic_write_json(output / "report.json", report)
    lines = [
        f"Tokenizer: {tokenizer_id}",
        f"Dataset:   {dataset_id}",
        f"Vocab:     {report['vocab_size']}",
        f"Sample:    {human_bytes(total_chars)} -> {total_tokens:,} tokens",
        f"Ratio:     {report['sample']['chars_per_token']} chars/token",
        f"Unknown:   {report['sample']['unknown_rate']}",
        f"Roundtrip: {report['sample']['roundtrip_pass']}",
        "",
        "Sample encodings",
        "=" * 72,
    ]
    for index, sample in enumerate(encoded_sample, start=1):
        lines.extend(
            [
                f"[{index}] roundtrip_ok={sample['roundtrip_ok']}",
                sample["text"].replace("\n", " "),
                "TOKENS: " + " | ".join(sample["tokens"]),
                "",
            ]
        )
    lines.append("Most common tokens")
    lines.append("=" * 72)
    for row in report["vocabulary"]["most_common"]:
        lines.append(f"{row['rank']:>3}. {row['token']!r:<24} {row['count']:>10}  {row['share']:.4%}")
    atomic_write_text(output / "samples_and_vocab.txt", "\n".join(lines) + "\n")
    write_latest(
        root / "tokenizer",
        {
            "tokenizer_id": tokenizer_id,
            "directory": str(output),
            "dataset_id": dataset_id,
            "tokenizer_sha256": tokenizer_hash,
            "status": "complete",
            "created_at": report["created_at"],
        },
    )
    removed = prune_old_version_dirs(
        root / "tokenizer", int(cfg.get("keep_versions", 2))
    )
    if removed:
        logger.info("Pruned older tokenizer versions: %s", ", ".join(removed))
    logger.info(
        "Tokenizer ready: vocab=%d, %.2f chars/token, unknown=%s, roundtrip=%s",
        report["vocab_size"],
        report["sample"]["chars_per_token"],
        report["sample"]["unknown_rate"],
        report["sample"]["roundtrip_pass"],
    )
    print(json.dumps({"status": "complete", "tokenizer_id": tokenizer_id, "directory": str(output)}))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--dataset-dir", required=True)
    args = parser.parse_args(argv)
    config = load_config(args.config)
    root = data_root(config)
    logger = setup_logger("tokenizer", root / "tokenizer" / "tokenizer.log")
    try:
        train_tokenizer(config, logger, Path(args.dataset_dir))
        return 0
    except Exception:
        logger.error("Tokenizer training failed:\n%s", traceback.format_exc())
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
