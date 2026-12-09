"""Unattended overnight orchestrator for the English LM pipeline.

The process is intentionally conservative: it verifies artifacts before reuse,
keeps a deadline, writes state after every step, and never marks a step complete
because a child process merely started.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

from common import (
    PROJECT_ROOT,
    PowerGuard,
    ResourceMonitor,
    append_jsonl,
    atomic_write_json,
    data_root,
    environment_summary,
    format_duration,
    free_gb,
    human_bytes,
    load_config,
    read_json,
    read_latest,
    run_id,
    setup_logger,
    sha256_file,
    utc_iso,
)
from report import generate_report


class StepFailed(RuntimeError):
    pass


class State:
    def __init__(self, path: Path, payload: dict, logger):
        self.path = path
        self.payload = payload
        self.logger = logger
        self.save()

    def save(self) -> None:
        atomic_write_json(self.path, self.payload)

    def add_error(self, message: str) -> None:
        entry = f"{utc_iso()} {message}"
        self.payload.setdefault("errors", []).append(entry)
        self.logger.error(message)
        self.save()

    def step_start(self, name: str) -> None:
        step = {
            "name": name,
            "status": "running",
            "started_at": utc_iso(),
            "started_monotonic": time.monotonic(),
        }
        self.payload.setdefault("steps", []).append(step)
        self.payload["current_step"] = name
        self.save()

    def step_end(self, name: str, status: str, detail: str = "", error: str = "") -> None:
        for step in reversed(self.payload.get("steps", [])):
            if step.get("name") == name and step.get("status") == "running":
                step["status"] = status
                step["ended_at"] = utc_iso()
                step["seconds"] = round(
                    time.monotonic() - float(step.get("started_monotonic", time.monotonic())),
                    2,
                )
                step["detail"] = detail
                if error:
                    step["error"] = error
                break
        self.payload["current_step"] = None
        self.save()


def tail(path: Path, lines: int = 30) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def run_child(
    state: State,
    name: str,
    command: list[str],
    timeout_seconds: float,
    log_path: Path,
    env: dict,
    logger,
) -> None:
    if timeout_seconds < 15:
        raise StepFailed(f"Not enough time left to run {name}")
    state.step_start(name)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    logger.info("Starting %s (timeout %.1f min)", name, timeout_seconds / 60)
    logger.info("Command: %s", subprocess.list2cmdline(command))
    try:
        with log_path.open("ab") as handle:
            handle.write(
                f"\n===== {name} started {utc_iso()} =====\n".encode("utf-8")
            )
            handle.flush()
            process = subprocess.run(
                command,
                cwd=str(PROJECT_ROOT),
                stdout=handle,
                stderr=subprocess.STDOUT,
                env=env,
                timeout=timeout_seconds,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                if os.name == "nt"
                else 0,
            )
        elapsed = time.monotonic() - started
        if process.returncode != 0:
            message = (
                f"{name} exited with code {process.returncode} after "
                f"{format_duration(elapsed)}. Tail:\n{tail(log_path)}"
            )
            state.step_end(name, "failed", detail=message, error=message)
            state.add_error(message)
            raise StepFailed(message)
        state.step_end(name, "completed", detail=f"exit 0 in {format_duration(elapsed)}")
        logger.info("%s completed in %s", name, format_duration(elapsed))
    except subprocess.TimeoutExpired:
        message = (
            f"{name} exceeded its {format_duration(timeout_seconds)} timeout and was stopped. "
            f"Tail:\n{tail(log_path)}"
        )
        state.step_end(name, "failed", detail=message, error=message)
        state.add_error(message)
        raise StepFailed(message)
    except StepFailed:
        raise
    except Exception as exc:
        message = f"{name} failed: {exc!r}\n{traceback.format_exc()}\nTail:\n{tail(log_path)}"
        state.step_end(name, "failed", error=message)
        state.add_error(message)
        raise StepFailed(message) from exc


def _source_hashes_match(config: dict, pointer: dict | None) -> bool:
    if not pointer:
        return False
    expected = {
        item["name"]: item["sha256"]
        for group in ("train", "validation")
        for item in config["corpus"][group]
    }
    actual = {
        item.get("name"): item.get("sha256")
        for item in (pointer.get("sources") or [])
    }
    return expected == actual


def _valid_clean(config: dict, root: Path) -> tuple[Path, dict] | None:
    pointer = read_latest(root / "clean")
    if not pointer or pointer.get("status") != "complete":
        return None
    if not _source_hashes_match(config, pointer):
        return None
    directory = Path(pointer["directory"])
    stats = read_json(directory / "stats.json")
    if not stats or stats.get("status") != "complete":
        return None
    train = directory / "train.txt"
    val = directory / "val.txt"
    if not train.exists() or not val.exists():
        return None
    return directory, stats


def _valid_tokenizer(config: dict, root: Path, dataset_id: str) -> tuple[Path, dict] | None:
    pointer = read_latest(root / "tokenizer")
    if not pointer or pointer.get("status") != "complete":
        return None
    if pointer.get("dataset_id") != dataset_id:
        return None
    directory = Path(pointer["directory"])
    report = read_json(directory / "report.json")
    if not report or report.get("status") != "complete":
        return None
    tokenizer_file = directory / "tokenizer.json"
    if not tokenizer_file.exists():
        return None
    try:
        actual = sha256_file(tokenizer_file)
    except OSError:
        return None
    if actual != report.get("tokenizer_sha256"):
        return None
    return directory, report


def _valid_tokenized(
    config: dict, root: Path, dataset_id: str, tokenizer_hash: str
) -> tuple[Path, dict] | None:
    pointer = read_latest(root / "tokenized")
    if not pointer or pointer.get("status") != "complete":
        return None
    if pointer.get("dataset_id") != dataset_id:
        return None
    if pointer.get("tokenizer_sha256") != tokenizer_hash:
        return None
    directory = Path(pointer["directory"])
    manifest = read_json(directory / "dataset.json")
    if not manifest or manifest.get("status") != "complete":
        return None
    for split in manifest.get("splits", {}).values():
        for shard in split.get("shards", []):
            path = Path(shard["path"])
            if not path.exists() or path.stat().st_size != int(shard["tokens"]) * 2:
                return None
    return directory, manifest


def preflight(config: dict, logger) -> None:
    logger.info("Environment: %s", json.dumps(environment_summary()))
    try:
        import numpy
        import pyarrow
        import psutil
        import tokenizers
        import torch

        logger.info(
            "Dependencies: torch=%s numpy=%s tokenizers=%s pyarrow=%s psutil=%s",
            torch.__version__,
            numpy.__version__,
            tokenizers.__version__,
            pyarrow.__version__,
            psutil.__version__,
        )
        logger.info(
            "Torch threads will be capped at %s; CUDA available: %s",
            config["training"]["threads"],
            torch.cuda.is_available(),
        )
    except Exception as exc:
        raise RuntimeError(f"Dependency check failed: {exc!r}") from exc
    root = data_root(config)
    root.mkdir(parents=True, exist_ok=True)
    free = free_gb(root)
    minimum = float(config["safety"]["min_free_gb"])
    logger.info("Data root %s | free %.2f GiB | guard %.2f GiB", root, free, minimum)
    if free < minimum:
        raise RuntimeError(f"Not enough free disk space: {free:.2f} GiB")
    try:
        import psutil

        battery = psutil.sensors_battery()
        if battery is not None:
            logger.info(
                "Battery: %.1f%% | plugged in: %s", battery.percent, battery.power_plugged
            )
            if config["safety"].get("abort_on_battery") and not battery.power_plugged:
                raise RuntimeError(
                    "The laptop is running on battery. Plug it in before starting an "
                    "overnight training run."
                )
            if battery.percent < float(config["safety"]["minimum_battery_percent"]):
                raise RuntimeError(
                    f"Battery is only {battery.percent:.1f}%; refusing to start"
                )
    except RuntimeError:
        raise
    except Exception as exc:
        logger.warning("Could not read battery status: %r", exc)
    if config.get("privacy", {}).get("personal_data_allowed"):
        raise RuntimeError(
            "Privacy guard: this pipeline is only allowed to learn from the public "
            "English corpus. Set personal_data_allowed to false."
        )
    logger.info(
        "Privacy scope: public English text only. No phone, SACCO, browser or personal "
        "data is read by this pipeline."
    )


def plan_training(
    remaining_seconds: float, config: dict, no_branches: bool
) -> dict:
    cfg = config["overnight"]
    minutes = max(0.0, remaining_seconds / 60.0)
    if minutes < float(cfg["minimum_train_minutes"]):
        raise RuntimeError(
            f"Only {minutes:.1f} training minutes left; "
            f"need at least {cfg['minimum_train_minutes']}"
        )
    branch_possible = (
        not no_branches
        and minutes >= float(cfg["branch_minimum_minutes"])
    )
    if branch_possible:
        base = minutes * float(cfg["base_share"])
        each = minutes * float(cfg["branch_share"])
    else:
        base = minutes
        each = 0.0
    return {
        "train_budget_minutes": round(minutes, 2),
        "base_minutes": round(base, 2),
        "branch_minutes": round(each, 2),
        "branch_possible": branch_possible,
    }


def _best_checkpoint(run_dir: Path) -> str | None:
    run = read_json(run_dir / "run.json") or {}
    path = run.get("best_checkpoint")
    if path and Path(path).exists():
        return path
    candidates = sorted((run_dir / "checkpoints").glob("best_*.pt"))
    return str(candidates[-1]) if candidates else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--duration-minutes", type=float, default=None)
    parser.add_argument("--no-branches", action="store_true")
    parser.add_argument(
        "--reuse",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Reuse validated clean/tokenizer/shards when possible (default: true)",
    )
    args = parser.parse_args(argv)
    config = load_config(args.config)
    root = data_root(config)
    identifier = "overnight_" + run_id()
    run_root = root / "runs" / identifier
    run_root.mkdir(parents=True, exist_ok=True)
    log_dir = run_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = setup_logger("orchestrator", log_dir / "orchestrator.log")
    duration_minutes = float(
        args.duration_minutes
        if args.duration_minutes is not None
        else config["overnight"]["duration_minutes"]
    )
    started_epoch = time.time()
    deadline_epoch = started_epoch + duration_minutes * 60
    state = State(
        run_root / "state.json",
        {
            "overnight_id": identifier,
            "run_root": str(run_root),
            "status": "running",
            "started_at": utc_iso(),
            "deadline_at": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(deadline_epoch)
            ),
            "duration_minutes": duration_minutes,
            "config_path": config["_config_path"],
            "privacy": config.get("privacy"),
            "steps": [],
            "errors": [],
            "artifacts": {},
            "training": {},
        },
        logger,
    )
    atomic_write_json(
        root / "runs" / "LATEST.json",
        {"overnight_id": identifier, "run_root": str(run_root), "started_at": utc_iso()},
    )
    logger.info("Overnight run %s", identifier)
    logger.info("Deadline: %s (%.1f minutes)", state.payload["deadline_at"], duration_minutes)
    logger.info("State file: %s", state.path)

    monitor = ResourceMonitor(
        run_root / "resources.jsonl",
        min_free_gb=float(config["safety"]["min_free_gb"]),
        max_ram_percent=float(config["safety"]["max_ram_percent"]),
        interval_seconds=float(config["safety"]["resource_sample_seconds"]),
    )
    env = os.environ.copy()
    env.update(
        {
            "PYTHONHASHSEED": "0",
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "TOKENIZERS_PARALLELISM": "false",
            "OMP_NUM_THREADS": str(config["training"]["threads"]),
            "MKL_NUM_THREADS": str(config["training"]["threads"]),
        }
    )
    power = PowerGuard(logger)
    exit_code = 1
    try:
        with power:
            monitor.start()
            preflight(config, logger)
            raw_manifest = None
            remaining = deadline_epoch - time.time()

            download_timeout = min(
                float(config["corpus"]["download_timeout_minutes"]) * 60,
                max(30, remaining - 60),
            )
            run_child(
                state,
                "download_corpus",
                [sys.executable, "-u", "src/download_corpus.py", "--config", config["_config_path"]],
                download_timeout,
                log_dir / "download.log",
                env,
                logger,
            )
            raw_manifest = read_json(root / "raw" / "manifest.json")
            if not raw_manifest or raw_manifest.get("status") != "complete":
                raise RuntimeError("Corpus download did not produce a complete manifest")

            clean_dir, clean_stats, clean_reused = None, None, False
            if args.reuse:
                reusable = _valid_clean(config, root)
                if reusable:
                    clean_dir, clean_stats = reusable
                    clean_reused = True
                    state.step_start("prepare_data")
                    state.step_end(
                        "prepare_data",
                        "reused",
                        detail=f"reused complete dataset {clean_dir.name}",
                    )
                    logger.info("Reusing clean dataset %s", clean_dir)
            if clean_dir is None:
                remaining = deadline_epoch - time.time()
                prepare_timeout = min(45 * 60, max(60, remaining - 120))
                run_child(
                    state,
                    "prepare_data",
                    [sys.executable, "-u", "src/prepare_data.py", "--config", config["_config_path"], "--timeout-minutes", "40"],
                    prepare_timeout,
                    log_dir / "prepare.log",
                    env,
                    logger,
                )
                pointer = read_latest(root / "clean")
                if not pointer or pointer.get("status") != "complete":
                    raise RuntimeError("Data preparation did not publish a complete dataset")
                clean_dir = Path(pointer["directory"])
                clean_stats = read_json(clean_dir / "stats.json")
            state.payload["artifacts"]["clean_dir"] = str(clean_dir)
            state.payload["artifacts"]["clean_stats"] = str(clean_dir / "stats.json")
            state.save()

            tokenizer_dir, tokenizer_report, tokenizer_reused = None, None, False
            if args.reuse:
                reusable_tokenizer = _valid_tokenizer(config, root, clean_stats["dataset_id"])
                if reusable_tokenizer:
                    tokenizer_dir, tokenizer_report = reusable_tokenizer
                    tokenizer_reused = True
                    state.step_start("train_tokenizer")
                    state.step_end(
                        "train_tokenizer",
                        "reused",
                        detail=f"reused tokenizer {tokenizer_dir.name}",
                    )
                    logger.info("Reusing tokenizer %s", tokenizer_dir)
            if tokenizer_dir is None:
                remaining = deadline_epoch - time.time()
                tokenizer_timeout = min(25 * 60, max(60, remaining - 120))
                run_child(
                    state,
                    "train_tokenizer",
                    [
                        sys.executable,
                        "-u",
                        "src/train_tokenizer.py",
                        "--config",
                        config["_config_path"],
                        "--dataset-dir",
                        str(clean_dir),
                    ],
                    tokenizer_timeout,
                    log_dir / "tokenizer.log",
                    env,
                    logger,
                )
                pointer = read_latest(root / "tokenizer")
                if not pointer or pointer.get("status") != "complete":
                    raise RuntimeError("Tokenizer training did not publish a complete tokenizer")
                tokenizer_dir = Path(pointer["directory"])
                tokenizer_report = read_json(tokenizer_dir / "report.json")
            state.payload["artifacts"]["tokenizer_dir"] = str(tokenizer_dir)
            state.payload["artifacts"]["tokenizer_report"] = str(tokenizer_dir / "report.json")
            state.save()

            tokenized_dir, tokenized_manifest, tokenized_reused = None, None, False
            if args.reuse:
                reusable_tokenized = _valid_tokenized(
                    config,
                    root,
                    clean_stats["dataset_id"],
                    tokenizer_report["tokenizer_sha256"],
                )
                if reusable_tokenized:
                    tokenized_dir, tokenized_manifest = reusable_tokenized
                    tokenized_reused = True
                    state.step_start("tokenize_shards")
                    state.step_end(
                        "tokenize_shards",
                        "reused",
                        detail=f"reused token shards {tokenized_dir.name}",
                    )
                    logger.info("Reusing token shards %s", tokenized_dir)
            if tokenized_dir is None:
                remaining = deadline_epoch - time.time()
                tokenize_timeout = min(35 * 60, max(60, remaining - 120))
                run_child(
                    state,
                    "tokenize_shards",
                    [
                        sys.executable,
                        "-u",
                        "src/tokenize_shards.py",
                        "--config",
                        config["_config_path"],
                        "--dataset-dir",
                        str(clean_dir),
                        "--tokenizer-dir",
                        str(tokenizer_dir),
                        "--timeout-minutes",
                        "30",
                    ],
                    tokenize_timeout,
                    log_dir / "shards.log",
                    env,
                    logger,
                )
                pointer = read_latest(root / "tokenized")
                if not pointer or pointer.get("status") != "complete":
                    raise RuntimeError("Sharding did not publish a complete tokenized dataset")
                tokenized_dir = Path(pointer["directory"])
                tokenized_manifest = read_json(tokenized_dir / "dataset.json")
            state.payload["artifacts"]["tokenized_dir"] = str(tokenized_dir)
            state.payload["artifacts"]["tokenized_manifest"] = str(
                tokenized_dir / "dataset.json"
            )
            state.save()

            remaining = deadline_epoch - time.time() - float(
                config["overnight"]["finalize_reserve_minutes"]
            ) * 60
            plan = plan_training(remaining, config, args.no_branches)
            logger.info("Training plan: %s", json.dumps(plan))
            state.payload["training"]["plan"] = plan
            state.save()
            training_root = run_root / "training"
            training_root.mkdir(exist_ok=True)
            runs: list[dict] = []

            def launch_run(name: str, minutes: float, lr: float, init_from: str | None) -> dict:
                run_dir = training_root / name
                if run_dir.exists():
                    raise RuntimeError(f"Refusing to overwrite existing run directory {run_dir}")
                command = [
                    sys.executable,
                    "-u",
                    "src/train.py",
                    "--config",
                    config["_config_path"],
                    "--tokenized-dir",
                    str(tokenized_dir),
                    "--tokenizer-dir",
                    str(tokenizer_dir),
                    "--run-dir",
                    str(run_dir),
                    "--run-name",
                    name,
                    "--minutes",
                    f"{minutes:.3f}",
                    "--lr",
                    f"{lr:.8g}",
                    "--batch-size",
                    str(config["training"]["batch_size"]),
                    "--threads",
                    str(config["training"]["threads"]),
                    "--deadline-unix",
                    f"{deadline_epoch - 60:.0f}",
                ]
                if init_from:
                    command.extend(["--init-from", init_from])
                child_timeout = min(
                    max(60, minutes * 60 + 420),
                    max(60, deadline_epoch - time.time() - 60),
                )
                run_child(
                    state,
                    f"train_{name}",
                    command,
                    child_timeout,
                    log_dir / f"train_{name}.log",
                    env,
                    logger,
                )
                record = read_json(run_dir / "run.json") or {
                    "run_name": name,
                    "status": "failed",
                    "run_dir": str(run_dir),
                }
                record["run_dir"] = str(run_dir)
                runs.append(record)
                if record.get("status") != "completed":
                    raise StepFailed(f"Training run {name} did not complete")
                logger.info(
                    "Run %s: step %s, tokens %s, best val %s",
                    name,
                    record.get("step"),
                    f"{record.get('tokens_seen', 0):,}",
                    record.get("best_val"),
                )
                return record

            base_record = None
            try:
                base_record = launch_run(
                    "base",
                    float(plan["base_minutes"]),
                    float(config["training"]["learning_rate_base"]),
                    None,
                )
            except Exception as exc:
                logger.error("Base run did not complete: %s", exc)
                state.add_error(f"Base training failed: {exc}")

            if base_record and plan["branch_possible"]:
                base_best = _best_checkpoint(training_root / "base")
                if not base_best:
                    state.add_error("No base checkpoint available for branch runs")
                else:
                    for name, key in (
                        ("branch_low", "learning_rate_low"),
                        ("branch_high", "learning_rate_high"),
                    ):
                        remaining = (
                            deadline_epoch
                            - time.time()
                            - float(config["overnight"]["finalize_reserve_minutes"]) * 60
                        )
                        branch_minutes = min(float(plan["branch_minutes"]), remaining / 60)
                        branch_run_minimum = float(
                            config["overnight"].get("branch_run_minimum_minutes", 5)
                        )
                        if branch_minutes < branch_run_minimum:
                            message = f"Skipping {name}: only {branch_minutes:.1f} minutes left"
                            logger.warning(message)
                            state.add_error(message)
                            continue
                        try:
                            launch_run(
                                name,
                                branch_minutes,
                                float(config["training"][key]),
                                base_best,
                            )
                        except Exception as exc:
                            logger.error("Branch %s did not complete: %s", name, exc)
                            state.add_error(f"Branch {name} failed: {exc}")

            completed = [
                read_json(path / "run.json")
                for path in training_root.iterdir()
                if path.is_dir() and (path / "run.json").exists()
            ]
            completed = [record for record in completed if record and record.get("status") == "completed"]
            best = None
            for record in completed:
                checkpoint = record.get("best_checkpoint")
                if not checkpoint or not Path(checkpoint).exists():
                    continue
                if best is None or float(record.get("best_val", 1e9)) < float(
                    best.get("best_val", 1e9)
                ):
                    best = record
            state.payload["training"]["runs"] = [
                {
                    "run_name": record.get("run_name"),
                    "status": record.get("status"),
                    "step": record.get("step"),
                    "tokens_seen": record.get("tokens_seen"),
                    "best_val": record.get("best_val"),
                    "tokens_per_second": round(
                        record.get("tokens_seen", 0)
                        / max(1.0, record.get("duration_seconds", 1)),
                        2,
                    )
                    if record.get("duration_seconds")
                    else None,
                    "run_dir": record.get("run_dir"),
                }
                for record in completed
            ]
            if best:
                source = Path(best["best_checkpoint"])
                models_dir = root / "models"
                models_dir.mkdir(exist_ok=True)
                promoted_step = best.get("best_step")
                if promoted_step is None:
                    promoted_step = best.get("step", 0)
                promoted = models_dir / (
                    f"best_overall__{identifier}__{best.get('run_name')}__"
                    f"step{int(promoted_step):07d}.pt"
                )
                if not promoted.exists():
                    shutil.copy2(source, promoted)
                pointer = {
                    "overnight_id": identifier,
                    "run_name": best.get("run_name"),
                    "best_step": best.get("best_step"),
                    "step": best.get("step"),
                    "val_loss": best.get("best_val"),
                    "checkpoint": str(promoted),
                    "source_checkpoint": str(source),
                    "dataset_id": best.get("dataset_id"),
                    "tokenizer_sha256": best.get("tokenizer_sha256"),
                    "tokenized_dir": str(tokenized_dir),
                    "tokenizer_dir": str(tokenizer_dir),
                    "created_at": utc_iso(),
                    "note": "Versioned copy. Previous best checkpoints are never deleted by promotion.",
                }
                existing = read_json(models_dir / "BEST.json") or {}
                existing_val = existing.get("val_loss")
                existing_file = existing.get("checkpoint")
                same_dataset = bool(existing) and (
                    existing.get("dataset_id") == pointer.get("dataset_id")
                )
                is_better = (
                    not existing
                    or not same_dataset
                    or existing_val is None
                    or not existing_file
                    or not Path(existing_file).exists()
                    or float(pointer["val_loss"]) < float(existing_val)
                )
                if is_better:
                    if existing:
                        append_jsonl(
                            models_dir / "BEST_HISTORY.jsonl",
                            {
                                **existing,
                                "replaced_at": utc_iso(),
                                "replaced_by": {
                                    "overnight_id": identifier,
                                    "checkpoint": str(promoted),
                                    "val_loss": best.get("best_val"),
                                },
                            },
                        )
                    atomic_write_json(models_dir / "BEST.json", pointer)
                    state.payload["training"]["best"] = pointer
                    logger.info("Promoted best checkpoint to %s", promoted)
                else:
                    candidate_path = models_dir / f"CANDIDATE_{identifier}.json"
                    atomic_write_json(candidate_path, pointer)
                    state.payload["training"]["candidate"] = pointer
                    logger.warning(
                        "Kept existing BEST.json (val %.6f) instead of this run's "
                        "candidate (val %.6f); candidate pointer: %s",
                        float(existing_val),
                        float(pointer["val_loss"]),
                        candidate_path,
                    )
            else:
                state.add_error("No completed run produced a usable best checkpoint")
            state.payload["training"]["completed_runs"] = len(completed)
            state.payload["status"] = (
                "completed"
                if completed and best and not state.payload.get("errors")
                else ("partial" if best or completed else "failed")
            )

        exit_code = 0 if state.payload["status"] in ("completed", "partial") else 1
    except Exception as exc:
        state.payload["status"] = "failed"
        message = f"Fatal pipeline error: {exc!r}\n{traceback.format_exc()}"
        state.add_error(message)
        exit_code = 1
    finally:
        try:
            monitor.stop()
            monitor.join(timeout=5)
            state.payload["resource_summary"] = monitor.summary()
        except Exception:
            pass
        state.payload["ended_at"] = utc_iso()
        state.payload["duration_seconds"] = round(time.time() - started_epoch, 2)
        state.save()
        try:
            report_path = generate_report(run_root, config, logger=logger)
            logger.info("Morning report: %s", report_path)
        except Exception:
            logger.error("Could not generate morning report:\n%s", traceback.format_exc())
        logger.info(
            "Run finished with status %s (%s)",
            state.payload.get("status"),
            format_duration(time.time() - started_epoch),
        )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
