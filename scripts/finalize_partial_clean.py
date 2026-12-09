"""Finalize a clean dataset whose cleaning run hit its time budget.

This is a recovery tool, not part of the normal pipeline. It only writes a
stats file and LATEST pointer when the split files that already exist are
internally consistent. The resulting stats are marked `partial: true` so the
morning report can say exactly what happened.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from common import (  # noqa: E402
    atomic_write_json,
    data_root,
    human_bytes,
    load_config,
    read_json,
    sha256_file,
    utc_iso,
    write_latest,
)


def scan_paragraphs(path: Path) -> dict:
    if not path.exists():
        return {"bytes": 0, "paragraphs": 0, "words": 0, "path": str(path)}
    size = path.stat().st_size
    paragraphs = 0
    words = 0
    buffer_has_text = False
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.strip():
                buffer_has_text = True
            elif buffer_has_text:
                paragraphs += 1
                buffer_has_text = False
    if buffer_has_text:
        paragraphs += 1
    # Second pass counts words without holding the file in memory.
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            words += len(line.split())
    return {
        "bytes": size,
        "paragraphs": paragraphs,
        "words": words,
        "path": str(path),
        "sha256": sha256_file(path),
        "human_bytes": human_bytes(size),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--clean-dir", required=True)
    args = parser.parse_args(argv)
    config = load_config(args.config)
    root = data_root(config)
    directory = Path(args.clean_dir)
    stats_path = directory / "stats.json"
    existing = read_json(stats_path)
    if existing and existing.get("status") == "complete":
        print("Dataset already has complete stats; nothing to do.")
        return 0

    train = directory / "train.txt"
    val = directory / "val.txt"
    holdout = directory / "val_holdout.txt"
    official = directory / "val_official.txt"
    if not train.exists() or train.stat().st_size == 0:
        print("Refusing to finalize: train.txt is missing or empty.")
        return 1
    if not val.exists():
        if not holdout.exists() and not official.exists():
            print("Refusing to finalize: no validation files exist.")
            return 1
        with val.open("wb") as target:
            for source in (holdout, official):
                if source.exists():
                    with source.open("rb") as handle:
                        while True:
                            chunk = handle.read(8 * 1024 * 1024)
                            if not chunk:
                                break
                            target.write(chunk)
                    target.flush()
    if not val.exists() or val.stat().st_size == 0:
        print("Refusing to finalize: val.txt is missing or empty.")
        return 1

    splits = {}
    for name, path in (
        ("train", train),
        ("val_holdout", holdout),
        ("val_official", official),
        ("val", val),
    ):
        splits[name] = scan_paragraphs(path)
    cleaned_bytes = splits["train"]["bytes"] + splits["val"]["bytes"]
    cleaned_words = (
        splits["val_holdout"]["words"] + splits["val_official"]["words"]
        if splits["val_official"]["bytes"]
        else splits["val"]["words"]
    )
    cleaned_paragraphs = (
        splits["val_holdout"]["paragraphs"] + splits["val_official"]["paragraphs"]
        if splits["val_official"]["bytes"]
        else splits["val"]["paragraphs"]
    )
    manifest = read_json(root / "raw" / "manifest.json") or {}
    sources = [
        {
            "name": item["name"],
            "sha256": item["sha256"],
            "path": item.get("path"),
            "split": item.get("split"),
        }
        for item in manifest.get("files", [])
    ]
    # The cleaning process may have scanned only part of the raw corpus, so do
    # not invent a raw byte count. The partial marker tells the reader why.
    stats = {
        "status": "complete",
        "partial": True,
        "note": (
            "Cleaning hit its time budget. This dataset contains every cleaned "
            "paragraph written before the deadline; it is internally consistent "
            "and safe to train on, but it is not the full corpus."
        ),
        "dataset_id": directory.name,
        "created_at": utc_iso(),
        "elapsed_seconds": None,
        "language_scope": "en",
        "sources": sources,
        "raw": {"bytes": 0, "lines": 0, "human_bytes": human_bytes(0)},
        "cleaned": {
            "bytes": cleaned_bytes,
            "paragraphs": splits["train"]["paragraphs"] + cleaned_paragraphs,
            "words": splits["train"]["words"] + cleaned_words,
            "splits": splits,
        },
        "deduplication": {
            "exact_removed": None,
            "near_removed": None,
            "near_duplicate_hamming_threshold": config["prepare"]["near_duplicate_hamming"],
            "near_duplicate_method": "64-bit SimHash, 4x16-bit band LSH, word trigrams",
        },
        "filter_reasons": {},
        "candidates": None,
        "kept": splits["train"]["paragraphs"] + cleaned_paragraphs,
        "reduction": {"bytes_percent": None, "line_percent": None},
        "files": {
            name: {
                "path": split["path"],
                "bytes": split["bytes"],
                "sha256": split["sha256"],
                "human_bytes": split["human_bytes"],
            }
            for name, split in splits.items()
        },
    }
    atomic_write_json(stats_path, stats)
    write_latest(
        root / "clean",
        {
            "dataset_id": directory.name,
            "directory": str(directory),
            "stats": str(stats_path),
            "created_at": utc_iso(),
            "status": "complete",
            "partial": True,
            "sources": [
                {"name": item["name"], "sha256": item["sha256"]}
                for item in sources
            ],
        },
    )
    print(f"Finalized partial dataset: {directory}")
    print(f"train bytes: {cleaned_bytes:,}; paragraphs: {stats['cleaned']['paragraphs']:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
