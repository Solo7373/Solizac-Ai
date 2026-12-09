"""Build the morning report from whatever artifacts actually made it to disk."""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
from datetime import datetime
from pathlib import Path

from common import (
    PROJECT_ROOT,
    atomic_write_json,
    atomic_write_text,
    data_root,
    format_duration,
    human_bytes,
    load_config,
    read_json,
    read_jsonl,
    utc_iso,
)


def _resolve_run_root(value: str, config: dict) -> Path:
    if value != "latest":
        return Path(value)
    root = data_root(config)
    pointer = read_json(root / "runs" / "LATEST.json")
    if pointer and pointer.get("run_root"):
        return Path(pointer["run_root"])
    runs_dir = root / "runs"
    candidates = (
        sorted(
            (path for path in runs_dir.iterdir() if path.is_dir()),
            key=lambda path: path.name,
            reverse=True,
        )
        if runs_dir.exists()
        else []
    )
    if not candidates:
        raise FileNotFoundError(f"No overnight runs found under {runs_dir}")
    return candidates[0]


def _sparkline(values: list[float], width: int = 48) -> str:
    if not values:
        return ""
    if len(values) > width:
        step = len(values) / width
        sampled = [values[min(len(values) - 1, int(index * step))] for index in range(width)]
    else:
        sampled = values
    low, high = min(sampled), max(sampled)
    if high - low < 1e-9:
        return "_" * len(sampled)
    blocks = "_.-~=*#%@"
    result = []
    for value in sampled:
        index = int((value - low) / (high - low) * (len(blocks) - 1))
        result.append(blocks[index])
    return "".join(result)


def _fmt(value, digits=4, fallback="n/a") -> str:
    if value is None:
        return fallback
    if isinstance(value, float):
        if not math.isfinite(value):
            return fallback
        return f"{value:.{digits}f}"
    return str(value)


def _safe_read_jsonl(path: Path, limit: int = 100000) -> list[dict]:
    return read_jsonl(path, limit=limit)


def generate_report(run_root: Path, config: dict, logger=None) -> Path:
    state = read_json(run_root / "state.json", {}) or {}
    artifacts = state.get("artifacts", {})
    training_root = run_root / "training"
    if not training_root.exists():
        # Smoke tests and manual runs keep their run directories directly here.
        training_root = run_root
    runs = []
    if training_root.exists():
        for run_dir in sorted(training_root.iterdir()):
            if not run_dir.is_dir():
                continue
            record = read_json(run_dir / "run.json")
            if not record:
                continue
            record["run_dir"] = str(run_dir)
            evals = _safe_read_jsonl(run_dir / "evals.jsonl")
            record["evals"] = evals
            record["final_val"] = evals[-1]["val_loss"] if evals else None
            record["final_ppl"] = evals[-1]["val_ppl"] if evals else None
            record["final_bpb"] = evals[-1]["val_bpb"] if evals else None
            best_eval = None
            best_val = record.get("best_val")
            if evals and best_val is not None:
                for row in evals:
                    if float(row.get("val_loss", float("inf"))) <= float(best_val) + 1e-12:
                        best_eval = row
                        break
            if best_eval is None and evals:
                best_eval = min(evals, key=lambda row: row.get("val_loss", float("inf")))
            record["best_eval"] = best_eval
            tokens_per_byte = record.get("val_tokens_per_byte")
            if tokens_per_byte and record.get("best_val") is not None:
                record["best_bpb"] = (
                    float(record["best_val"])
                    / math.log(2)
                    * float(tokens_per_byte)
                )
            elif best_eval and "val_bpb" in best_eval:
                record["best_bpb"] = best_eval["val_bpb"]
            metrics = _safe_read_jsonl(run_dir / "metrics.jsonl")
            record["loss_curve"] = [row["loss"] for row in metrics if "loss" in row]
            samples = _safe_read_jsonl(run_dir / "samples.jsonl")
            best_step_value = record.get("best_step")
            best_step = int(
                best_step_value
                if best_step_value is not None
                else (record.get("step") or 0)
            )
            at_or_before_best = [
                sample
                for sample in samples
                if int(sample.get("step", 10**18)) <= best_step
            ]
            selected = at_or_before_best[-1] if at_or_before_best else (samples[-1] if samples else None)
            record["samples"] = selected["samples"] if selected else []
            runs.append(record)
    if state.get("status", "unknown") != "running":
        for run in runs:
            if run.get("status") == "running":
                run["status"] = "interrupted"
    completed = [run for run in runs if run.get("status") == "completed"]
    best_run = None
    for run in runs:
        val = run.get("best_val")
        if val is None:
            continue
        if best_run is None or float(val) < float(best_run.get("best_val", float("inf"))):
            best_run = run
    status = state.get("status", "unknown")
    started = state.get("started_at", "")
    ended = state.get("ended_at", utc_iso() if status != "running" else "")
    resource_rows = _safe_read_jsonl(run_root / "resources.jsonl")
    peak_cpu = max((row.get("cpu_percent", 0) for row in resource_rows), default=0)
    peak_ram = max((row.get("ram_percent", 0) for row in resource_rows), default=0)
    min_disk = min((row.get("disk_free_gb", 0) for row in resource_rows), default=0)
    batteries = [
        row.get("battery_percent") for row in resource_rows if row.get("battery_percent") is not None
    ]
    min_battery = min(batteries) if batteries else None
    errors = state.get("errors", [])
    steps = state.get("steps", [])
    best_model_pointer = read_json(data_root(config) / "models" / "BEST.json") or {}
    if best_model_pointer.get("overnight_id") and best_model_pointer.get("overnight_id") != run_root.name:
        best_model_pointer = {}

    lines: list[str] = []
    lines.append("# Morning Report - Personal AI English LM")
    lines.append("")
    lines.append(f"Generated: **{utc_iso()}**")
    lines.append("")
    overall = {
        "completed": "COMPLETED",
        "partial": "PARTIAL",
        "failed": "FAILED",
        "running": "STILL RUNNING or INTERRUPTED",
    }.get(status, status.upper())
    lines.append(f"## Status: **{overall}**")
    lines.append("")
    if status == "running":
        lines.append(
            "The orchestrator did not write a final status. The machine may have slept, "
            "rebooted, or the process may have been stopped. Check the heartbeat files and "
            "the last checkpoints before starting a new run."
        )
        lines.append("")
    if errors:
        lines.append("The job recorded one or more errors. They are reproduced verbatim below; "
                     "nothing is marked complete unless its artifacts exist.")
        lines.append("")
    lines.append("## At a glance")
    lines.append("")
    lines.append(f"- Started: `{started or 'unknown'}`")
    lines.append(f"- Ended: `{ended or 'not finished'}`")
    if state.get("duration_seconds"):
        lines.append(f"- Wall time: **{format_duration(state['duration_seconds'])}**")
    lines.append(f"- Runs launched: **{len(runs)}** | completed: **{len(completed)}**")
    if best_run:
        lines.append(
            f"- Best validation loss: **{_fmt(best_run.get('best_val'), 6)}** "
            f"(run `{best_run.get('run_name')}`, step "
            f"{best_run.get('best_step') if best_run.get('best_step') is not None else best_run.get('step')})"
        )
        best_eval = best_run.get("best_eval") or {}
        if best_eval.get("val_ppl") is not None:
            lines.append(
                f"- Best-val token perplexity: **{_fmt(best_eval.get('val_ppl'), 2)}** | "
                f"bits/byte: **{_fmt(best_run.get('best_bpb'), 4)}**"
            )
    else:
        lines.append("- No usable validation result was produced.")
    lines.append("")

    lines.append("## Pipeline timeline")
    lines.append("")
    lines.append("| Step | Status | Duration | Detail |")
    lines.append("| --- | --- | ---: | --- |")
    for step in steps:
        duration = step.get("seconds")
        duration_text = format_duration(duration) if duration is not None else "n/a"
        detail = (step.get("detail") or step.get("error") or "")
        detail = " ".join(detail.split()).replace("|", "/")
        if len(detail) > 180:
            detail = detail[:177] + "..."
        lines.append(
            f"| {step.get('name', '')} | {step.get('status', '')} | {duration_text} | {detail} |"
        )
    lines.append("")

    clean_stats = None
    if artifacts.get("clean_dir"):
        clean_stats = read_json(Path(artifacts["clean_dir"]) / "stats.json")
    if clean_stats:
        lines.append("## Corpus")
        lines.append("")
        raw = clean_stats.get("raw", {})
        cleaned = clean_stats.get("cleaned", {})
        dedup = clean_stats.get("deduplication", {})
        sources = clean_stats.get("sources") or [{}]
        lines.append(
            f"Source: **{sources[0].get('name', 'English corpus')}** "
            f"(English only; no Luganda or personal data)"
        )
        lines.append("")
        if clean_stats.get("partial"):
            lines.append(
                "> **Partial corpus warning:** cleaning hit its time budget. This "
                "dataset contains every paragraph cleaned before the deadline. It is "
                "internally consistent and safe to train on, but it is not the full "
                "corpus. See the note in `stats.json`."
            )
            lines.append("")
        raw_lines = raw.get("lines")
        lines.append(
            f"- Raw: **{raw.get('human_bytes', human_bytes(raw.get('bytes', 0)))}**, "
            + (f"{raw_lines:,} lines" if isinstance(raw_lines, int) and raw_lines else "line count unavailable")
        )
        lines.append(f"- Clean: **{human_bytes(cleaned.get('bytes', 0))}**, "
                     f"{cleaned.get('paragraphs', 0):,} paragraphs, "
                     f"{cleaned.get('words', 0):,} words")
        exact_removed = dedup.get("exact_removed")
        near_removed = dedup.get("near_removed")
        lines.append(
            "- Removed exact duplicates: **"
            + (f"{exact_removed:,}" if isinstance(exact_removed, int) else "n/a")
            + "** | near-duplicates: **"
            + (f"{near_removed:,}" if isinstance(near_removed, int) else "n/a")
            + "**"
        )
        reduction = clean_stats.get("reduction", {})
        bytes_percent = reduction.get("bytes_percent")
        line_percent = reduction.get("line_percent")
        lines.append(
            "- Reduction: **"
            + (f"{bytes_percent}%" if bytes_percent is not None else "n/a")
            + "** of bytes, **"
            + (f"{line_percent}%" if line_percent is not None else "n/a")
            + "** of lines"
        )
        splits = cleaned.get("splits", {})
        for split_name in ("train", "val"):
            split = splits.get(split_name, {})
            if split:
                lines.append(
                    f"- {split_name}: **{human_bytes(split.get('bytes', 0))}**, "
                    f"{split.get('paragraphs', 0):,} paragraphs, "
                    f"{split.get('words', 0):,} words"
                )
        filters = clean_stats.get("filter_reasons", {})
        top_filters = [
            f"{name} ({count:,})"
            for name, count in sorted(filters.items(), key=lambda item: -item[1])
            if name not in {"kept"} and count
        ][:8]
        if top_filters:
            lines.append(f"- Main filters: {', '.join(top_filters)}")
        lines.append("")

    tokenizer_report = None
    if artifacts.get("tokenizer_dir"):
        tokenizer_report = read_json(Path(artifacts["tokenizer_dir"]) / "report.json")
    if tokenizer_report:
        sample = tokenizer_report.get("sample", {})
        lines.append("## Tokenizer")
        lines.append("")
        lines.append(f"- Type: **{tokenizer_report.get('type')}** | vocab: "
                     f"**{tokenizer_report.get('vocab_size'):,}**")
        lines.append(f"- Compression: **{sample.get('chars_per_token')} chars/token** | "
                     f"unknown rate: **{sample.get('unknown_rate')}** | "
                     f"round-trip pass: **{sample.get('roundtrip_pass')}**")
        coverage = tokenizer_report.get("vocabulary", {}).get("coverage_by_top_k", {})
        if coverage:
            coverage_text = ", ".join(
                f"top {key}: {value:.1%}" for key, value in coverage.items()
            )
            lines.append(f"- Token coverage: {coverage_text}")
        rare = tokenizer_report.get("vocabulary", {}).get("rare_types")
        lines.append(f"- Rare vocabulary types: **{rare:,}**")
        lines.append("")

    shard_manifest = None
    if artifacts.get("tokenized_dir"):
        shard_manifest = read_json(Path(artifacts["tokenized_dir"]) / "dataset.json")
    if shard_manifest:
        lines.append("## Tokenized dataset")
        lines.append("")
        lines.append(f"- Format: **uint16 binary shards** | total tokens: "
                     f"**{shard_manifest.get('total_tokens', 0):,}** | shards: "
                     f"**{shard_manifest.get('total_shards', 0)}**")
        for split_name, split in shard_manifest.get("splits", {}).items():
            lines.append(
                f"- {split_name}: **{split.get('tokens', 0):,} tokens** in "
                f"{len(split.get('shards', []))} shard(s), "
                f"{split.get('tokens_per_byte')} tokens/byte"
            )
        lines.append("")

    lines.append("## Training runs")
    lines.append("")
    lines.append("| Run | Status | LR | Steps | Tokens | Best val | Best PPL | Best BPB | Duration |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for run in sorted(runs, key=lambda row: row.get("run_name", "")):
        duration = run.get("duration_seconds")
        duration_text = format_duration(duration) if duration is not None else "n/a"
        best_eval = run.get("best_eval") or {}
        lines.append(
            f"| {run.get('run_name')} | {run.get('status')} | "
            f"{_fmt(run.get('learning_rate'), 7)} | {run.get('step', 0):,} | "
            f"{run.get('tokens_seen', 0):,} | {_fmt(run.get('best_val'), 6)} | "
            f"{_fmt(best_eval.get('val_ppl'), 2)} | {_fmt(run.get('best_bpb'), 4)} | "
            f"{duration_text} |"
        )
    lines.append("")
    if runs:
        lines.append("### Validation loss curves")
        lines.append("")
        lines.append("Lower is better. Each character is one recorded evaluation.")
        lines.append("")
        for run in sorted(runs, key=lambda row: row.get("run_name", "")):
            values = [row["val_loss"] for row in run.get("evals", []) if "val_loss" in row]
            if not values:
                continue
            best_step = run.get("best_step")
            lines.append(
                f"- **{run.get('run_name')}**: {_fmt(values[0], 4)} -> "
                f"{_fmt(values[-1], 4)} (best {_fmt(run.get('best_val'), 4)}"
                + (f" @ step {best_step}" if best_step is not None else "")
                + ")"
            )
            lines.append("")
            lines.append("```text")
            lines.append(_sparkline(values))
            lines.append("```")
            lines.append("")

    if best_run:
        lines.append("## Best model")
        lines.append("")
        lines.append(f"- Run: **{best_run.get('run_name')}**")
        lines.append(f"- Best step: **{best_run.get('best_step', 'n/a')}**")
        lines.append(f"- Checkpoint: `{best_run.get('best_checkpoint')}`")
        lines.append(f"- Validation loss: **{_fmt(best_run.get('best_val'), 6)}**")
        if best_model_pointer:
            lines.append(f"- Promoted copy: `{best_model_pointer.get('checkpoint')}`")
            lines.append(f"- Promoted at: `{best_model_pointer.get('created_at')}`")
        curve = best_run.get("loss_curve", [])
        if curve:
            first = statistics.mean(curve[: min(20, len(curve))]) if curve else None
            last = statistics.mean(curve[-min(20, len(curve)):]) if curve else None
            lines.append(f"- Training loss: first {_fmt(first, 4)} -> last {_fmt(last, 4)}")
            lines.append("")
            lines.append("```text")
            lines.append(_sparkline(curve))
            lines.append("```")
        lines.append("")

    best_samples = best_run.get("samples", []) if best_run else []
    if best_samples:
        lines.append("## Sample generations")
        lines.append("")
        for index, sample in enumerate(best_samples, start=1):
            lines.append(f"### Sample {index}")
            lines.append("")
            lines.append("```text")
            lines.append(sample.get("text", "")[:1200].strip())
            lines.append("```")
            lines.append("")

    lines.append("## Resources and safety")
    lines.append("")
    lines.append(f"- Peak CPU: **{peak_cpu:.1f}%** | peak RAM: **{peak_ram:.1f}%**")
    if resource_rows:
        lines.append(f"- Minimum free disk observed: **{min_disk:.2f} GiB**")
    else:
        lines.append("- No resource samples were written (the run failed very early).")
    if min_battery is not None:
        lines.append(f"- Minimum battery observed: **{min_battery:.1f}%**")
    safety = config.get("safety", {})
    lines.append(f"- Disk guard: **{safety.get('min_free_gb')} GiB** | RAM guard: "
                 f"**{safety.get('max_ram_percent')}%**")
    lines.append(f"- Idle sleep suppression was requested for the whole run; a physical lid "
                 f"close can still sleep the laptop.")
    if state.get("resource_summary"):
        summary = state["resource_summary"]
        if summary.get("low_disk_flag") or summary.get("high_memory_flag"):
            lines.append(f"- Resource flags: `{json.dumps(summary)}`")
    lines.append("")

    lines.append("## Errors and warnings")
    lines.append("")
    if errors:
        seen_errors = set()
        for error in errors:
            key = str(error)[:300]
            if key in seen_errors:
                continue
            seen_errors.add(key)
            lines.append("```text")
            lines.append(str(error)[-5000:])
            lines.append("```")
    else:
        lines.append("No pipeline errors were recorded.")
    lines.append("")

    lines.append("## Artifacts")
    lines.append("")
    for key in ("clean_dir", "tokenizer_dir", "tokenized_dir"):
        if artifacts.get(key):
            lines.append(f"- {key}: `{artifacts[key]}`")
    if runs:
        lines.append(f"- Training runs: `{training_root}`")
    lines.append(f"- Raw logs and state: `{run_root}`")
    lines.append(f"- Morning report: `{PROJECT_ROOT / 'reports' / 'MORNING_REPORT.md'}`")
    if best_model_pointer:
        lines.append(f"- Best model pointer: `{data_root(config) / 'models' / 'BEST.json'}`")
    lines.append("")

    lines.append("## What this is, and what it is not")
    lines.append("")
    lines.append(
        "This is a real, if compact, decoder-only English language model trained from scratch "
        "on a cleaned public corpus. It is a baseline and a pipeline proof, not the final "
        "personal assistant. It has no phone access, no user data, no tool permissions and no "
        "instruction tuning yet. The next phase is supervised instruction tuning, a permissioned "
        "API layer, and explicit user-consent checks before any device data is requested."
    )
    lines.append("")
    lines.append("## Suggested next steps")
    lines.append("")
    lines.append("1. Inspect the sample generations and the loss curve above; decide whether the "
                 "baseline is worth continuing.")
    lines.append("2. Compare the base and branch runs. If the low-LR branch won, continue from its "
                 "checkpoint with a longer run at the same or lower learning rate.")
    lines.append("3. Add instruction/assistant data only after the base model and tokenizer are "
                 "stable. Keep Luganda as a separate later phase.")
    lines.append("4. When the API is added, make consent scoped and revocable, log every permission "
                 "use, and never train on personal device data without an explicit opt-in.")
    lines.append("")

    markdown = "\n".join(lines) + "\n"
    reports_dir = PROJECT_ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    dated = reports_dir / f"{run_root.name}.md"
    atomic_write_text(dated, markdown)
    atomic_write_text(reports_dir / "MORNING_REPORT.md", markdown)
    atomic_write_text(run_root / "MORNING_REPORT.md", markdown)
    atomic_write_json(
        reports_dir / "LATEST.json",
        {"run_root": str(run_root), "report": str(reports_dir / "MORNING_REPORT.md"), "generated_at": utc_iso()},
    )
    if logger:
        logger.info("Morning report written to %s", reports_dir / "MORNING_REPORT.md")
    return reports_dir / "MORNING_REPORT.md"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--run-root", default="latest")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    run_root = _resolve_run_root(args.run_root, config)
    report = generate_report(run_root, config)
    print(str(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
