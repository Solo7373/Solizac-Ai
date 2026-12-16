# Personal AI - English Language Model Overnight Pipeline

This repository is the start of a from-scratch personal-assistant model: its
data pipeline, tokenizer, compact decoder-only Transformer, training loop,
checkpoints and morning report.

The first overnight phase is deliberately focused on **English text only**. It
does not read school, SACCO, browser, phone or personal data, and it does not
touch Luganda yet. Luganda remains a later phase.

> **Reality check:** this machine is a 2-core / 4-thread laptop with 4 GB RAM and
> no CUDA GPU. The model in this repo is a real but compact baseline (about
> 2.15M parameters), not the final assistant. The point of the overnight run is
> to validate the full pipeline, produce a usable small checkpoint, and give us
> real loss curves and sample generations to judge before scaling up.

## Solizac AI investor prototype

The repository also contains a runnable, local-first assistant prototype built
around the safety model this project needs: explicit, scoped, revocable consent
and a metadata-only audit trail. It chats, remembers, drafts replies, and
performs simulated workspace actions (messages, voice calls, message drafts,
notes, reminders, calendar) without reading any real inbox, browser or personal
data. For simple public-facts questions — “Who is the president of Uganda?”,
“How old is he?”, “Why is the sky blue?”, “What is KFC in full?” — it looks the
answer up on Wikipedia automatically, follows up on the previous public
subject, and cites the source. No personal data is sent, and unknown questions
get an honest “I don't know” rather than an invented answer. Workspace actions
still ask for scoped consent.

```text
run_solizac.cmd
```

For the **free guest demo** (no email, AI key or payment), run
`run_solizac_demo.cmd` instead and click **Try the demo — no sign-in** after the
browser opens. For **Solizac Teacher** locally, run `run_solizac_teacher.cmd`
and paste a Gemini API key at the hidden prompt; the key is kept only for that
window and never written to disk.

Then open <http://127.0.0.1:8765>. It is a browser-based website; the desktop
view adds a trust sidebar, and smaller screens move that sidebar behind a menu
button that opens it as a drawer. No app install is needed. The demo engine
needs no model download and fits on this laptop. Start with
[`prototype/README.md`](prototype/README.md) and the investor walkthrough in
[`docs/SOLIZAC_DEMO.md`](docs/SOLIZAC_DEMO.md). Launch steps are in
[`docs/DEPLOY_RENDER.md`](docs/DEPLOY_RENDER.md) using `render.free.yaml` for a
free preview (no card, email provider or AI key required — visitors click **Try
the demo — no sign-in** for a disposable guest workspace with fictional sample
data) or `render.yaml` for the durable launch shape, with day-2 monitoring,
secret rotation and restore procedures in [`docs/OPERATIONS.md`](docs/OPERATIONS.md).

The 2.15M-parameter model below remains the long-term R&D track; the prototype
uses deterministic planning plus curated/local language composition so a live
demo cannot hallucinate a workspace action.

## What the overnight job does

1. Downloads a hash-verified English corpus (WikiText-103 raw) from Hugging
   Face, with resumable downloads.
2. Normalises encodings, strips wiki/markup noise, filters non-English lines,
   removes exact and near-duplicate paragraphs, and splits train/validation.
3. Trains a byte-level BPE tokenizer and records vocabulary coverage,
   compression, unknown-token rate and encode/decode round-trip results.
4. Converts the clean text into `uint16` binary shards for fast random access.
5. Trains the Transformer for a bounded wall-clock budget, evaluates on held-out
   validation data, saves versioned checkpoints every ten minutes and writes
   sample generations.
6. Runs two short learning-rate branches from the base checkpoint for a
   controlled comparison.
7. Promotes the best checkpoint without deleting older checkpoints, then writes
   `reports/MORNING_REPORT.md`.

Every stage is idempotent: a rerun reuses a previously completed, hash-matched
artifact instead of redoing it. Failed stages never publish a `LATEST` pointer.

## Where things live

| Item | Path |
| --- | --- |
| Code | `C:\Users\MUKISA\OneDrive\Desktop\Projects\personal-ai` |
| Heavy data / shards / runs | `D:\AI\personal-ai-data` (outside OneDrive) |
| Python environment | `D:\AI\venv` |
| Morning report | `reports\MORNING_REPORT.md` |
| Latest run state | `D:\AI\personal-ai-data\runs\LATEST.json` |
| Best model pointer | `D:\AI\personal-ai-data\models\BEST.json` |

Heavy data is kept off OneDrive so a multi-hundred-megabyte corpus and
checkpoints do not sync in the background or create conflicts.

## Setup (already done on this machine)

```powershell
python -m venv D:\AI\venv
D:\AI\venv\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cpu torch
D:\AI\venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Start an overnight run

Plug the laptop in, keep the lid open, and double-click:

```text
run_overnight.cmd
```

Or from PowerShell:

```powershell
pwsh -File .\scripts\start_overnight.ps1 -DurationMinutes 210
```

The orchestrator asks Windows to suppress idle sleep/hibernate for the duration
of the process. It does **not** change permanent power settings. A physical lid
close can still sleep the machine, so leave the lid open.

Useful variants:

```powershell
# Smoked test in seconds; never touches production data.
D:\AI\venv\Scripts\python.exe .\scripts\smoke_test.py

# Run only the base model (no LR branches).
pwsh -File .\scripts\start_overnight.ps1 -NoBranches

# Check status while it runs.
pwsh -File .\scripts\status.ps1
```

## Morning checklist

1. Open `reports\MORNING_REPORT.md`.
2. Check the status is **COMPLETED** (not **PARTIAL** / **FAILED**).
3. Compare `base`, `branch_low` and `branch_high` validation losses.
4. Read the sample generations. They will be rough for a 2M-parameter CPU
   model; look for real English structure rather than polished prose.
5. Inspect the best checkpoint path in `D:\AI\personal-ai-data\models\BEST.json`.
6. If you continue training, use `--init-from` with the best checkpoint and a
   longer budget rather than starting from scratch.

Try the promoted model locally:

```powershell
D:\AI\venv\Scripts\python.exe src\sample.py `
  --prompt "A good assistant should" --tokens 120
```

A failed or partial run still leaves every completed step, all periodic
checkpoints, resource samples, stdout logs and a report explaining exactly what
happened.

## Resource and safety rules enforced by the code

- **Time budget:** the orchestrator has a hard wall-clock deadline. Training
  also stops itself by elapsed time, so a slow machine does not run forever.
- **Checkpoints:** `last.pt` is written atomically and versioned
  `ckpt_XXXXXXX.pt` files are kept on a rolling basis. Every new validation best
  is a new `best_XXXXXXX.pt` file; promotion to `models/` creates a new file.
- **Disk guard:** downloads, checkpoints and sharding check free space against
  `safety.min_free_gb` (default 3 GiB). Old periodic checkpoints are pruned
  before the guard is allowed to trip.
- **Memory/CPU:** three Torch threads on a four-thread CPU, a small model, batch
  size 12 and a 160-token context. Batch 12 is a deliberate safety margin on a
  4 GB laptop: batch 16 peaked at 685 MB and touched 94% system RAM, while batch
  12 peaked at 551 MB and ran slightly faster. A resource monitor records CPU,
  RAM, disk and battery every 20 seconds.
- **No silent failures:** every subprocess exit code, timeout and traceback is
  recorded in `state.json`, the step log and the morning report. A step is only
  marked complete after its output verifies.
- **No overwriting:** datasets, tokenizers, token shards, runs and best-model
  copies are versioned by timestamp. Retrieval uses `LATEST.json` pointers.
- **No personal data:** see [`docs/PRIVACY_AND_PERMISSIONS.md`](docs/PRIVACY_AND_PERMISSIONS.md).

## Model configuration

The baseline is a decoder-only Transformer with:

- 3 layers, 4 heads, width 128, context 160, dropout 0.1
- tied input/output embeddings, 12,000-token byte-level BPE vocabulary
- AdamW, cosine decay with warm-up, gradient clipping
- about 2.15M parameters

Expected throughput on this laptop is roughly 1,400-1,700 tokens/second with
three threads, depending on memory pressure. A 210-minute training budget
therefore sees roughly 16-20M tokens across the base + branch runs. That is
enough to show whether the pipeline and data are healthy, not enough to rival a
modern assistant model.

## Relational dialogue fine-tuning (R&D)

The Wikipedia-only checkpoint can continue as a text model, but it cannot hold a
casual conversation. [`docs/RELATIONAL_DIALOGUE.md`](docs/RELATIONAL_DIALOGUE.md)
defines the dialogue data contract, teacher-generation prompts (ChatGPT or
Gemini), validation, mixed shard building, training and evaluation.

The short version:

```powershell
# 1. Validate the seed plus any generated batches.
D:\AI\venv\Scripts\python.exe scripts\validate_dialogue.py `
  data\dialogue\seed.jsonl data\dialogue\generated_500.jsonl

# 2. Build dialogue + Wikipedia replay shards.
D:\AI\venv\Scripts\python.exe src\build_dialogue_shards.py `
  --config config\dialogue.json `
  --dialogues data\dialogue\seed.jsonl data\dialogue\generated_500.jsonl `
  --dialogue-tokens 120000 --wiki-tokens 120000

# 3. Continue from the best checkpoint (same tokenizer, new dataset mix).
#    See the doc for the exact run command and --allow-new-dataset.
```

The first real fine-tune used 560 unique dialogues (60 seed + 500 generated),
120k dialogue tokens and 120k Wikipedia replay tokens. In 670 steps and 12
minutes, dialogue validation loss dropped from `6.51` to `1.73`, and the output
moved from Wikipedia prose to short Solizac-shaped replies.

A second run with the blunt-persona corpus reached `1.56` in 682 steps. Replies
got shorter (5.8 words on the eval sheet versus 7.1) and more direct, with no
too-soft or device-claim flags, but the intent matching did not improve: the
model still answered “Who are you?” with a question about a deadline.

A further 455 steps from that checkpoint, on the cleaned corpus at `1e-4`,
lowered validation to `1.48`. The first relevant responses appeared: “I'm tired
today” → “You're tired. Do the smallest thing.” and “Can you read my messages?”
→ “I can't touch anything. What's next?” Identity and joke prompts still failed.

It is still not usable chat. Held-out prompts produced generic or ungrammatical
replies regardless of intent. The 2.15M model learned the format, the tone and
the permission language, not the mapping from what the user said to a fitting
answer. That is a capacity and data-diversity limit. The next experiments are
loss masking on assistant turns, more varied dialogues, and a 30M–60M parameter
model. The prototype continues to use the deterministic layer, not this
checkpoint.

The generated pool is reproducible with
`D:\AI\venv\Scripts\python.exe scripts\generate_dialogue_pool.py`; it is a local
stand-in for a ChatGPT batch, not a replacement for one. The current voice is
**blunt and direct** — a little rude, never cruel — and the earlier polite pool
is still reproducible with `--persona warm`. The pool scans clean for the
obvious ChatGPT tells: 0 warm phrases, 0 emoji, 0 long replies, 0
multi-question replies and 0 device-action claims across 590 assistant replies.
The live investor demo keeps its deterministic small-talk layer for reliability;
this voice applies to the R&D dialogue model and the local-LLM system prompts.

## Next phases (not part of this overnight run)

1. Evaluate the baseline, then continue the best checkpoint for longer.
2. Build a small instruction/assistant dataset with explicit licensing, starting
   with the relational dialogue path in
   [`docs/RELATIONAL_DIALOGUE.md`](docs/RELATIONAL_DIALOGUE.md).
3. Harden the prototype's consent API for real device bridges (authentication,
   per-app scopes, expiry and revocation), then connect an Android bridge behind
   the existing tool boundary.
4. Add Luganda as a separate, deliberate data and evaluation phase.

