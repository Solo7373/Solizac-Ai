"""Clean, language-filter, deduplicate and split the English corpus.

The output is a new immutable version directory. A LATEST.json pointer is only
written after every output file has been flushed successfully.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import os
import re
import time
import traceback
from collections import Counter
from pathlib import Path
from typing import Generator, Iterable

import numpy as np

from common import (
    atomic_write_json,
    atomic_write_text,
    data_root,
    format_duration,
    free_gb,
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

WIKI_LINK_RE = re.compile(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]")
TEMPLATE_RE = re.compile(r"\{\{.*?\}\}")
REF_RE = re.compile(r"<ref\b[^>]*>.*?</ref>", re.IGNORECASE | re.DOTALL)
TAG_RE = re.compile(r"<[^>]+>")
URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SPACE_RE = re.compile(r"\s+")
LIST_PREFIX_RE = re.compile(r"^\s*[*#:;]+\s*")
TABLE_START_RE = re.compile(r"^\s*(\{\||\|\}|\|-|\||!|\[\{|__TOC__)")
HEADING_RE = re.compile(r"^\s*={2,}.*={2,}\s*$")
JUNK_LINE_RE = re.compile(
    r"^(category|file|image|template|wikipedia|help|portal|module|mediawiki):",
    re.IGNORECASE,
)
BOILERPLATE_RE = re.compile(
    r"^(see also|references|external links|further reading|notes|bibliography|"
    r"sources|footnotes)\b",
    re.IGNORECASE,
)
QUOTE_MAP = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2026": "...",
        "\u00a0": " ",
        "\u200b": "",
        "\ufeff": "",
    }
)
WORD_RE = re.compile(r"[A-Za-z0-9']+")


def clean_line(raw: str, min_words: int, max_chars: int) -> tuple[str | None, str]:
    """Return (cleaned paragraph, drop_reason)."""
    line = html.unescape(raw)
    line = line.translate(QUOTE_MAP)
    stripped = line.strip()
    if not stripped:
        return None, "blank"
    if HEADING_RE.match(stripped):
        return None, "heading"
    if TABLE_START_RE.match(stripped):
        return None, "table_markup"
    if JUNK_LINE_RE.match(stripped):
        return None, "namespace_line"
    if BOILERPLATE_RE.match(stripped):
        return None, "boilerplate"
    if "<ref" in line.lower() or "</ref" in line.lower():
        line = REF_RE.sub(" ", line)
        if "<ref" in line.lower():
            return None, "unclosed_ref"
    line = WIKI_LINK_RE.sub(r"\1", line)
    line = TEMPLATE_RE.sub(" ", line)
    line = TAG_RE.sub(" ", line)
    line = line.replace("<unk>", " ")
    line = line.replace(" @-@ ", "-").replace(" @,@ ", ", ").replace(" @.@ ", ". ")
    line = URL_RE.sub(" ", line)
    line = line.replace("'''", "").replace("''", "")
    line = line.replace("[[", "").replace("]]", "")
    line = LIST_PREFIX_RE.sub("", line)
    line = CONTROL_RE.sub(" ", line)
    line = SPACE_RE.sub(" ", line)
    line = re.sub(r"\s+([,.;:!?%)\]])", r"\1", line)
    line = re.sub(r"([(\[])\s+", r"\1", line)
    line = re.sub(r"([,.;:!?])\1{4,}", r"\1", line)
    line = line.strip(" -|")
    if not line:
        return None, "empty_after_cleanup"
    if len(line) > max_chars:
        return None, "too_long"
    if "{{" in line or "}}" in line or "[[" in line or "]]" in line:
        return None, "residual_markup"
    words = WORD_RE.findall(line)
    if len(words) < min_words:
        return None, "too_few_words"
    letters = sum(character.isalpha() for character in line)
    if letters < max(12, int(len(line) * 0.35)):
        return None, "not_enough_letters"
    non_ascii_letters = sum(
        character.isalpha() and ord(character) > 127 for character in line
    )
    if letters and non_ascii_letters / letters > 0.40:
        return None, "non_english_script"
    digits = sum(character.isdigit() for character in line)
    if digits / len(line) > 0.30:
        return None, "numeric_noise"
    if len(set(words)) < 4:
        return None, "repetitive"
    if not line[-1] in ".!?\"'":
        line += "."
    return line, "kept"


def _exact_digest(text: str) -> int:
    return int.from_bytes(
        hashlib.blake2b(text.encode("utf-8"), digest_size=16).digest(), "big"
    )


def _simhash_signature(text: str) -> int | None:
    words = [word.lower() for word in WORD_RE.findall(text)]
    if len(words) < 60:
        return None
    grams = [" ".join(words[index : index + 3]) for index in range(len(words) - 2)]
    # A bounded, evenly-spaced sample keeps this affordable on a 2-core CPU
    # while still producing a stable 64-bit near-duplicate signature.
    if len(grams) > 192:
        step = max(1, len(grams) // 192)
        grams = grams[::step][:192]
    hashes = np.fromiter(
        (hash(gram) & 0xFFFFFFFFFFFFFFFF for gram in grams),
        dtype=">u8",
        count=len(grams),
    )
    bits = np.unpackbits(hashes.view(np.uint8)).reshape(-1, 64)
    score = (bits.astype(np.int16) * 2 - 1).sum(axis=0)
    packed = np.packbits((score >= 0).astype(np.uint8))
    return int.from_bytes(packed.tobytes(), "big")


class Deduplicator:
    def __init__(self, near_hamming: int = 3):
        self.exact: set[int] = set()
        self.bands: dict[tuple[int, int], list[int]] = {}
        self.near_hamming = near_hamming
        self.exact_hits = 0
        self.near_hits = 0

    def is_duplicate(self, text: str) -> tuple[bool, str]:
        digest = _exact_digest(text)
        if digest in self.exact:
            self.exact_hits += 1
            return True, "exact"
        signature = _simhash_signature(text)
        if signature is not None:
            # Four 16-bit bands: any two 64-bit signatures within Hamming
            # distance 3 must match exactly in at least one band.
            for band_index in range(4):
                band_value = (signature >> (band_index * 16)) & 0xFFFF
                bucket = self.bands.get((band_index, band_value))
                if bucket:
                    for other in bucket:
                        if (signature ^ other).bit_count() <= self.near_hamming:
                            self.exact.add(digest)
                            self.near_hits += 1
                            return True, "near"
        self.exact.add(digest)
        if signature is not None:
            for band_index in range(4):
                band_value = (signature >> (band_index * 16)) & 0xFFFF
                self.bands.setdefault((band_index, band_value), []).append(signature)
        return False, "unique"


def iter_rows(files: Iterable[dict]) -> Generator[str, None, None]:
    import pyarrow.parquet as pq

    for item in files:
        path = Path(item["path"])
        parquet = pq.ParquetFile(path)
        for batch in parquet.iter_batches(batch_size=512, columns=["text"]):
            for value in batch.column(0).to_pylist():
                if value:
                    yield value


class SplitWriters:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.handles = {}
        self.paths = {
            "train": directory / "train.txt",
            "val_holdout": directory / "val_holdout.txt",
            "val_official": directory / "val_official.txt",
        }
        for path in self.paths.values():
            self.handles[path.name] = path.open("w", encoding="utf-8", newline="\n")
        self.stats = {
            "train": {"bytes": 0, "paragraphs": 0, "words": 0},
            "val_holdout": {"bytes": 0, "paragraphs": 0, "words": 0},
            "val_official": {"bytes": 0, "paragraphs": 0, "words": 0},
        }
        self.sample_lines: list[str] = []
        self.closed = False

    def write(self, split: str, text: str) -> None:
        handle = self.handles[self.paths[split].name]
        payload = text + "\n\n"
        handle.write(payload)
        encoded_length = len(payload.encode("utf-8"))
        words = len(text.split())
        self.stats[split]["bytes"] += encoded_length
        self.stats[split]["paragraphs"] += 1
        self.stats[split]["words"] += words
        if len(self.sample_lines) < 30:
            self.sample_lines.append(text)

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        for handle in self.handles.values():
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
        combined = self.directory / "val.txt"
        with combined.open("wb") as target:
            for name in ("val_holdout.txt", "val_official.txt"):
                source = self.directory / name
                with source.open("rb") as handle:
                    while True:
                        chunk = handle.read(8 * 1024 * 1024)
                        if not chunk:
                            break
                        target.write(chunk)
            target.flush()
            os.fsync(target.fileno())
        self.stats["val"] = {
            "bytes": combined.stat().st_size,
            "paragraphs": self.stats["val_holdout"]["paragraphs"]
            + self.stats["val_official"]["paragraphs"],
            "words": self.stats["val_holdout"]["words"]
            + self.stats["val_official"]["words"],
        }
        atomic_write_text(
            self.directory / "samples_clean.txt",
            "\n\n".join(self.sample_lines) + "\n",
        )


def prepare_dataset(
    config: dict,
    logger,
    timeout_minutes: float,
) -> dict:
    root = data_root(config)
    raw = root / "raw"
    manifest = read_json(raw / "manifest.json")
    if not manifest or manifest.get("status") != "complete":
        raise RuntimeError("Raw corpus manifest is missing or incomplete")
    raw_files = {entry["name"]: entry for entry in manifest["files"]}
    source_items = []
    for group in ("train", "validation"):
        for item in config["corpus"][group]:
            record = raw_files.get(item["name"])
            if not record:
                raise RuntimeError(f"Raw corpus file missing from manifest: {item['name']}")
            path = Path(record["path"])
            if not path.exists():
                raise RuntimeError(f"Raw corpus file disappeared: {path}")
            if path.stat().st_size != record["bytes"]:
                raise RuntimeError(f"Raw corpus size changed unexpectedly: {path}")
            source_items.append({**item, "path": str(path), "split": group, "sha256": record["sha256"]})

    dataset_id = run_id()
    output = root / "clean" / dataset_id
    if output.exists():
        raise RuntimeError(f"Refusing to reuse existing dataset directory: {output}")
    output.mkdir(parents=True)
    logger.info("Preparing clean dataset version %s", dataset_id)
    logger.info("Free disk before cleaning: %.2f GiB", free_gb(root))

    prepare_cfg = config["prepare"]
    min_words = int(prepare_cfg["min_words"])
    max_chars = int(prepare_cfg["max_chars"])
    holdout_every = int(prepare_cfg["holdout_every"])
    near_hamming = int(prepare_cfg["near_duplicate_hamming"])

    deduper = Deduplicator(near_hamming=near_hamming)
    writers = SplitWriters(output)
    reasons: Counter[str] = Counter()
    raw_bytes = 0
    raw_lines = 0
    candidates = 0
    kept = 0
    started = time.monotonic()
    deadline = started + timeout_minutes * 60

    try:
        for group in ("train", "validation"):
            group_items = [item for item in source_items if item["split"] == group]
            logger.info("Reading %s source(s) for %s split", len(group_items), group)
            for article in iter_rows(group_items):
                if time.monotonic() > deadline:
                    raise TimeoutError("Data cleaning exceeded its time budget")
                raw_bytes += len(article.encode("utf-8"))
                for raw_line in article.splitlines() or [article]:
                    raw_lines += 1
                    candidates += 1
                    cleaned, reason = clean_line(raw_line, min_words, max_chars)
                    if cleaned is None:
                        reasons[reason] += 1
                        continue
                    duplicate, duplicate_kind = deduper.is_duplicate(cleaned)
                    if duplicate:
                        reasons[f"duplicate_{duplicate_kind}"] += 1
                        continue
                    if group == "train":
                        digest = _exact_digest(cleaned)
                        if holdout_every > 1 and digest % holdout_every == 0:
                            writers.write("val_holdout", cleaned)
                        else:
                            writers.write("train", cleaned)
                    else:
                        writers.write("val_official", cleaned)
                    kept += 1
                    if kept % 20000 == 0:
                        logger.info(
                            "  processed %d lines, kept %d, %.1f MiB clean train",
                            candidates,
                            kept,
                            writers.stats["train"]["bytes"] / (1024 ** 2),
                        )
                    elif candidates % 100000 == 0:
                        logger.info(
                            "  progress: %d lines scanned, %d kept, exact_dups=%d, near_dups=%d",
                            candidates,
                            kept,
                            deduper.exact_hits,
                            deduper.near_hits,
                        )
                    if time.monotonic() > deadline:
                        raise TimeoutError("Data cleaning exceeded its time budget")
        writers.close()
    except Exception:
        writers.close()
        raise

    reasons["kept"] = kept

    elapsed = time.monotonic() - started
    stats = {
        "status": "complete",
        "dataset_id": dataset_id,
        "created_at": utc_iso(),
        "elapsed_seconds": round(elapsed, 2),
        "language_scope": "en",
        "sources": source_items,
        "raw": {
            "bytes": raw_bytes,
            "lines": raw_lines,
            "human_bytes": human_bytes(raw_bytes),
        },
        "cleaned": {
            "bytes": sum(writers.stats[split]["bytes"] for split in ("train", "val")),
            "paragraphs": sum(writers.stats[split]["paragraphs"] for split in ("train", "val")),
            "words": sum(writers.stats[split]["words"] for split in ("train", "val")),
            "splits": writers.stats,
        },
        "deduplication": {
            "exact_removed": deduper.exact_hits,
            "near_removed": deduper.near_hits,
            "near_duplicate_hamming_threshold": near_hamming,
            "near_duplicate_method": "64-bit SimHash, 4x16-bit band LSH, word trigrams",
        },
        "filter_reasons": dict(reasons.most_common()),
        "candidates": candidates,
        "kept": kept,
        "reduction": {
            "bytes_percent": round(
                100
                * (
                    1
                    - (
                        sum(writers.stats[split]["bytes"] for split in ("train", "val"))
                        / max(1, raw_bytes)
                    )
                ),
                2,
            ),
            "line_percent": round(100 * (1 - kept / max(1, raw_lines)), 2),
        },
        "files": {
            name: {
                "path": str(path),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
            for name, path in writers.paths.items()
        },
    }
    stats["files"]["val"] = {
        "path": str(output / "val.txt"),
        "bytes": (output / "val.txt").stat().st_size,
        "sha256": sha256_file(output / "val.txt"),
    }
    stats["files"]["train"]["human_bytes"] = human_bytes(stats["files"]["train"]["bytes"])
    stats["files"]["val"]["human_bytes"] = human_bytes(stats["files"]["val"]["bytes"])
    atomic_write_json(output / "stats.json", stats)
    write_latest(
        root / "clean",
        {
            "dataset_id": dataset_id,
            "directory": str(output),
            "stats": str(output / "stats.json"),
            "created_at": stats["created_at"],
            "status": "complete",
            "sources": [{"name": item["name"], "sha256": item["sha256"]} for item in source_items],
        },
    )
    removed = prune_old_version_dirs(root / "clean", int(prepare_cfg.get("keep_versions", 2)))
    if removed:
        logger.info("Pruned older clean versions: %s", ", ".join(removed))
    logger.info(
        "Clean dataset ready in %s: %s, %d paragraphs, %.1f%% byte reduction",
        format_duration(elapsed),
        human_bytes(stats["cleaned"]["bytes"]),
        stats["cleaned"]["paragraphs"],
        stats["reduction"]["bytes_percent"],
    )
    print(json.dumps({"status": "complete", "dataset_id": dataset_id, "directory": str(output)}))
    return stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--timeout-minutes", type=float, default=45)
    args = parser.parse_args(argv)
    config = load_config(args.config)
    root = data_root(config)
    log_dir = root / "clean"
    logger = setup_logger("prepare", log_dir / "prepare.log")
    try:
        prepare_dataset(config, logger, args.timeout_minutes)
        return 0
    except Exception:
        logger.error("Data preparation failed:\n%s", traceback.format_exc())
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
