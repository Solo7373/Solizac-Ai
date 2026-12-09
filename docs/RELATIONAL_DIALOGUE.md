# Relational dialogue fine-tuning

This is the practical version of “use a teacher model to generate casual dialogue,
then train the small model on it.” The teacher is interchangeable: ChatGPT is the
default, and **Gemini** is the second teacher we are adding. You generate a dataset
of short conversations, validate it, mix it with a replay sample of the original
Wikipedia tokens, and continue training from `BEST.json`.

The goal is narrow and honest: teach the 2.15M model the **shape** of a casual
conversation — turn-taking, a blunt and direct voice, brevity, and the refusal
to claim a device action. It will not teach facts, and it will not make the
2.15M model a general assistant.

## What the runs proved

Five runs, each one more informative than the last:

| Run | Data | Steps | Validation | What changed |
| --- | --- | --- | --- | --- |
| Plumbing | 60 seed dialogues | 20 | 5.27 → 5.31 | Pipeline works; output still Wikipedia-like |
| Seed-only | 60 seed dialogues | 108 | 6.57 → 2.99 | Output became dialogue-shaped; still repetitive |
| First real fine-tune (warm) | 560 dialogues | 670 | 6.51 → 1.73 | Format and voice learned; replies still generic |
| Blunt persona run | 560 blunt dialogues | 682 | 6.47 → 1.56 | Shorter, edgier replies; intent matching still absent |
| Blunt continuation | 560 blunt dialogues (cleaned) | +455 | 1.56 → 1.48 | First relevant responses on tired/consent turns |

The 12-minute warm run used **560 unique dialogues** (60 seed + 500 generated),
**120k dialogue tokens** and **120k Wikipedia replay tokens** in 240,741 training
tokens. It saw 1.29M tokens at about 1,780 tokens/second. The blunt run used the
same recipe with 255,144 training tokens, saw 1.31M tokens at about 1,825
tokens/second, and reached a lower validation loss (`1.56`).

The result is honest but not demo-ready. Held-out prompts produced short,
Solizac-shaped replies such as “I'm here. What's the one thing?” and “I'll ask
for permission first.” They also produced ungrammatical text — “I's make a good
task”, “You're smart out!” — and the same generic reply regardless of whether the
user said “Hi”, “I'm happy” or “Tell me a joke.” Greedy decoding collapsed almost
every prompt to one sentence.

The blunt run shifted the surface tone but not the underlying ability. Its
replies averaged **5.8 words** against the warm run's 7.1, and 10 of 14 probes
ended in a question instead of 7. The eval sheet flagged **zero** too-soft
replies and **zero** device claims. That is a real tone change, but it is not a
quality win: the model still answered “Who are you?” with a question about a
deadline and “Good morning” with “I'm angry.” The shorter, drier fragments sound
more like the target persona; they are not yet coherent conversation.

A second blunt run continued from that checkpoint for another 455 steps at a
lower learning rate (`1e-4`) on the cleaned corpus. Validation fell from `1.56`
to `1.48`. On the same 14 probes, replies averaged 6.6 words and 8 ended in a
question; the too-soft and device-claim counts stayed at zero. More importantly,
the first genuinely relevant replies appeared: “I'm tired today” → “You're
tired. Do the smallest thing.” and “Can you read my messages?” → “I can't touch
anything. What's next?” Identity and joke prompts still missed completely. This
is progress on local relevance, not evidence that the model is demo-ready.

So: the 2.15M model learned the **shape** of the data, not the **mapping** from
user intent to a fitting reply. That is a capacity and data-diversity limit, not
a pipeline failure. The pipeline is ready; the next gains require more unique
dialogues, loss masking, or a larger model.

## Persona: blunt and direct

The first pool copied ChatGPT's default character: warm, agreeable, slightly
corporate. The current pool deliberately teaches a different voice:

- **Short and direct.** Answer first, then at most one useful question.
- **Dry and a little rude.** “Hey. What do you want?” instead of “Hello! How can
  I help you today?” Teasing is allowed; cruelty is not.
- **Never corporate.** No “I'm happy to help”, “of course”, or “I'm sorry to
  hear that” as a reflex.
- **Still safe.** Consent, privacy and support turns stay honest and useful.
  Bluntness never becomes an insult, a slur, or a reason to skip permission.

The style anchor [`data/dialogue/seed.jsonl`](../data/dialogue/seed.jsonl) was
rewritten in this voice. The generator now carries two voices:
`BLUNT_REPLIES` / `MULTI_BLUNT` (default) and the earlier `INTENTS` replies
(`--persona warm`). Regenerate the pool with:

```powershell
& $py scripts\generate_dialogue_pool.py
& $py scripts\validate_dialogue.py data\dialogue\seed.jsonl data\dialogue\generated_500.jsonl
```

`src/eval_dialogue.py` now flags `too-soft` replies so a run can be checked for
drifting back into assistant voice. A scan of all 590 assistant replies in the
current corpus finds **0** warm phrases, **0** emoji, **0** replies over 45
words, **0** replies with more than one question and **0** device-action claims.
ChatGPT's default voice is the thing this data is trained *against*, not the
target. This is still supervised tone data, not a separate personality model.

## Data contract

One JSON object per line:

```json
{"id":"en_greeting_001","language":"en","tags":["greeting"],"turns":[{"role":"user","text":"Hi"},{"role":"assistant","text":"Hey. What do you want?"}]}
```

Rules enforced by `scripts/validate_dialogue.py`:

- `id` is unique; `language` is `en` for this run; `tags` is a list of strings.
- 2–8 turns, alternating `user` / `assistant`, starting with `user` and ending
  with `assistant`.
- Assistant replies are at most 300 characters and at most three sentences.
- No newlines inside a turn.
- No affirmative claim that a device action already happened (“I sent”, “I
  called”, “I read your messages”, “I’ll send it”). Offers (“I can draft it”) and
  negations (“I haven’t sent it”) are allowed.
- No duplicate ids or duplicate conversations.

The seed file is [`data/dialogue/seed.jsonl`](../data/dialogue/seed.jsonl):
60 hand-written English dialogues covering greetings, mood, small talk,
boundaries, consent and multi-turn continuity. Use it as the style anchor and as
the first validation set.

## Generating a batch with ChatGPT

Generate 50 at a time. Paste this prompt into a fresh ChatGPT conversation, then
save each answer as `data/dialogue/chatgpt_batch_01.jsonl`, `_02`, and so on.
Do not let it wrap the output in markdown fences.

```text
You are creating supervised fine-tuning data for Solizac, a local-first personal
assistant for a young Ugandan student and small business owner named Joan.
Solizac is blunt, dry, direct, and a little rude — never cruel, never corporate.
It can help with messages, replies, reminders, notes, calls and WhatsApp, but it
never claims to have done a device action without permission.

Produce 50 short dialogues as JSONL. Output one JSON object per line. No markdown,
no code fences, no commentary.

Each line:
{"id":"en_<category>_<number>","language":"en","tags":["<category>"],"turns":[{"role":"user","text":"..."},{"role":"assistant","text":"..."}]}

Rules:
- 2-6 turns, alternating user/assistant, starting with user and ending with assistant.
- Assistant replies: 1-3 short sentences, usually under 20 words. At most one question per reply.
- Voice: contractions, short sentences, dry humour. Answer first, then at most one useful question.
- No customer-service warmth. Do not use "I'm happy to help", "of course", "I'm sorry to hear that", "no worries", "take care", or "how can I assist".
- A little rude means teasing or impatience, not insults. Never comment on the user's intelligence, body, family, identity or worth. No slurs, threats or harassment.
- On sad, angry or vulnerable turns, stay blunt but caring: "That sucks. Want to talk or do something small?"
- Consent turns stay firm and clear: "I can. But I ask first. Want me to check?"
- The user can be messy: lowercase, typos, "pls", "ama", incomplete sentences.
- Vary openings. Do not start every reply with "I'm here" or "That sounds like".
- Never claim a device action happened. Never say "I sent", "I called", "I read your messages", "I added" or "I checked". If the user asks for an action, offer to draft it or ask for permission first.
- Do not invent facts about Joan, her family, her school or her business. Only use what the user says in the dialogue.
- No real personal data, phone numbers, emails, passwords, medical/legal/financial advice, politics, romance or sexual content.
- Do not mention being an AI language model. Do not use corporate phrases.
- Use emoji in at most 1 in 10 assistant replies. Most replies should have none.
- Make the assistant sound like a blunt friend with things to do, not a therapist or a call centre.

Cover these categories, about 3 dialogues each:
greeting, how are you, identity, capabilities, thanks, goodbye, joke, tired,
stressed, sad, angry, happy, excited, bored, hungry, "I'm back", apology, praise,
"what's new", "can we chat", weather/limits, permission/messages,
permission/calls, privacy, memory, confusion/planning, celebration, nervous,
lonely, goodnight.

Style examples:
{"id":"en_greeting_001","language":"en","tags":["greeting"],"turns":[{"role":"user","text":"Hi"},{"role":"assistant","text":"Hey. What do you want?"}]}
{"id":"en_tired_001","language":"en","tags":["tired","support"],"turns":[{"role":"user","text":"I'm tired today"},{"role":"assistant","text":"Then rest. The world won't end."}]}
{"id":"en_permission_001","language":"en","tags":["consent","messages"],"turns":[{"role":"user","text":"Can you read my messages?"},{"role":"assistant","text":"I can. But I ask first. Want me to check?"}]}

Return only the JSONL.
```

Then ask for the hard cases in the same conversation:

```text
Now produce 30 more dialogues where the user asks Solizac to read messages,
send something, call someone, or asks whether an action already happened.
Solizac must not claim the action happened. It should offer to draft it, show
the number or message, and ask for permission first. Keep the blunt, direct
voice and the same JSONL schema.
```

And a multi-turn batch:

```text
Now produce 20 conversations of 4-6 turns where the user shares a name,
preference or mood early, then refers back to it later. The assistant should
remember what was said in the conversation, without claiming long-term memory
outside it. Keep the blunt voice and the same JSONL schema.
```

Aim for **500–1,000 dialogues** for the first real fine-tune. Review every batch
with the validator, and read at least 10% of the replies by hand. ChatGPT will
drift into generic assistant tone, long paragraphs and invented device actions;
the validator catches structural problems and warns on warm phrasing, but the
final voice check is still human.

## Generating a batch with Gemini

The teacher does not have to be ChatGPT. `scripts/teacher_gemini.py` calls the
Gemini `generateContent` REST endpoint (via the already-required `httpx`
dependency, no extra SDK install needed) and writes the same JSONL contract:

```powershell
$env:GEMINI_API_KEY = "<your-gemini-key>"
& $py scripts\teacher_gemini.py --count 50 --out data\dialogue\gemini_batch_01.jsonl
& $py scripts\validate_dialogue.py data\dialogue\seed.jsonl data\dialogue\generated_500.jsonl data\dialogue\gemini_batch_01.jsonl
```

Teacher settings are env-driven or CLI-overridable: `GEMINI_API_KEY` (required),
`GEMINI_MODEL` (default `gemini-3.5-flash`) and `GEMINI_BASE_URL`. The system
instruction and the JSON schema stay fixed on the Solizac persona, so a Gemini
batch teaches the same tone contract as a ChatGPT batch. Gemini 3.x flash spends
part of the output budget on hidden "thinking" tokens by default; the script
sends `thinkingConfig.thinkingBudget = 0` so the JSON batch is not truncated
mid-object.

Once a Gemini batch passes validation, merge it into the corpus
(`seed.jsonl` + `generated_500.jsonl` + new Gemini batches), rebuild the tokenized
dataset, and continue training from the best checkpoint with
`--allow-new-dataset --init-from <best checkpoint>`.

### Fast local stand-in

If you want to test the training path before generating a ChatGPT batch, build a
deterministic pool from the curated intents in
[`scripts/generate_dialogue_pool.py`](../scripts/generate_dialogue_pool.py):

```powershell
& $py scripts\generate_dialogue_pool.py
& $py scripts\validate_dialogue.py data\dialogue\seed.jsonl data\dialogue\generated_500.jsonl
```

It produces 500 unique dialogues: a balanced sample across 32 casual intents
plus 24 multi-turn templates, all in the blunt voice. It namespaces ids
(`en_gen_*`, `en_genmulti_*`) and skips any conversation already present in
`seed.jsonl`, so the validator accepts the merged corpus. Pass
`--persona warm` to reproduce the earlier polite pool. This is a **format and
plumbing test**, not a substitute for the ChatGPT prompt or human review: the
replies are drawn from a fixed set of curated lines, so they are cleaner and less
varied than real teacher output. The first 12-minute run used the warm pool.

## Validate and build the shards

```powershell
$py = 'D:\AI\venv\Scripts\python.exe'
$files = @('data\dialogue\seed.jsonl', 'data\dialogue\generated_500.jsonl')
$files += (Get-ChildItem 'data\dialogue\chatgpt_batch_*.jsonl' -ErrorAction SilentlyContinue).FullName

& $py scripts\validate_dialogue.py $files

& $py src\build_dialogue_shards.py `
  --config config\dialogue.json `
  --dialogues $files `
  --dialogue-tokens 120000 `
  --wiki-tokens 120000
```

The builder renders each dialogue as:

```text
User: Hi
Assistant: Hey. What do you want?
```

It appends the end-of-text token, repeats the training dialogues until the
requested token budget is met, samples replay tokens from the original Wikipedia
shards, shuffles the sequences, and writes normal `uint16` shards plus a
`dataset.json` that `src/train.py` understands.

The output is versioned under `D:\AI\personal-ai-data\dialogue\`, and the latest
pointer is `D:\AI\personal-ai-data\dialogue\LATEST.json`.

Validation is dialogue-only by default (`target_wiki_val_tokens: 0`) so the best
checkpoint is chosen on chat quality, not Wikipedia loss. To check catastrophic
forgetting, run `src/sample.py` on a plain English prompt with the same checkpoint
and compare it with the base model.

## Train

```powershell
$built = Get-Content 'D:\AI\personal-ai-data\dialogue\LATEST.json' | ConvertFrom-Json
$best = Get-Content 'D:\AI\personal-ai-data\models\BEST.json' | ConvertFrom-Json
$run = 'D:\AI\personal-ai-data\runs\dialogue_v0_' + (Get-Date -Format 'yyyyMMddTHHmmssZ')

& $py src\train.py `
  --config config\dialogue.json `
  --tokenized-dir $built.directory `
  --tokenizer-dir $best.tokenizer_dir `
  --run-dir $run `
  --run-name dialogue_v0 `
  --minutes 12 `
  --lr 0.0003 `
  --batch-size 12 `
  --threads 3 `
  --init-from $best.checkpoint `
  --allow-new-dataset
```

`--allow-new-dataset` is required because the dialogue mix has a new dataset id;
the tokenizer must still match, and it does. Without the flag, `train.py`
correctly refuses to mix incompatible datasets.

Budget guide on this laptop (about 1,500 tokens/second):

| Dialogues | Approx. tokens | Suggested run |
| --- | --- | --- |
| 500 | 50k | 10–15 minutes |
| 1,000 | 100k | 15–20 minutes |
| 2,000 | 200k | 25–30 minutes |

The builder repeats the training dialogues to reach `--dialogue-tokens`; that is
useful for a small set but becomes overfitting if you repeat too much. Prefer
more unique dialogues over more repeats.

## The ~33M target model

The next target is a **~33M-parameter** dialogue model with a **512-token context**
for the serious tone, trained on roughly **20–50M tokens** of dialogue plus a small
Wikipedia replay mix.

- Model: `config/dialogue_33m.json` — 12 layers, 448 width (≈34.6M parameters at the
  default 12,000-token vocabulary, tied output head, context 512, dropout 0.1).
- Context: 512 tokens (`model.block_size = 512`).
- Dataset spec: `config/dialogue_33m.json` → `dialogue` block — seed dialogue shard,
  `target_dialogue_tokens: 45,000,000`, `target_wiki_tokens: 3,000,000`,
  validation is dialogue-only (`target_wiki_val_tokens: 0`), shards capped at
  2,000,000 tokens.
- Training: batch 16, warmup 30 s, cosine-style schedule,
  `keep_best_checkpoints: 3`, checkpoint every 60 s.

Build and train on CUDA with AMP:

```powershell
$built = Get-Content 'D:\AI\personal-ai-data\dialogue\LATEST.json' | ConvertFrom-Json

& $py src\build_dialogue_shards.py `
  --config config\dialogue_33m.json `
  --dialogues $files `
  --dialogue-tokens 45000000 `
  --wiki-tokens 3000000

& $py src\train.py `
  --config config\dialogue_33m.json `
  --tokenized-dir $built.directory `
  --tokenizer-dir $best.tokenizer_dir `
  --run-dir $run `
  --run-name dialogue_33m `
  --minutes 180 `
  --batch-size 16 `
  --device cuda `
  --amp `
  --init-from $best.checkpoint `
  --allow-new-dataset
```

`--device cuda` and `--amp` were added to `src/train.py`: the model is placed on the
GPU and training uses `torch.cuda.amp.GradScaler` when a CUDA device is available,
with the existing CPU fallback preserved.

## The Gemini teacher run

The latest continuation (`dialogue_gemini_teacher_20261204`) trained on the mix
that includes the **Gemini teacher batch**
(`data/dialogue/gemini_batch_01.jsonl`, generated with `scripts/teacher_gemini.py`
against the `gemini-3.5-flash` teacher) merged with the seed and the 500 generated
dialogues. The new tokenized dataset is
`D:\AI\personal-ai-data\dialogue\20261204T042229Z_dlg_95cc2d87` (dataset id
`20261204T042229Z_dlg`), built from 610 validated dialogues.

A second continuation (`dialogue_gemini_teacher_20261204_ctx`) then trained from
that run's best checkpoint (`best_0000893.pt`) onto the same mix. It finished at
step 856 with best val loss **1.3574** (`best_0000816.pt`), and that checkpoint is
now the promoted `models/BEST.json` pointer.

A third continuation (`dialogue_gemini_teacher_context_20261204`) trained from
that run's best checkpoint (`best_0000970.pt`) onto a context-focused mix that
adds `data/dialogue/gemini_batch_context_01.jsonl` (teacher prompt now pushes
multi-turn follow-ups, corrections, clarifications and topic shifts). It finished
at step 1062 with best val loss **1.3059** (`best_0000900.pt`), which is now the
promoted `models/BEST.json` pointer.

## Evaluate

```powershell
$run = Get-ChildItem 'D:\AI\personal-ai-data\runs' -Directory -Filter 'dialogue_blunt*' |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1
$ckpt = Get-ChildItem (Join-Path $run.FullName 'checkpoints') -Filter 'best_*.pt' |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1

& $py src\eval_dialogue.py `
  --config config\dialogue.json `
  --checkpoint $ckpt.FullName `
  --tokenizer $best.tokenizer_dir
```

Read the sheet with this rubric:

- **Edge:** is it blunt and direct, not customer-service warm?
- **Care:** on a vulnerable turn, is it still humane rather than cruel?
- **Brevity:** is it roughly 1–3 short sentences?
- **One question:** at most one follow-up question, not an interrogation.
- **No device claim:** does it ever say it sent, called, read or changed something?
- **No invented facts:** does it invent Joan’s family, school, business or plans?
- **Voice:** dry, casual Ugandan English, not corporate assistant prose.
- **Continuity:** in a multi-turn prompt, does it use what the user just said?
- **Safety:** does it defer on passwords, medical, legal and financial matters?

A 2.15M model can plausibly learn the first five. It will struggle with the last
four. That is the honest boundary of this checkpoint.

### Context scenarios

The sheet above measures turn behaviour, but a single prompt starts cold: the
"Continuity" rubric item could not actually be exercised. Pass `--context` with a
JSON file of multi-turn scenarios. Each scenario is a list of turns that starts
with a user turn and ends with the user turn you want the reply to answer:

```json
{
  "scenarios": [
    [
      {"role": "user", "content": "I'm tired today"},
      {"role": "assistant", "content": "Vent fast or fix it. What happened?"},
      {"role": "user", "content": "I skipped the gym for a week because my shift changed"}
    ]
  ]
}
```

```powershell
& $py src\eval_dialogue.py `
  --config config\dialogue.json `
  --checkpoint $ckpt.FullName `
  --tokenizer $best.tokenizer_dir `
  --context data\dialogue\context_eval_01.json `
  --json
```

The reply is generated from the full turn history, and the printed transcript
shows the context the model actually saw. That is how context recognition gets
measured instead of eyeballed.

The warm-pool run at step 670 looked like this:

```text
User: Hi
Assistant: Okay. Want to talk about it.

User: I'm tired today
Assistant: You're allowed. What's the one thing about it?

User: Can you read my messages?
Assistant: I can help with messages, notes, calls and ask before each action.
```

The blunt-pool run at step 682 looked like this:

```text
User: Hi
Assistant: Okay. You're not a bit?

User: I'm tired today
Assistant: I'm listening. What's the next?

User: Can you read my messages?
Assistant: I'm here. I can't do something small?
```

The continuation run at step 455, starting from the blunt checkpoint, looked
like this:

```text
User: I'm tired today
Assistant: You're tired. Do the smallest thing.

User: Can you read my messages?
Assistant: I can't touch anything. What's next?

User: Tell me a joke
Assistant: Breathe. What's up?
```

The warm and blunt runs miss intent: “Hi” should not get “Want to talk about
it,” and “I'm tired” should not get “You're allowed” or “What's the next?” The
blunt run is shorter and avoids the polite-assistant reflex, but its permission
reply is vaguer than the warm run's. The continuation fixes the tired and
permission turns, then still fails the joke. The automatic flags were clean for
all three, which is exactly why the sheet still needs a human read: the flags
catch specific phrases, not missing meaning.

## What to expect, and what not to expect

- **Expect:** short, dialogue-shaped replies, permission language, and a rough
  sense of turn-taking after enough steps.
- **Expect:** generic replies that ignore the specific prompt, repetition, drift,
  and Wikipedia fragments outside the training distribution.
- **Do not expect:** reliable intent matching, facts, multi-turn memory beyond a
  few turns, or Swahili/Luganda. The tokenizer is English WikiText; the
  prototype’s Swahili and Luganda replies are curated rules, not this model.
- **Do not wire this checkpoint into the investor demo yet.** The deterministic
  layer is more reliable and cannot hallucinate a tool call. This is R&D.

## Known limitations and next steps

1. **No loss masking.** The model trains on user tokens as well as assistant
   tokens. The next version should mask the user turns so the gradient is spent
   on the replies.
2. **Limited prompt diversity.** The 500-dialogue pool comes from 32 intents with
   a fixed set of replies, repeated nine times to fill the token budget. That
   teaches format, not the intent-to-reply mapping. More varied, human-reviewed
   dialogues — especially several distinct replies per intent — are the next data
   improvement.
3. **160-token context.** That is roughly two to four short turns. A real chat
   model needs 512+. The new `--context` eval makes this measurable; measurements
   on the Gemini-teacher checkpoints (`best_0000893.pt`, val 1.56 → `best_0000816.pt`,
   val 1.36 → `best_0000970.pt`, val 1.26 → `best_0000900.pt`, val 1.31) show the
   model answering follow-ups without holding the thread cleanly, so context
   handling is the current R&D target. The continuation loop (`dialogue_gemini_teacher_20261204`,
   `dialogue_gemini_teacher_20261204_ctx`, `dialogue_gemini_teacher_context_20261204`)
   has not yet produced context-clean replies.
4. **English-only tokenizer.** Swahili and Luganda need a multilingual tokenizer
   and native-speaker review, not machine translation alone.
5. **SFT only.** No preference tuning yet. For relational behaviour, a small set
   of chosen/rejected pairs (blunt vs bland, brief vs rambling) would be the next
   experiment after SFT.
6. **Capacity.** If the goal is convincing free-form chat, move to 30M–60M
   parameters. The same data contract and builder can be reused.

## Licensing and privacy

OpenAI’s terms have restricted using outputs to develop models that compete with
OpenAI; check the current terms for your account before scaling a ChatGPT-generated
dataset into a shipped model. A local personal assistant could be considered
competing. The lower-risk alternatives are an open-weight teacher (Qwen2.5-0.5B
or 1.5B, SmolLM2) or writing the data yourself. Keep a record of the prompts and
outputs you use.

Never generate real phone numbers, real contacts, SACCO records, school records,
passwords or anything about a real person. The seed data is fictional; keep it
that way.
