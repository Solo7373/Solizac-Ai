# Privacy and Permission Model

The assistant is only useful if it can eventually help with real tasks. That
does **not** mean it gets blanket access to a phone, messages, contacts, files or
SACCO records. The long-term design is explicit, scoped, revocable consent, with
the smallest amount of data needed for the current request.

## What is true during the overnight phase

- Training uses the public WikiText-103 English corpus only.
- The pipeline never opens the SACCO database, `uploads/`, browser profiles,
  phone storage, contact lists, messages or user documents.
- The model has no network access while training and no tools.
- No personal data is embedded in checkpoints or logs.
- The overnight run is English-only. Luganda is a separate later phase.
- The code refuses to start if `privacy.personal_data_allowed` is true.

## What the Solizac prototype implements today

The runnable prototype in [`prototype/`](../prototype/README.md) applies the same
rules to a demo web workspace:

- Capability-scoped permissions (`messages.read`, `messages.send`,
  `calendar.write`, `notes.write`, `phone.call`, `apps.open`, and so on), never
  one broad device switch.
- Accounts are real server-side boundaries. The primary sign-in is a six-digit
  email code: the address must be verified before an account is created, and a
  new member chooses the display name used for the greeting. Google OAuth 2.0
  with PKCE is an optional linked method, not a requirement. The browser holds
  an opaque token in an `HttpOnly`, `SameSite=Lax`, `Secure` cookie, and only
  the token's SHA-256 hash is stored. Every chat, attachment, memory, contact,
  inbox, note, alarm, event, call, outbox and draft row is scoped to the
  signed-in account's session. A browser-supplied session id that belongs to
  another account is ignored, not trusted. The language model cannot create a
  user, session or grant.
- Verification codes are stored as HMAC hashes, are single-use and expire after
  ten minutes. The name step uses a separate hashed, single-use token. The
  address itself is sent to the configured email provider (Brevo's HTTPS
  transactional API or an SMTP provider) together with the code so it can be
  delivered; nothing else from the workspace is included in that message.
- Production defaults are fail-closed: `SOLIZAC_ENV=production` disables demo
  seeding, demo scenarios, dev login, debug codes, `/docs` and `/openapi.json`;
  cookies are `Secure`; email sign-in fails closed unless Brevo or SMTP is
  configured; cross-origin writes are rejected by an origin check.
- The free preview Blueprint may explicitly enable a no-signup guest demo with
  `SOLIZAC_DEMO_ACCESS=1` while `SOLIZAC_PROVIDER=demo`. Each guest gets a
  disposable, rate-limited workspace seeded with fictional sample data, has no
  real email address, and cannot be reopened from another browser. The flag is
  ignored for hosted providers, and verified accounts are never seeded with
  demo data. Guest data is temporary and resets with the ephemeral preview; the
  Privacy Policy and Terms explain this and ask visitors not to enter real or
  confidential information in the demo.
- Browser capabilities follow the browser's own permission model as well as
  Solizac's grants. The microphone only works on HTTPS (or localhost). A
  first-visit primer explains why voice needs the mic and lets the user trigger
  the browser prompt deliberately. The Trust Center → Access tab shows the
  live state (`Allowed`, `Blocked`, `Ask when used`, `Needs HTTPS`) and explains
  how to re-enable a blocked mic. The file picker is opened by an explicit
  paperclip click; no file is read in the background.
- A denied or unavailable browser permission produces a clear banner with a
  retry action instead of a silent failure or a technical stack trace. The
  server sends `Permissions-Policy: microphone=(self)` and a strict CSP so
  third-party frames cannot request the microphone.
- Simple public-facts lookups are automatic and safe by design: the assistant
  answers questions like “who is the president of Uganda?”, “how old is he?”,
  “why is the sky blue?” or “what is KFC in full?” from English Wikipedia
  without a permission card, keeps a citation, and fails closed when the source
  is unreachable. Only a short public question is sent; questions that sound
  personal or private are refused before any lookup. Follow-ups reuse the last
  public subject, and unknown questions are never guessed. Device actions still
  ask for a scoped grant and show a card.
- One permission card per task, with a plain-language reason and a preview for
  outgoing messages. Automatic public-facts lookups are logged in the audit
  trail as `tool.completed` / `tool.failed` rather than card-gated.
- `once` grants consumed after the task and explicit, revocable `session`
  grants. Denials are not remembered as consent.
- Server-side grant checks in the tool registry; the language model cannot grant
  itself permission or call a tool directly.
- A metadata-only audit trail and visible memory controls in the Trust Center.
- Simulated device data in local SQLite. No real phone, inbox, contact list or
  SACCO record is read.
- Attachments are analysis-only. User-selected documents are text-extracted in
  memory, the original bytes are discarded, and only the extracted text is kept
  for a short retention window with a delete path. With a hosted backend the
  chat flow requires an explicit `cloud_consent` before the extracted text is
  sent for analysis; the UI shows the consent checkbox only for cloud backends
  and the server enforces the same gate. The consent card names the service
  **Solizac Teacher**, not the upstream vendor.
- Images are analysed and lightly edited through a multimodal hosted teacher.
  They pass the same explicit cloud consent before any analysis or edit; the
  server upsamples to the 1080p floor before the teacher runs and re-checks the
  edited output. The edited image is returned inline and never stored beyond the
  attachment retention window.
- Audio clips are transcribed through a multimodal hosted teacher under the
  same explicit cloud consent; the transcribed answer is spoken back through the
  assistant's text-to-speech layer.
- The microphone button records a voice note locally, converts it to WAV in the
  browser, and sends it through the same consent-gated transcription path. The
  voice-call button opens a voice-to-voice Solizac session with its own consent
  checkbox; each spoken turn is transcribed, answered and spoken back, and the
  audio is deleted on the normal attachment retention window.
- Video analysis still requires a multimodal provider and its own consent path;
  it fails closed until that lands. Documents, images and audio are the working
  analysis surfaces.

Production hardening still needs a real device bridge (to replace the simulated
phone), a managed database for horizontal scale, verified credentials for the
transactional email provider (Brevo support is implemented) and an off-instance
backup copy. Google OAuth verification is only needed if Google sign-in is
enabled for a fully public launch.

## Subprocessors and disclosure

The hosted service has published bilingual `/privacy` and `/terms` pages. They
name the parties that process data on the operator's behalf:

| Party | Role | Data |
| --- | --- | --- |
| Render Services, Inc. | Hosting, HTTPS, persistent disk, backups | Account and workspace data stored by the app |
| Google LLC (Gemini API) | Hosted AI teacher | Chat text, recent context, saved memories in the prompt, and explicitly consented attachment text or media |
| Brevo (transactional email HTTPS API), or Gmail SMTP / the operator's SMTP provider | Sign-in codes | Email address and one-time code |
| Google Sign-In (optional) | Optional authentication | Google account identifier, email and name returned by Google |
| Wikipedia | Public-fact lookup only | The short public question, never account data |
| Payment processor (future) | Paid plans | Billing data, once paid plans exist |

The public interface uses the **Solizac Teacher** brand and hides model ids, key
pools and vendor errors. That is a product boundary, not a substitute for
disclosure: the Privacy Policy names Google as the upstream model provider because
transparency and data-protection law require it. Operator diagnostics are
available only at `/api/operator/teacher` with `X-Solizac-Operator` matching
`SOLIZAC_OPERATOR_TOKEN`; the route returns 404 otherwise.

Before paid business use, add a data-processing addendum that matches the payment
processor and any enterprise terms, and have the policy reviewed for the
jurisdictions being served. The launch gaps are tracked in
[`STATUS.md`](STATUS.md) and the commercial plan in
[`COMMERCIAL.md`](COMMERCIAL.md).

## Account export, deletion and retention

- **Export.** A signed-in person can download one JSON file containing their
  profile, linked sign-in methods, workspaces, messages, attachments, permission
  requests, grants, memories, device data and audit history. Session-token
  hashes, one-time codes and OAuth state are security material, so they are not
  exported.
- **Deletion.** The Account tab requires a typed `DELETE` or `SUPPRIMER`. The
  server then erases the account, its workspaces and every owned row in one
  transaction, removes pending codes for its email addresses and phone number,
  and clears the cookie. There is no soft-delete copy in the live database.
- **Backups.** Production keeps verified SQLite snapshots at startup and daily,
  with seven copies by default. A snapshot taken before a deletion can still
  contain that account until it ages out of the retention window. Backups are
  for disaster recovery only: do not restore one to recover a deleted account,
  and if a restore is unavoidable, delete the account again promptly.
- **Attachments.** Document extracts, images and audio are kept only for the
  analysis window (60 minutes by default) and can be deleted by the person
  sooner. The original uploaded file is not stored after text extraction.
- **Audit data.** Deleting the account deletes its audit trail as well; the
  audit is part of the person's data, not an operator-owned copy.

## Permission model (target design)

Every capability gets its own permission, not one broad "access my phone"
switch. Examples:

| Capability | Example scope | Default |
| --- | --- | --- |
| `device.status.read` | battery, charging state, network type | ask every time |
| `device.location.read` | coarse location for a weather request | ask every time |
| `contacts.search` | one name/number lookup | ask every time |
| `calendar.read` | date range, read-only | session approval |
| `notifications.send` | one notification, preview shown first | ask every time |
| `files.read` | one user-selected document | one-time grant |

Rules:

1. **Ask before access.** The API must return a pending-permission response, not
   silently read the device.
2. **Show the exact data.** The approval screen states which fields will be read,
   why, for how long and which model/provider will see them.
3. **Least privilege and expiry.** Grants are capability-scoped, time-bounded
   and one-time by default. Session grants are explicit.
4. **Revocation is immediate.** A revoked grant cannot be reused by a cached
   request. The assistant must ask again.
5. **Local first.** Inference should run locally where the hardware allows. If a
   remote provider is ever used, the user sees exactly what leaves the browser.
6. **Audit, not surveillance.** Log the permission id, capability, timestamp,
   decision and result status, not the private payload itself.
7. **No training by default.** Device data is never added to training data
   without a separate, explicit opt-in. There must be a way to export and delete
   any opt-in contribution.
8. **Fail closed.** Missing, expired or ambiguous consent means no access.

## API shape (planned)

```text
POST /v1/permissions/request   -> pending permission id + human-readable scope
POST /v1/permissions/{id}/approve
POST /v1/permissions/{id}/deny
POST /v1/permissions/{id}/revoke
GET  /v1/audit
POST /v1/chat                  -> answer, or a pending permission request
GET  /v1/health
GET  /v1/models
```

The API will be local/authenticated by default. A request that needs a device
capability must either have an unexpired matching grant or return a permission
request. The model's tool layer checks the grant server-side; the model's text
cannot grant itself permission.

## Data boundary for this repository

- `D:\AI\personal-ai-data\raw`: public corpus downloads only.
- `clean`, `tokenizer`, `tokenized`: derived from that public corpus.
- `runs`, `models`: experiments and weights; no personal records.
- `reports`: metrics, samples and paths; review before sharing.

If a future phase adds user documents, they get a separate data root, separate
retention policy and a separate explicit opt-in. Do not mix them into the
public-corpus training directory.
