"""Time-bounded, checkpointed training of the compact English LM."""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import torch
from tokenizers import Tokenizer

from common import (
    PowerGuard,
    append_jsonl,
    atomic_write_json,
    atomic_write_text,
    data_root,
    environment_summary,
    format_duration,
    free_gb,
    human_bytes,
    load_config,
    read_json,
    setup_logger,
    sha256_file,
    utc_iso,
)
from model import GPT, GPTConfig


def atomic_torch_save(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    torch.save(payload, temp)
    os.replace(temp, path)


class ShardReader:
    def __init__(self, manifest: dict, split: str, logger, seed: int):
        self.logger = logger
        self.rng = np.random.default_rng(seed)
        self.shards: list[np.memmap] = []
        self.records: list[dict] = []
        for record in manifest["splits"][split]["shards"]:
            path = Path(record["path"])
            if not path.exists():
                raise FileNotFoundError(f"Token shard is missing: {path}")
            expected_bytes = int(record["tokens"]) * 2
            if path.stat().st_size != expected_bytes:
                raise RuntimeError(
                    f"Token shard size mismatch for {path}: "
                    f"{path.stat().st_size} != {expected_bytes}"
                )
            self.shards.append(
                np.memmap(path, dtype=np.uint16, mode="r", shape=(record["tokens"],))
            )
            self.records.append(record)
        if not self.shards:
            raise RuntimeError(f"No {split} shards found")
        weights = np.asarray(
            [record["tokens"] for record in self.records], dtype=np.float64
        )
        self.probabilities = weights / weights.sum()
        self.cumulative = np.cumsum(self.probabilities)
        self.total_tokens = int(weights.sum())

    def sample_batch(
        self, batch_size: int, block_size: int
    ) -> tuple[torch.Tensor, torch.Tensor]:
        xs = []
        ys = []
        for _ in range(batch_size):
            index = int(np.searchsorted(self.cumulative, self.rng.random()))
            index = min(index, len(self.shards) - 1)
            shard = self.shards[index]
            if len(shard) < block_size + 2:
                raise RuntimeError("A token shard is shorter than the model block size")
            offset = int(self.rng.integers(0, len(shard) - block_size - 1))
            xs.append(np.asarray(shard[offset : offset + block_size], dtype=np.int64))
            ys.append(
                np.asarray(shard[offset + 1 : offset + 1 + block_size], dtype=np.int64)
            )
        return torch.from_numpy(np.stack(xs)), torch.from_numpy(np.stack(ys))


def load_validation(
    manifest: dict, block_size: int, batch_size: int, num_batches: int
) -> list[tuple[torch.Tensor, torch.Tensor]]:
    chunks = []
    for record in manifest["splits"]["val"]["shards"]:
        path = Path(record["path"])
        chunks.append(np.memmap(path, dtype=np.uint16, mode="r", shape=(record["tokens"],)))
    if not chunks:
        raise RuntimeError("No validation tokens found")
    data = np.concatenate([np.asarray(chunk) for chunk in chunks])
    if len(data) < block_size + 2:
        raise RuntimeError("Validation split is too small")
    possible = len(data) - block_size - 1
    wanted = max(1, num_batches)
    offsets = np.linspace(0, possible, num=wanted, dtype=np.int64)
    batches = []
    for offset in offsets:
        actual_batch = max(1, min(batch_size, len(data) - int(offset) - block_size - 1))
        xs = []
        ys = []
        for index in range(actual_batch):
            start = int(offset) + index * block_size
            if start + block_size + 1 >= len(data):
                break
            xs.append(np.asarray(data[start : start + block_size], dtype=np.int64))
            ys.append(np.asarray(data[start + 1 : start + 1 + block_size], dtype=np.int64))
        if xs:
            batches.append((torch.from_numpy(np.stack(xs)), torch.from_numpy(np.stack(ys))))
    return batches


def checkpoint_sizes(directory: Path) -> dict:
    if not directory.exists():
        return {"bytes": 0, "files": 0}
    files = list(directory.glob("*.pt"))
    return {"bytes": sum(path.stat().st_size for path in files), "files": len(files)}


def prune_checkpoints(
    directory: Path,
    keep_periodic: int,
    keep_best: int,
    logger,
) -> None:
    periodic = sorted(directory.glob("ckpt_*.pt"))
    for path in periodic[:-keep_periodic] if len(periodic) > keep_periodic else []:
        try:
            path.unlink()
            logger.info("Pruned old periodic checkpoint %s", path.name)
        except OSError as exc:
            logger.warning("Could not prune %s: %r", path, exc)
    best = sorted(directory.glob("best_*.pt"))
    for path in best[:-keep_best] if len(best) > keep_best else []:
        try:
            path.unlink()
            logger.info("Pruned older best checkpoint %s", path.name)
        except OSError as exc:
            logger.warning("Could not prune %s: %r", path, exc)


class Trainer:
    def __init__(self, args, config: dict, logger):
        self.args = args
        self.config = config
        self.logger = logger
        self.device = torch.device(
            "cuda"
            if (
                str(getattr(args, "device", "cpu") or "cpu").lower() == "cuda"
                and torch.cuda.is_available()
            )
            else "cpu"
        )
        self.amp = bool(getattr(args, "amp", False)) and self.device.type == "cuda"
        self.scaler = (
            torch.cuda.amp.GradScaler(enabled=True) if self.amp and self.device.type == "cuda" else None
        )
        self.run_dir = Path(args.run_dir)
        last_checkpoint = self.run_dir / "checkpoints" / "last.pt"
        if not args.resume and (
            (self.run_dir / "run.json").exists() or last_checkpoint.exists()
        ):
            raise RuntimeError(f"Run directory already contains a run: {self.run_dir}")
        if args.resume and not last_checkpoint.exists():
            raise RuntimeError(
                f"--resume needs an existing {last_checkpoint} checkpoint"
            )
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.checkpoint_dir = self.run_dir / "checkpoints"
        self.checkpoint_dir.mkdir(exist_ok=True)
        self.metrics_path = self.run_dir / "metrics.jsonl"
        self.evals_path = self.run_dir / "evals.jsonl"
        self.samples_path = self.run_dir / "samples.jsonl"
        self.heartbeat_path = self.run_dir / "heartbeat.json"
        self.run_json_path = self.run_dir / "run.json"
        self.best_json_path = self.checkpoint_dir / "best.json"
        self.dataset = read_json(Path(args.tokenized_dir) / "dataset.json")
        if not self.dataset or self.dataset.get("status") != "complete":
            raise RuntimeError("Tokenized dataset is missing or incomplete")
        self.tokenizer = Tokenizer.from_file(str(Path(args.tokenizer_dir) / "tokenizer.json"))
        self.dataset_id = self.dataset["dataset_id"]
        self.tokenizer_sha = self.dataset["tokenizer_sha256"]
        self.training_cfg = config["training"]
        self.safety_cfg = config["safety"]
        self.batch_size = int(args.batch_size)
        self.block_size = int(config["model"]["block_size"])
        self.minutes = float(args.minutes)
        self.total_seconds = max(30.0, self.minutes * 60.0)
        self.end_monotonic = time.monotonic() + self.total_seconds
        if args.deadline_unix:
            self.end_monotonic = min(
                self.end_monotonic, float(args.deadline_unix) - time.time() + time.monotonic()
            )
        self.started_monotonic = time.monotonic()
        self.started_iso = utc_iso()
        self.step = 0
        self.tokens_seen = 0
        self.best_val = float("inf")
        self.best_step = 0
        self.best_checkpoint: str | None = None
        self.bad_steps = 0
        self.last_eval = 0.0
        self.last_checkpoint = 0.0
        self.last_heartbeat = 0.0
        self.last_log = 0.0
        self.latest_loss = None
        self.status = "running"
        self.error: str | None = None
        self.start_lr = float(args.lr)
        self.warmup_seconds = min(
            float(self.training_cfg["warmup_seconds"]), max(10.0, self.total_seconds * 0.03)
        )
        self.model: GPT | None = None
        self.optimizer: torch.optim.Optimizer | None = None
        self.val_batches: list[tuple[torch.Tensor, torch.Tensor]] = []
        self.val_tokens_per_byte = float(
            self.dataset["splits"]["val"].get("tokens_per_byte", 0.25)
        )
        self.val_bytes = int(self.dataset["splits"]["val"]["bytes"])

    def build_model(self) -> None:
        cfg = dict(self.config["model"])
        cfg["vocab_size"] = int(self.dataset["vocab_size"])
        checkpoint = None
        checkpoint_path = self.args.init_from
        if self.args.resume and not checkpoint_path:
            checkpoint_path = str(self.checkpoint_dir / "last.pt")
        if checkpoint_path:
            path = Path(checkpoint_path)
            if not path.exists():
                raise FileNotFoundError(f"Initial checkpoint is missing: {path}")
            checkpoint = torch.load(path, map_location="cpu", weights_only=False)
            if checkpoint.get("tokenizer_sha256") != self.tokenizer_sha:
                raise RuntimeError("Initial checkpoint uses a different tokenizer")
            if checkpoint.get("dataset_id") != self.dataset_id:
                if not self.args.allow_new_dataset:
                    raise RuntimeError(
                        "Initial checkpoint uses a different tokenized dataset; "
                        "pass --allow-new-dataset to continue training on a new mix"
                    )
                self.logger.info(
                    "Continuing from checkpoint dataset %s onto dataset %s",
                    checkpoint.get("dataset_id"),
                    self.dataset_id,
                )
            checkpoint_cfg = GPTConfig.from_dict(checkpoint["config"])
            if checkpoint_cfg.vocab_size != cfg["vocab_size"]:
                raise RuntimeError("Initial checkpoint vocabulary does not match dataset")
            cfg = checkpoint_cfg.to_dict()
            self.logger.info("Initializing model weights from %s", path)
        model_config = GPTConfig.from_dict(cfg)
        self.model = GPT(model_config)
        if checkpoint is not None:
            self.model.load_state_dict(checkpoint["model_state"])
        self.model.to(self.device)
        self.model.train()
        self.logger.info(
            "Model: %d parameters | layers=%d heads=%d width=%d block=%d vocab=%d",
            self.model.num_parameters(),
            model_config.n_layer,
            model_config.n_head,
            model_config.n_embd,
            model_config.block_size,
            model_config.vocab_size,
        )
        decay = []
        no_decay = []
        for name, parameter in self.model.named_parameters():
            if not parameter.requires_grad:
                continue
            if parameter.dim() >= 2 and "wte" not in name and "wpe" not in name:
                decay.append(parameter)
            else:
                no_decay.append(parameter)
        self.optimizer = torch.optim.AdamW(
            [
                {"params": decay, "weight_decay": float(self.training_cfg["weight_decay"])},
                {"params": no_decay, "weight_decay": 0.0},
            ],
            lr=self.start_lr,
            betas=(
                float(self.training_cfg["beta1"]),
                float(self.training_cfg["beta2"]),
            ),
        )
        if self.args.resume:
            if checkpoint is None:
                raise RuntimeError("--resume needs a checkpoint to resume from")
            if "optimizer_state" in checkpoint:
                self.optimizer.load_state_dict(checkpoint["optimizer_state"])
            self.step = int(checkpoint.get("step", 0))
            self.tokens_seen = int(checkpoint.get("tokens_seen", 0))
            self.best_val = float(checkpoint.get("best_val", float("inf")))
            best_pointer = read_json(self.best_json_path) or {}
            self.best_step = int(
                checkpoint.get("best_step")
                or best_pointer.get("step")
                or 0
            )
            best_checkpoint = best_pointer.get("checkpoint")
            if best_checkpoint and Path(best_checkpoint).exists():
                self.best_checkpoint = str(best_checkpoint)
            self.logger.info(
                "Resumed step %d (%s tokens seen), best val %.6f",
                self.step,
                f"{self.tokens_seen:,}",
                self.best_val,
            )

    def learning_rate(self, now: float) -> float:
        elapsed = now - self.started_monotonic
        if elapsed < self.warmup_seconds:
            return self.start_lr * max(0.02, elapsed / self.warmup_seconds)
        decay_span = max(1.0, self.total_seconds - self.warmup_seconds)
        progress = min(1.0, max(0.0, (elapsed - self.warmup_seconds) / decay_span))
        factor = 0.05 + 0.95 * 0.5 * (1.0 + math.cos(math.pi * progress))
        return self.start_lr * factor

    def update_heartbeat(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self.last_heartbeat < 5:
            return
        atomic_write_json(
            self.heartbeat_path,
            {
                "status": self.status,
                "time": utc_iso(),
                "step": self.step,
                "tokens_seen": self.tokens_seen,
                "last_loss": self.latest_loss,
                "elapsed_seconds": round(now - self.started_monotonic, 2),
                "tokens_per_second": round(
                    self.tokens_seen / max(1.0, now - self.started_monotonic), 2
                ),
            },
        )
        self.last_heartbeat = now

    def write_run_json(self, status: str | None = None) -> None:
        now = time.monotonic()
        payload = {
            "status": status or self.status,
            "run_name": self.args.run_name,
            "run_dir": str(self.run_dir),
            "started_at": self.started_iso,
            "updated_at": utc_iso(),
            "duration_seconds": round(now - self.started_monotonic, 2),
            "step": self.step,
            "tokens_seen": self.tokens_seen,
            "best_val": None if not math.isfinite(self.best_val) else self.best_val,
            "best_step": self.best_step,
            "best_checkpoint": self.best_checkpoint,
            "latest_loss": self.latest_loss,
            "learning_rate": self.start_lr,
            "batch_size": self.batch_size,
            "block_size": self.block_size,
            "val_tokens_per_byte": round(self.val_tokens_per_byte, 8),
            "minutes": self.minutes,
            "device": str(self.device),
            "amp": self.amp,
            "dataset_id": self.dataset_id,
            "tokenizer_sha256": self.tokenizer_sha,
            "initial_checkpoint": self.args.init_from,
            "checkpoints": checkpoint_sizes(self.checkpoint_dir),
            "error": self.error,
        }
        atomic_write_json(self.run_json_path, payload)

    def save_checkpoint(self, reason: str, periodic: bool = False) -> None:
        if self.model is None or self.optimizer is None:
            return
        directory = self.checkpoint_dir
        free = free_gb(directory)
        if free < float(self.safety_cfg["min_free_gb"]):
            prune_checkpoints(
                directory,
                int(self.training_cfg["keep_periodic_checkpoints"]),
                int(self.training_cfg["keep_best_checkpoints"]),
                self.logger,
            )
            free = free_gb(directory)
            if free < float(self.safety_cfg["min_free_gb"]):
                raise RuntimeError(
                    f"Checkpoint disk guard tripped: only {free:.2f} GiB free"
                )
        payload = {
            "model_state": self.model.state_dict(),
            "optimizer_state": self.optimizer.state_dict(),
            "config": self.model.config.to_dict(),
            "step": self.step,
            "tokens_seen": self.tokens_seen,
            "best_val": self.best_val,
            "best_step": self.best_step,
            "elapsed_seconds": round(time.monotonic() - self.started_monotonic, 2),
            "run_name": self.args.run_name,
            "tokenizer_sha256": self.tokenizer_sha,
            "dataset_id": self.dataset_id,
            "saved_at": utc_iso(),
            "reason": reason,
        }
        atomic_torch_save(payload, directory / "last.pt")
        if periodic:
            atomic_torch_save(payload, directory / f"ckpt_{self.step:07d}.pt")
            prune_checkpoints(
                directory,
                int(self.training_cfg["keep_periodic_checkpoints"]),
                int(self.training_cfg["keep_best_checkpoints"]),
                self.logger,
            )
        self.logger.info(
            "Checkpoint saved at step %d (%s): %s",
            self.step,
            reason,
            human_bytes(sum(path.stat().st_size for path in directory.glob("*.pt"))),
        )
        self.write_run_json()

    def save_best(self, val_loss: float) -> None:
        if self.model is None or self.optimizer is None:
            return
        if val_loss >= self.best_val:
            return
        self.best_val = val_loss
        self.best_step = self.step
        path = self.checkpoint_dir / f"best_{self.step:07d}.pt"
        payload = {
            "model_state": self.model.state_dict(),
            "config": self.model.config.to_dict(),
            "step": self.step,
            "tokens_seen": self.tokens_seen,
            "best_val": self.best_val,
            "best_step": self.best_step,
            "elapsed_seconds": round(time.monotonic() - self.started_monotonic, 2),
            "run_name": self.args.run_name,
            "tokenizer_sha256": self.tokenizer_sha,
            "dataset_id": self.dataset_id,
            "saved_at": utc_iso(),
            "reason": "validation best",
        }
        atomic_torch_save(payload, path)
        self.best_checkpoint = str(path)
        atomic_write_json(
            self.best_json_path,
            {
                "val_loss": self.best_val,
                "step": self.step,
                "checkpoint": str(path),
                "updated_at": utc_iso(),
            },
        )
        prune_checkpoints(
            self.checkpoint_dir,
            int(self.training_cfg["keep_periodic_checkpoints"]),
            int(self.training_cfg["keep_best_checkpoints"]),
            self.logger,
        )
        self.logger.info(
            "New best validation loss %.6f at step %d -> %s",
            self.best_val,
            self.step,
            path.name,
        )

    @torch.no_grad()
    def evaluate(self, final: bool = False) -> float:
        assert self.model is not None
        if not self.val_batches:
            raise RuntimeError("Validation batches were not initialized")
        self.model.eval()
        total_loss = 0.0
        total_tokens = 0
        for x, y in self.val_batches:
            x = x.to(self.device)
            y = y.to(self.device)
            _, loss = self.model(x, y)
            if not torch.isfinite(loss):
                raise RuntimeError(f"Non-finite validation loss at step {self.step}")
            total_loss += float(loss) * x.numel()
            total_tokens += x.numel()
        val_loss = total_loss / max(1, total_tokens)
        # Bits per byte: nats/token -> bits/token -> bits/byte.
        val_bpb = (
            val_loss
            / math.log(2)
            * max(1e-9, self.val_tokens_per_byte)
        )
        eval_record = {
            "timestamp": utc_iso(),
            "step": self.step,
            "tokens_seen": self.tokens_seen,
            "val_loss": val_loss,
            "val_ppl": math.exp(min(20.0, val_loss)),
            "val_bpb": val_bpb,
            "val_tokens": total_tokens,
            "elapsed_seconds": round(time.monotonic() - self.started_monotonic, 2),
            "lr": self.optimizer.param_groups[0]["lr"] if self.optimizer else None,
        }
        append_jsonl(self.evals_path, eval_record)
        self.logger.info(
            "Validation step %d: loss=%.6f ppl=%.2f bpb=%.4f",
            self.step,
            val_loss,
            eval_record["val_ppl"],
            val_bpb,
        )
        self.save_best(val_loss)
        self.generate_samples(final=final)
        self.model.train()
        return val_loss

    def generate_samples(self, final: bool = False) -> None:
        assert self.model is not None
        prompts = list(self.training_cfg["sample_prompts"])
        if not final:
            prompts = prompts[:2]
        generated = []
        for prompt in prompts:
            encoded = self.tokenizer.encode(prompt, add_special_tokens=False)
            if not encoded.ids:
                continue
            idx = torch.tensor([encoded.ids], dtype=torch.long)
            output = self.model.generate(
                idx,
                max_new_tokens=int(self.training_cfg["sample_tokens"]),
                temperature=float(self.training_cfg["sample_temperature"]),
                top_p=float(self.training_cfg["sample_top_p"]),
                eos_id=int(self.dataset["eos_id"]),
            )
            text = self.tokenizer.decode(output[0].tolist(), skip_special_tokens=True)
            generated.append({"prompt": prompt, "text": text})
        record = {
            "timestamp": utc_iso(),
            "step": self.step,
            "val_loss": None if not math.isfinite(self.best_val) else self.best_val,
            "samples": generated,
        }
        append_jsonl(self.samples_path, record)
        self.logger.info("Generated %d sample(s) at step %d", len(generated), self.step)

    def train(self) -> dict:
        self.logger.info("Training configuration: %s", json.dumps(self.args.__dict__, default=str))
        self.logger.info("Environment: %s", json.dumps(environment_summary()))
        self.logger.info(
            "Budget %.2f minutes | device %s | amp %s | dataset %s | val %.3f tokens/byte",
            self.minutes,
            self.device,
            self.amp,
            self.dataset_id,
            self.val_tokens_per_byte,
        )
        self.build_model()
        assert self.model is not None and self.optimizer is not None
        self.write_run_json()
        train_reader = ShardReader(self.dataset, "train", self.logger, self.args.seed)
        self.logger.info(
            "Train tokens: %d across %d shard(s)",
            train_reader.total_tokens,
            len(train_reader.shards),
        )
        self.val_batches = load_validation(
            self.dataset,
            self.block_size,
            int(self.training_cfg["eval_batch_size"]),
            int(self.training_cfg["eval_batches"]),
        )
        self.logger.info(
            "Validation: %d batches, %.4f tokens/byte, %s",
            len(self.val_batches),
            self.val_tokens_per_byte,
            human_bytes(self.val_bytes),
        )
        self.update_heartbeat(force=True)
        initial_val = self.evaluate(final=False)
        self.save_checkpoint("initial", periodic=True)
        self.last_eval = time.monotonic()
        self.last_checkpoint = time.monotonic()
        self.last_log = time.monotonic()

        while time.monotonic() < self.end_monotonic:
            now = time.monotonic()
            lr = self.learning_rate(now)
            for group in self.optimizer.param_groups:
                group["lr"] = lr
            try:
                x, y = train_reader.sample_batch(self.batch_size, self.block_size)
            except Exception:
                self.logger.error("Batch construction failed:\n%s", traceback.format_exc())
                raise
            x = x.to(self.device)
            y = y.to(self.device)
            try:
                _, loss = self.model(x, y)
            except RuntimeError as exc:
                message = str(exc)
                if "out of memory" in message.lower():
                    self.logger.error("Training OOM at step %d: %s", self.step, message)
                    self.save_checkpoint("oom")
                    raise
                raise
            if loss is None or not torch.isfinite(loss):
                self.bad_steps += 1
                self.logger.error(
                    "Non-finite training loss at step %d (%d consecutive); skipping step",
                    self.step,
                    self.bad_steps,
                )
                self.optimizer.zero_grad(set_to_none=True)
                if self.bad_steps >= 5:
                    self.save_checkpoint("non-finite-loss")
                    raise RuntimeError(
                        f"Training diverged: {self.bad_steps} consecutive non-finite losses"
                    )
                continue
            self.bad_steps = 0
            if self.scaler is not None:
                self.scaler.scale(loss).backward()
                torch.nn.utils.clip_grad_norm_(
                    self.model.parameters(), float(self.training_cfg["grad_clip"])
                )
                self.scaler.step(self.optimizer)
                self.scaler.update()
                self.optimizer.zero_grad(set_to_none=True)
            else:
                loss.backward()
                torch.nn.utils.clip_grad_norm_(
                    self.model.parameters(), float(self.training_cfg["grad_clip"])
                )
                self.optimizer.step()
                self.optimizer.zero_grad(set_to_none=True)
            self.step += 1
            self.tokens_seen += int(x.numel())
            self.latest_loss = float(loss.detach())
            elapsed = time.monotonic() - self.started_monotonic

            if self.step % 10 == 0:
                append_jsonl(
                    self.metrics_path,
                    {
                        "timestamp": utc_iso(),
                        "step": self.step,
                        "loss": self.latest_loss,
                        "lr": lr,
                        "tokens_seen": self.tokens_seen,
                        "elapsed_seconds": round(elapsed, 2),
                        "tokens_per_second": round(
                            self.tokens_seen / max(1e-9, elapsed), 2
                        ),
                    },
                )
            now = time.monotonic()
            if now - self.last_log > 30:
                self.logger.info(
                    "step %d | loss %.4f | lr %.3e | %d tokens | %.0f tok/s",
                    self.step,
                    self.latest_loss,
                    lr,
                    self.tokens_seen,
                    self.tokens_seen / max(1e-9, elapsed),
                )
                self.last_log = now
            self.update_heartbeat()
            if now - self.last_eval >= float(self.training_cfg["eval_every_seconds"]):
                self.evaluate()
                self.last_eval = time.monotonic()
            if now - self.last_checkpoint >= float(
                self.training_cfg["checkpoint_every_seconds"]
            ):
                self.save_checkpoint("periodic", periodic=True)
                self.last_checkpoint = time.monotonic()
            if now - self.started_monotonic > self.total_seconds:
                break

        final_val = self.evaluate(final=True)
        self.save_checkpoint("final")
        self.status = "completed"
        self.write_run_json(status="completed")
        result = {
            "status": "completed",
            "run_name": self.args.run_name,
            "run_dir": str(self.run_dir),
            "step": self.step,
            "tokens_seen": self.tokens_seen,
            "initial_val": initial_val,
            "final_val": final_val,
            "best_val": self.best_val,
            "best_step": self.best_step,
            "best_checkpoint": self.best_checkpoint,
            "val_tokens_per_byte": round(self.val_tokens_per_byte, 8),
            "duration_seconds": round(time.monotonic() - self.started_monotonic, 2),
        }
        atomic_write_json(self.run_dir / "result.json", result)
        self.logger.info(
            "Training completed: %d steps, %s tokens, best val %.6f",
            self.step,
            f"{self.tokens_seen:,}",
            self.best_val,
        )
        print(json.dumps(result))
        return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--tokenized-dir", required=True)
    parser.add_argument("--tokenizer-dir", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--run-name", required=True)
    parser.add_argument("--minutes", type=float, required=True)
    parser.add_argument("--lr", type=float, required=True)
    parser.add_argument("--batch-size", type=int, default=24)
    parser.add_argument("--seed", type=int, default=1337)
    parser.add_argument("--threads", type=int, default=3)
    parser.add_argument("--device", type=str, default="cpu", choices=["cpu", "cuda"])
    parser.add_argument("--amp", action="store_true")
    parser.add_argument("--init-from", default=None)
    parser.add_argument(
        "--allow-new-dataset",
        action="store_true",
        help="Continue from a checkpoint whose dataset_id differs (same tokenizer)",
    )
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--deadline-unix", type=float, default=None)
    args = parser.parse_args(argv)
    if args.minutes < 0.2:
        raise SystemExit("Training minutes must be at least 0.2 for a smoke test")
    config = load_config(args.config)
    torch.set_num_threads(max(1, args.threads))
    if args.device.lower() == "cuda" and not torch.cuda.is_available():
        raise SystemExit("--device cuda requested but no CUDA device is available")
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    run_dir = Path(args.run_dir)
    logger = setup_logger(f"train_{args.run_name}", run_dir / "train.log", console=True)
    trainer = None
    try:
        with PowerGuard(logger):
            trainer = Trainer(args, config, logger)
            trainer.train()
        return 0
    except Exception:
        error_text = traceback.format_exc()
        logger.error("Training failed:\n%s", error_text)
        if trainer is not None:
            trainer.status = "failed"
            trainer.error = error_text.splitlines()[-1] if error_text else "unknown"
            try:
                trainer.save_checkpoint("failure")
            except Exception:
                logger.error("Emergency checkpoint failed:\n%s", traceback.format_exc())
            try:
                trainer.write_run_json(status="failed")
            except Exception:
                logger.error("Could not update run.json:\n%s", traceback.format_exc())
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
