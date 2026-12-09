"""Fast end-to-end smoke test on synthetic text.

This never touches the production data root. It creates a tiny parquet corpus,
cleans it, trains a tiny tokenizer, writes shards, trains for a few seconds and
prints the resulting artifacts.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from common import (  # noqa: E402
    atomic_write_json,
    load_config,
    read_json,
    read_latest,
    setup_logger,
    sha256_file,
)
from prepare_data import prepare_dataset  # noqa: E402
from tokenize_shards import tokenize_dataset  # noqa: E402
from train_tokenizer import train_tokenizer  # noqa: E402


def build_corpus(path: Path) -> None:
    paragraphs = [
        "The morning sun rose over the quiet village and the people began their work.",
        "A small library stood beside the river, and its shelves held stories from many lands.",
        "The engineer tested the machine carefully before the long journey across the valley.",
        "Children carried water from the well while their parents prepared the evening meal.",
        "The old teacher said that patience is a form of courage because it changes the mind.",
        "In the market, traders spoke about the weather, the harvest, and the coming festival.",
        "The computer program printed a clear message when the input data was incomplete.",
        "A good assistant asks for permission before reading private information from a device.",
        "The rain fell softly on the roof as the family read by the light of a single lamp.",
        "The committee reviewed the plan and agreed that the next step should be small and safe.",
    ]
    paragraphs = paragraphs * 40
    # Add junk, markup, an exact duplicate and a near duplicate.
    paragraphs[10:10] = [
        "== Heading ==\nThe morning sun rose over the quiet village and the people began their work.\n",
        "{| class=wikitable\n|-\n| noisy table cell || another cell\n|}",
        "The rain fell softly on the roof as the family read by the light of a single lamp!",
    ]
    table = pa.table({"text": paragraphs})
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)


def main() -> int:
    root = Path(r"D:\AI\personal-ai-smoke")
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    raw = root / "raw"
    raw.mkdir(parents=True)
    train_path = raw / "smoke_train.parquet"
    val_path = raw / "smoke_val.parquet"
    build_corpus(train_path)
    build_corpus(val_path)
    entries = []
    for name, path in (("smoke_train.parquet", train_path), ("smoke_val.parquet", val_path)):
        entries.append(
            {
                "name": name,
                "path": str(path),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "split": "train" if "train" in name else "validation",
            }
        )
    atomic_write_json(
        raw / "manifest.json",
        {"status": "complete", "files": entries, "total_bytes": sum(e["bytes"] for e in entries)},
    )

    config = load_config()
    config.update(
        {
            "data_root": str(root),
            "corpus": {
                **config["corpus"],
                "train": [
                    {
                        "name": "smoke_train.parquet",
                        "url": "",
                        "sha256": entries[0]["sha256"],
                        "size": entries[0]["bytes"],
                    }
                ],
                "validation": [
                    {
                        "name": "smoke_val.parquet",
                        "url": "",
                        "sha256": entries[1]["sha256"],
                        "size": entries[1]["bytes"],
                    }
                ],
            },
            "prepare": {
                "min_words": 8,
                "max_chars": 4000,
                "holdout_every": 5,
                "near_duplicate_hamming": 3,
                "keep_versions": 1,
            },
            "tokenizer": {
                **config["tokenizer"],
                "vocab_size": 512,
                "min_frequency": 1,
                "sample_bytes": 1024 * 1024,
                "keep_versions": 1,
            },
            "tokenized": {"max_tokens_per_shard": 20000, "keep_versions": 1},
            "model": {
                "n_layer": 2,
                "n_head": 2,
                "n_embd": 64,
                "block_size": 64,
                "dropout": 0.1,
                "bias": True,
            },
            "training": {
                **config["training"],
                "batch_size": 8,
                "threads": 2,
                "eval_every_seconds": 5,
                "checkpoint_every_seconds": 8,
                "eval_batches": 4,
                "eval_batch_size": 4,
                "keep_periodic_checkpoints": 2,
                "keep_best_checkpoints": 2,
                "sample_tokens": 20,
            },
            "safety": {**config["safety"], "min_free_gb": 1.0},
        }
    )
    smoke_config_path = root / "smoke_config.json"
    atomic_write_json(smoke_config_path, config)
    logger = setup_logger("smoke", root / "smoke.log")
    logger.info("Smoke test root: %s", root)
    stats = prepare_dataset(config, logger, timeout_minutes=2)
    dataset_dir = Path(stats["files"]["train"]["path"]).parent
    tokenizer = train_tokenizer(config, logger, dataset_dir)
    tokenizer_dir = Path(tokenizer["files"]["tokenizer"]).parent
    shards = tokenize_dataset(config, logger, dataset_dir, tokenizer_dir, timeout_minutes=2)
    tokenized_dir = Path(shards["directory"])
    run_dir = root / "runs" / "smoke" / "base"
    command = [
        sys.executable,
        "-u",
        str(PROJECT_ROOT / "src" / "train.py"),
        "--config",
        str(smoke_config_path),
        "--tokenized-dir",
        str(tokenized_dir),
        "--tokenizer-dir",
        str(tokenizer_dir),
        "--run-dir",
        str(run_dir),
        "--run-name",
        "smoke_base",
        "--minutes",
        "0.5",
        "--lr",
        "0.002",
        "--batch-size",
        "8",
        "--threads",
        "2",
    ]
    completed = subprocess.run(command, cwd=str(PROJECT_ROOT), timeout=180)
    if completed.returncode != 0:
        logger.error("Smoke training failed with %d", completed.returncode)
        return completed.returncode
    result = read_json(run_dir / "result.json")
    if not result or result.get("status") != "completed":
        logger.error("Smoke training did not produce a result")
        return 1
    logger.info("Smoke result: %s", json.dumps(result))
    print("SMOKE PASS")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
