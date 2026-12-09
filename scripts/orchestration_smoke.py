"""End-to-end orchestrator smoke test on a tiny synthetic corpus.

Runs the real `src/orchestrate.py` with a temporary config and data root:
download reuse -> clean -> tokenizer -> shards -> base -> branches ->
promotion -> morning report. It never touches the production data root.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from common import atomic_write_json, load_config, read_json, sha256_file  # noqa: E402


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
    ] * 40
    paragraphs[10:10] = [
        "== Heading ==\nThe morning sun rose over the quiet village and the people began their work.\n",
        "{| class=wikitable\n|- table markup that must be removed\n|}",
        "The rain fell softly on the roof as the family read by the light of a single lamp!",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"text": paragraphs}), path)


def main() -> int:
    root = Path(r"D:\AI\personal-ai-orch-smoke")
    if root.exists():
        shutil.rmtree(root)
    raw = root / "raw"
    raw.mkdir(parents=True)
    train = raw / "smoke_train.parquet"
    val = raw / "smoke_val.parquet"
    build_corpus(train)
    build_corpus(val)

    sources = []
    for name, path, split in (
        ("smoke_train.parquet", train, "train"),
        ("smoke_val.parquet", val, "validation"),
    ):
        sources.append(
            {
                "name": name,
                "url": "",
                "sha256": sha256_file(path),
                "size": path.stat().st_size,
                "split": split,
            }
        )
    atomic_write_json(
        raw / "manifest.json",
        {
            "status": "complete",
            "files": [
                {
                    "name": item["name"],
                    "path": str(raw / item["name"]),
                    "bytes": item["size"],
                    "sha256": item["sha256"],
                    "split": item["split"],
                    "reused": True,
                }
                for item in sources
            ],
            "total_bytes": sum(item["size"] for item in sources),
        },
    )

    config = load_config()
    config.update(
        {
            "data_root": str(root),
            "corpus": {
                **config["corpus"],
                "train": [
                    {
                        "name": sources[0]["name"],
                        "url": "",
                        "sha256": sources[0]["sha256"],
                        "size": sources[0]["size"],
                    }
                ],
                "validation": [
                    {
                        "name": sources[1]["name"],
                        "url": "",
                        "sha256": sources[1]["sha256"],
                        "size": sources[1]["size"],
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
            "overnight": {
                "duration_minutes": 5,
                "finalize_reserve_minutes": 0.4,
                "minimum_train_minutes": 1,
                "base_share": 0.50,
                "branch_share": 0.20,
                "branch_minimum_minutes": 0.5,
                "branch_run_minimum_minutes": 0.5,
            },
            "safety": {**config["safety"], "min_free_gb": 1.0},
        }
    )
    config_path = root / "smoke_overnight.json"
    atomic_write_json(config_path, config)

    command = [
        sys.executable,
        "-u",
        str(PROJECT_ROOT / "src" / "orchestrate.py"),
        "--config",
        str(config_path),
        "--duration-minutes",
        "5",
    ]
    completed = subprocess.run(command, cwd=str(PROJECT_ROOT), timeout=600)
    if completed.returncode != 0:
        print(f"ORCHESTRATION SMOKE FAIL: exit {completed.returncode}")
        return completed.returncode

    pointer = read_json(root / "runs" / "LATEST.json") or {}
    run_root = Path(pointer.get("run_root", ""))
    state = read_json(run_root / "state.json") or {}
    if state.get("status") not in ("completed", "partial"):
        print(f"ORCHESTRATION SMOKE FAIL: status {state.get('status')!r}")
        return 1
    report = PROJECT_ROOT / "reports" / "MORNING_REPORT.md"
    if not report.exists():
        print("ORCHESTRATION SMOKE FAIL: no morning report")
        return 1
    best = read_json(root / "models" / "BEST.json") or {}
    if not best.get("checkpoint") or not Path(best["checkpoint"]).exists():
        print("ORCHESTRATION SMOKE FAIL: no promoted checkpoint")
        return 1
    training_runs = [
        path.name
        for path in (run_root / "training").iterdir()
        if path.is_dir() and (path / "run.json").exists()
    ]
    print("ORCHESTRATION SMOKE PASS")
    print(json.dumps(
        {
            "status": state.get("status"),
            "runs": training_runs,
            "best_val": best.get("val_loss"),
            "report": str(report),
        },
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
