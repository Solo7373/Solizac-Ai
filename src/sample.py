"""Load a trained checkpoint and generate text from a prompt.

This is the smallest useful inference path: local, CPU-only, no API and no
network access. It is intentionally separate from the future permissioned API.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import torch
from tokenizers import Tokenizer

from common import data_root, load_config, read_json
from model import GPT, GPTConfig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--checkpoint", default=None)
    parser.add_argument("--tokenizer", default=None)
    parser.add_argument("--prompt", default="The morning sun")
    parser.add_argument("--tokens", type=int, default=120)
    parser.add_argument("--temperature", type=float, default=0.8)
    parser.add_argument("--top-p", type=float, default=0.92)
    parser.add_argument("--seed", type=int, default=1337)
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    config = load_config(args.config)
    root = data_root(config)
    pointer = read_json(root / "models" / "BEST.json") or {}
    checkpoint_path = Path(args.checkpoint or pointer.get("checkpoint", ""))
    tokenizer_dir = Path(args.tokenizer or pointer.get("tokenizer_dir", ""))
    if not checkpoint_path or not checkpoint_path.exists():
        raise SystemExit("No checkpoint found. Pass --checkpoint or finish an overnight run.")
    if not tokenizer_dir or not (tokenizer_dir / "tokenizer.json").exists():
        raise SystemExit("No tokenizer found. Pass --tokenizer.")
    torch.manual_seed(args.seed)
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    model_config = GPTConfig.from_dict(checkpoint["config"])
    model = GPT(model_config)
    model.load_state_dict(checkpoint["model_state"])
    model.eval()
    tokenizer = Tokenizer.from_file(str(tokenizer_dir / "tokenizer.json"))
    encoded = tokenizer.encode(args.prompt, add_special_tokens=False)
    if not encoded.ids:
        raise SystemExit("The prompt produced no tokens.")
    idx = torch.tensor([encoded.ids], dtype=torch.long)
    output = model.generate(
        idx,
        max_new_tokens=args.tokens,
        temperature=args.temperature,
        top_p=args.top_p,
        eos_id=tokenizer.token_to_id("<|endoftext|>"),
    )
    text = tokenizer.decode(output[0].tolist(), skip_special_tokens=True)
    print(f"checkpoint: {checkpoint_path}")
    print(f"step: {checkpoint.get('step')} | val: {checkpoint.get('best_val')}")
    print(f"tokens: {output.size(1)} | prompt: {args.prompt!r}")
    print("-" * 72)
    print(text)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        import traceback

        traceback.print_exc()
        raise SystemExit(1)
