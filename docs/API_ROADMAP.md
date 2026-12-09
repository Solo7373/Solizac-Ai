# API Roadmap

The API is intentionally not exposed during the overnight training run. The
first overnight milestone is a validated model and dataset. The serving layer
comes next and should enforce permissions outside the model.

## Phase A - local inference (next)

- Load the promoted checkpoint and tokenizer on demand.
- `GET /v1/health` returns model id, checkpoint hash, context length and device.
- `GET /v1/models` lists the locally available checkpoint.
- `POST /v1/generate` accepts a prompt, max tokens, temperature and top-p.
- Bind to `127.0.0.1` by default; require a local API token.
- No telemetry, no automatic uploads, no external model calls.

## Phase B - assistant and consent

- `POST /v1/chat` produces either a normal answer or a structured permission
  request.
- Permission records live server-side and are checked by a deterministic tool
  router, never by model text alone.
- Every device capability is a narrow adapter (`battery_status`,
  `contacts_search`, `calendar_read`, etc.) with its own consent record.
- Attachments are analysis-only: `POST /v1/chat` accepts an optional
  `attachment_id` plus an explicit cloud-analysis consent before any extracted
  text reaches a hosted provider; the original bytes are never stored.
- Audit entries contain capability, scope, decision and timestamp; private
  payloads are not copied into logs.

## Phase C - packaging

- Package the model, tokenizer and server as a local desktop service.
- Keep the model and data directories outside OneDrive.
- Provide a stop/revoke control that immediately invalidates active grants.
- Add a model card with training data, limitations, evaluations and known
  failure modes.

## Serving constraints on this laptop

The 4 GB / CPU-only device can run a 2M-parameter model interactively, but it
will not produce assistant-quality reasoning. Treat this checkpoint as an
instrumented baseline. Larger models need either more RAM or a GPU machine; the
API contract can stay the same while the backend checkpoint changes. The
upcoming ~33M-parameter, context-512 dialogue model is the step that should make
the local-first assistant genuinely useful on the 4 GB laptop once served from
the January hosted API.
