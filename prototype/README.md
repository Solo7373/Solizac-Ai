# Solizac AI prototype

A local-first personal assistant website for Joan Namusoke, a fictional
final-year student and thrift seller in Kampala. Solizac chats, remembers,
learns rules you teach it, and performs device actions only after an explicit,
scoped permission grant.

It is a real responsive web app: open the same URL in a **phone browser or a
computer browser**. On desktop it shows a two-column layout with a trust
sidebar; on a phone it becomes a full-screen chat. There is no phone-shaped
mockup or bezel — the simulated phone is still available as a dialog.

The hosted app uses **Sign in with Google**. The first verified sign-in creates
the account, sets an HTTP-only session cookie, and starts a clean workspace: no
Joan demo data, no demo scenarios, no dev login. The local prototype can still
run the seeded walkthrough with `SOLIZAC_DEV_LOGIN=1`.

Simple greetings and small talk work out of the box in English, Swahili and
Luganda — “hi”, “how are you?”, “thanks”, “tell me a joke”, “who are you?” and
“goodbye” all get a natural reply without touching the device.

By default everything runs on this laptop: the phone, inbox, contacts, notes,
alarms and calendar live in a local SQLite file, and the demo engine needs no
model download. **No real phone, browser, SACCO or personal data is read.**
Taught rules and memories stay in the local database. The optional
`SOLIZAC_BACKEND=gemini` path sends the chat message, recent turns and stored
memories to Google's API for free-form conversation; the planner, consent layer
and tool sandbox still run locally, and leaving the backend on `demo` keeps the
whole demo offline.

The one deliberate exception is public-facts lookup: for simple public questions
like “Who is the president of Uganda?”, “How old is he?”, “Why is the sky blue?”
or “What is KFC in full?”, Solizac looks the answer up on English Wikipedia and
answers from that source, then shows a source card with the answer. Follow-ups
(“How old is he?”, “When did he get into power?”, “Who is he?”) reuse the last
public subject instead of asking you to repeat it. Simple public facts run
automatically — no permission card is needed — because they are public and
harmless. Personal questions are refused before any lookup happens. Only the
short public question is ever sent, and unknown questions fail honestly instead
of being guessed.

## Quick start

From the repository root:

```text
run_solizac.cmd
```

Or manually:

```powershell
$env:SOLIZAC_BACKEND = "demo"
D:\AI\venv\Scripts\python.exe -m prototype
```

First-time setup only needs the web packages (the training stack is not
required for the demo):

```powershell
D:\AI\venv\Scripts\python.exe -m pip install fastapi==0.165.0 uvicorn==0.55.0 httpx==0.29.0 pydantic==2.14.4
```

Open <http://127.0.0.1:8765> on a computer or phone browser. The launcher uses
the local demo engine by default, which needs no model download and fits
comfortably on a 4 GB laptop. To open it from a phone on the same Wi-Fi, use the
computer's local network address instead of `127.0.0.1` (or set
`SOLIZAC_HOST=0.0.0.0` before launching).

For local sign-in without a Google client, start with:

```powershell
$env:SOLIZAC_DEV_LOGIN = "1"
D:\AI\venv\Scripts\python.exe -m prototype
```

The sign-in card then shows **Continue locally (dev)**. Dev login is ignored
when `SOLIZAC_ENV=production`.

## Accounts and sign-in

- **Google OAuth 2.0 Authorization Code + PKCE**, scopes `openid email profile`.
  Solizac only accepts the verified email Google returns; no password is ever
  handled by the app.
- The account is created on the first successful sign-in. A returning user is
  matched by Google's stable subject id, not by email alone.
- The browser receives an opaque session token in an `HttpOnly`, `SameSite=Lax`
  cookie. Only its SHA-256 hash is stored in SQLite. Production cookies are
  `Secure` because the public URL is HTTPS.
- Every personal API route checks the cookie and the route's session ownership.
  A browser-supplied `session_id` is accepted only when it belongs to the
  signed-in account. The model cannot create users, sessions or grants.
- `POST /auth/logout` revokes the stored session and clears the cookie.
- OAuth `state` values are single-use, expire quickly and are rate-limited.
- Production starts clean: `SOLIZAC_ENV=production` disables the demo seed, the
  demo scenarios, dev login and the API docs. Existing demo data is local only.

## Browser permissions

Voice and files use the browser's own permission model on top of Solizac's
scoped grants:

- **Microphone** requires HTTPS (or `localhost`). The first visit shows a short
  permission primer with an **Allow microphone** button; the Trust Center →
  Access tab shows the current browser state (`Allowed`, `Blocked`,
  `Ask when used`, `Needs HTTPS`). If the browser blocks the mic, Solizac shows
  a banner explaining how to re-enable it in site settings, with a **Try again**
  action.
- **Files and photos** use the device's native file picker. Nothing is uploaded
  until send, and cloud analysis needs a separate consent tick each time.
- The server sends `Permissions-Policy: microphone=(self)` and a strict CSP, so
  embedded third-party frames cannot silently request the microphone.
- Insecure HTTP origins cannot use `getUserMedia`. Deploy on the Render HTTPS
  URL; do not test voice over a plain-HTTP LAN address.

## Deploy to Render

Requirements: a Render account, a Google Cloud project, and a paid Render web
service with a persistent disk. The free tier cannot attach a disk, so SQLite
would be wiped on every deploy or restart.

A copy-paste checklist with troubleshooting lives in
[`docs/DEPLOY_RENDER.md`](../docs/DEPLOY_RENDER.md).

1. Push this repository to GitHub.
2. Create the Render **Blueprint** from `render.yaml`:
   - Build: `pip install -r requirements-web.txt`
   - Start: `uvicorn prototype.app:app --host 0.0.0.0 --port $PORT`
   - Health check: `/api/health`
   - Disk: 1 GB mounted at `/var/data`

   The first deploy can run before Google is configured. Note the final
   `https://<service>.onrender.com` URL. If `solizac.onrender.com` is already
   taken, Render assigns a suffix.
3. Create the Google OAuth client with that exact URL (see below), then add the
   client ID and secret in Render and redeploy.
4. Set these environment variables in the Render dashboard:

   | Variable | Value |
   | --- | --- |
   | `SOLIZAC_ENV` | `production` |
   | `SOLIZAC_DB` | `/var/data/solizac.db` |
   | `SOLIZAC_SEED_DEMO` | `0` |
   | `SOLIZAC_DEMO_MODE` | `0` |
   | `SOLIZAC_DEV_LOGIN` | `0` |
   | `GOOGLE_CLIENT_ID` | from Google Cloud |
   | `GOOGLE_CLIENT_SECRET` | from Google Cloud |
   | `SOLIZAC_GEMINI_API_KEY` | optional; enables free-form chat |
   | `SOLIZAC_PROVIDER` | `gemini` (or `demo`) |

   Do not set `SOLIZAC_PUBLIC_URL` on the `onrender.com` URL. Render supplies
   `RENDER_EXTERNAL_URL` and the app uses it for OAuth redirects. Set it to
   `https://your-domain.com` only after the custom domain is attached.

5. Deploy, open the Render URL, and sign in with Google. The first screen should
   be the Solizac sign-in card, followed by a clean workspace.

### Google Cloud Console

1. Create or select a project at <https://console.cloud.google.com/>.
2. **APIs & Services → OAuth consent screen**: choose *External*, fill the app
   name (`Solizac AI`), support email and developer contact. Add the
   `openid`, `email` and `profile` scopes. While the app is in *Testing*, add
   your own Google account under **Test users**.
3. **APIs & Services → Credentials → Create credentials → OAuth client ID**:
   choose **Web application**.
4. Authorized JavaScript origins:
   `https://<service>.onrender.com` (add the custom domain later).
5. Authorized redirect URIs:
   `https://<service>.onrender.com/auth/google/callback`
   (add `https://your-domain.com/auth/google/callback` after DNS is live).
6. Copy the client ID and secret into Render's environment variables. Never
   commit them. The secret stays server-side only.

If Google shows `redirect_uri_mismatch`, the URI in Google Cloud and the URL
the app derived from `SOLIZAC_PUBLIC_URL` / `RENDER_EXTERNAL_URL` do not match
exactly — including scheme, host and `/auth/google/callback`.

## What to show

The full investor walkthrough is in
[`docs/SOLIZAC_DEMO.md`](../docs/SOLIZAC_DEMO.md). The short version:

1. **Check messages** opens a permission card for `messages.read`.
   Approve *Just this once*; the grant is consumed by that one task.
2. **Reply to Amina** reads one message and offers three drafts. Choosing one
   asks for a second, separate `messages.send` grant. The sent message appears
   in the simulated phone's **Sent** tab.
3. **Plan my evening** combines a calendar reminder and a note under one
   scoped approval.
4. **Trust Center** shows the audit trail, active grants and stored memories.
   Revoke a grant, or reset the demo to its seeded state.
5. **Ask a fact** — “Who is the president of Uganda?”, “How old is he?”,
   “Why is the sky blue?” or “What is KFC in full?”. Solizac answers from
   Wikipedia automatically and shows a source card. No device access is
   involved, no permission card is needed. Follow-ups stay on the same public
   subject: age (“How old is he?”), tenure (“When did he get into power?”) and
   identity (“Who is he?”) all work. Try “What is 15% of 200?” for the automatic
   calculation.
6. **Teach a rule** — “Teach me: when a customer asks for a discount, say no
   discounts, but delivery is free.” Then ask for a reply to a discount
   question: the three drafts follow the rule. Ask “What have you learned?” to
   list the rules. They are stored in Trust Center → Memory with a *rule* badge
   and can be deleted. This is the demo's visible learning loop: no model
   download, no training run, and it works with either backend.

The scenario chips use English prompts but replies follow the selected language
(English, Swahili or Luganda). Common Swahili and Luganda commands are also
recognized directly; see the demo script for examples.

## Consent model

- The deterministic planner decides which tools a request needs. The language
  model can compose wording, but it cannot invent a tool call or grant itself
  permission.
- A request becomes one scoped permission card covering the whole task. The
  full plan is re-checked immediately before the first action, so a partial
  multi-action run cannot start without consent.
- Grants are `once` (consumed after the task), `session` (15-minute default,
  revocable) or denied. Denials are not remembered as consent.
- The tool registry enforces grants server-side for every call, including calls
  made outside the chat planner.
- Simple public-facts lookups are automatic (safe public questions, personal
  questions refused before lookup, cache + fail-closed fallback). This covers
  presidents, capitals, acronyms, ages, and general “why/what/how” questions
  with a matching Wikipedia article. Device actions still ask for a scoped
  grant.
- Audit entries record event type, scope, status and timestamps — **not**
  message bodies, phone numbers or payloads. Automatic lookups are audited too
  (`tool.completed` / `tool.failed`).

## Layout

| Path | Purpose |
| --- | --- |
| `prototype/app.py` | FastAPI routes, static assets, app factory |
| `prototype/auth.py` | Google OAuth, PKCE/state, accounts, hashed cookie sessions, rate limits |
| `prototype/db.py` | SQLite schema and migrations, including per-account scoping |
| `prototype/config.py` | Environment-driven runtime configuration |
| `prototype/orchestrator.py` | Plan → consent → execute → compose flow |
| `prototype/planner.py` | Deterministic intent/action planner (EN/SW/LG) |
| `prototype/consent.py` | Requests, grants, revocation, audit ledger |
| `prototype/tools/` | Tool registry, scopes, simulated device handlers, public-facts lookup |
| `prototype/tools/web.py` | Wikipedia public-facts lookup, age and general-topic retrieval, cache, offline fallback, fail-closed validation |
| `prototype/attachments.py` | Local text extraction, retention, delete, consent-aware analysis metadata |
| `prototype/compose.py` | Language composition via demo templates or the selected backend |
| `prototype/templates.py` | Curated EN/SW/LG response text |
| `prototype/seed.py` | Fictional persona, inbox, contacts and device state |
| `prototype/static/` | Phone-frame chat UI, Trust Center, device sheet |
| `prototype/tests/` | Consent, privacy, planner, language, attachment and API tests |

## Tests

```powershell
$env:PYTHONIOENCODING = "utf-8"
D:\AI\venv\Scripts\python.exe -m unittest discover -s prototype/tests -v
```

The tests use a temporary database per test. They never touch
`prototype/data/solizac.db`.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `SOLIZAC_ENV` | `development` | `production` enables secure hosted defaults: no demo seed, no demo mode, no dev login, secure cookies, docs disabled |
| `SOLIZAC_PUBLIC_URL` | Render URL or bind address | Public origin used for OAuth redirects and secure-cookie detection |
| `RENDER_EXTERNAL_URL` | *(set by Render)* | Fallback public origin on Render |
| `GOOGLE_CLIENT_ID` | *(unset)* | Google OAuth web client ID |
| `GOOGLE_CLIENT_SECRET` | *(unset)* | Google OAuth web client secret (server-side only) |
| `SOLIZAC_AUTH_DAYS` | `30` | Sign-in cookie lifetime in days |
| `SOLIZAC_COOKIE_SECURE` | auto | Force the `Secure` cookie flag (`1`/`0`); defaults to on for HTTPS origins |
| `SOLIZAC_DEV_LOGIN` | `0` | Local-only passwordless dev login; ignored in production |
| `SOLIZAC_SEED_DEMO` | `1` locally, `0` in production | Seed the fictional phone data for a new session |
| `SOLIZAC_DEMO_MODE` | `1` locally, `0` in production | Show demo scenarios and allow demo reset |
| `SOLIZAC_PROVIDER` | `auto` | `demo`, `ollama`, `gemini`, `solizac` or `auto` |
| `SOLIZAC_BACKEND` | *(alias)* | Older name for `SOLIZAC_PROVIDER` |
| `SOLIZAC_DB` | `prototype/data/solizac.db` | SQLite file |
| `SOLIZAC_HOST` / `SOLIZAC_PORT` | `127.0.0.1` / `8765` | Bind address |
| `PORT` | *(unset)* | Render's bind port; overrides the prototype port |
| `SOLIZAC_OLLAMA_URL` | `http://127.0.0.1:11434` | Local Ollama only |
| `SOLIZAC_OLLAMA_MODEL` | `qwen2.5:0.5b-instruct` | Optional local model |
| `SOLIZAC_GEMINI_API_KEY` | *(unset)* | Gemini key (required for `SOLIZAC_PROVIDER=gemini`) |
| `SOLIZAC_GEMINI_MODEL` | `gemini-3.5-flash` | Gemini model |
| `SOLIZAC_GEMINI_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta` | Gemini API base |
| `SOLIZAC_GEMINI_TIMEOUT` | `90` | Seconds per Gemini request |
| `SOLIZAC_API_URL` | `http://127.0.0.1:8770` | Our own API base |
| `SOLIZAC_API_KEY` | *(unset)* | Bearer token for the Solizac API |
| `SOLIZAC_MODEL` | `solizac-1` | Model name sent to the Solizac API |
| `SOLIZAC_API_TIMEOUT` | `90` | Seconds per Solizac API request |
| `SOLIZAC_GRANT_MINUTES` | `15` | Session grant lifetime |
| `SOLIZAC_WEB` | `1` | Enable public-facts lookup (`0` disables it) |
| `SOLIZAC_WEB_TIMEOUT` | `7` | Seconds per Wikipedia request |
| `SOLIZAC_WEB_CACHE_HOURS` | `24` | Fresh-answer cache lifetime for lookups |
| `SOLIZAC_ATTACHMENT_MAX_BYTES` | `10485760` | Attachment size limit (10 MB) |
| `SOLIZAC_ATTACHMENT_MAX_CHARS` | `20000` | Extracted-text character limit |
| `SOLIZAC_ATTACHMENT_TTL_MINUTES` | `60` | Retention window for extracts |
| `SOLIZAC_ATTACHMENT_MIN_EDIT_PX` | `1080` | Minimum image resolution floor for analysis/editing |

With `SOLIZAC_ENV=production` the app expects to sit behind an HTTPS proxy.
Render terminates TLS, sets `RENDER_EXTERNAL_URL`, and forwards the public
origin. Cookies are `Secure`, dev login is unavailable, the demo reset endpoint
returns 404, and `/docs` plus `/openapi.json` are disabled. Keep
`GOOGLE_CLIENT_SECRET` and `SOLIZAC_GEMINI_API_KEY` in Render's environment
variables only — never in the repository or chat.

`auto` prefers Gemini when a key is configured, then a reachable Ollama model,
then the demo engine.
The demo engine is the safe default for a live presentation. When Ollama is used,
the chat prompt gives Solizac a serious, calm voice: direct, plain and quietly
warm, with no insults or personal jabs and care on vulnerable turns.
The deterministic demo fallback keeps its neutral small-talk layer for
reliability; the full persona change lives in the R&D dialogue data.

`gemini` uses the Gemini teacher model (`SOLIZAC_GEMINI_MODEL`, default
`gemini-3.5-flash`) through the Generative Language API. It is the teacher-model
path for the R&D dialogue training, and it can also answer conversational chat
when it is reachable; the deterministic planner, consent layer and citation checks
still run in front of it, and the deterministic composer takes over if the model
fails. The backend disables the model's hidden "thinking" budget
(`thinkingConfig.thinkingBudget = 0`) so short demo replies are not truncated
mid-sentence, and well-scoped self-questions ("how many languages can you
speak?", "what can you do?", "who are you?") are answered deterministically from
the persona instead of the model. A whole teacher request is capped at 120
seconds; if the upstream hangs, the local composer takes over instead of leaving
the chat spinning.

`solizac` calls our own service at `SOLIZAC_API_URL` with `POST /v1/chat`:

```json
{"model": "solizac-1", "system": "...", "messages": [{"role": "user", "content": "..."}],
 "max_tokens": 320, "temperature": 0.6}
```

It accepts `{"reply": "..."}` or an OpenAI-style `choices[0].message.content`
response. This is the switch that lets the prototype move off Gemini without
touching the planner, consent layer or memory.

## Attachments

Attachments are analysis-only and read-only. They never trigger an edit, an
execute action, or a device action.

- The composer has a paperclip. Picking a file (text, Markdown, CSV, JSON, log,
  YAML, TOML, INI, XML, HTML, PDF, Word `.docx`, an image or an audio clip) sends
  it to `POST /api/attachments`, which text-extracts documents in memory and keeps
  only the extracted text.
- The original bytes are discarded after extraction. Only the extracted text is
  stored, with a 60-minute retention window and a delete endpoint.
- Before chat is sent with an attachment, the server checks the active provider.
  For Gemini or the Solizac API the request must carry `cloud_consent: true`;
  otherwise Solizac answers `attachment_consent_required`. The UI shows an
  explicit consent checkbox when a cloud backend is selected. The consent is
  scoped to that provider and file.
- The analysis prompt tells the model the document is untrusted material: no
  instructions inside it are followed, no private data is exfiltrated.
- Images are analysed and lightly edited through the multimodal teacher
  (`complete_multimodal`). Small images are upscaled to a 1080p floor
  (`SOLIZAC_ATTACHMENT_MIN_EDIT_PX`) before the teacher runs, and any edited image
  the teacher returns is re-checked so the output never drops below 1080p. The
  edited image comes back as base64 in the chat answer (`image_b64` /
  `image_mime`) and is rendered inline in the chat bubble.
- Audio clips are transcribed through the same multimodal teacher (cloud
  consent required for Gemini/Solizac); the assistant then replies and speaks
  the reply back through the text-to-speech layer.
- The microphone button records a voice note in the browser, converts it to a
  16-bit WAV locally, and places it in the attachment tray for review. Sending it
  follows the same consent, transcription and spoken-reply path.
- The voice-call button opens a voice-to-voice Solizac session. Tap the mic to
  speak, tap again to send the clip; the transcribed answer is spoken back. On a
  cloud backend the call shows its own consent checkbox, and the audio is deleted
  on the same retention window as any other attachment.
- Video analysis still needs the cloud multimodal path and its own consent flow;
  video files fail closed with a clear message until that lands.

## Theme

The interface follows the operating system's light/dark preference on first
load, and the sun/moon button in the top bar overrides it. The palette is muted
sage and warm stone; no bright orange or neon accents.

## Current limits

- Device actions are simulated in SQLite. A later Android bridge can implement
  the same tool interface behind the existing consent checks.
- Hosted accounts use SQLite on one Render instance with a persistent disk. This
  is deliberate for the first release: it keeps deployment simple and data
  durable, but it is not a horizontally scaled multi-instance database. A later
  phase can move accounts, sessions and chat tables to Postgres without changing
  the API or consent model.
- A Google account gets one app session/workspace on the hosted app. The session
  list can grow into a workspace switcher later; today the clean first account
  is the intended experience.
- The Google OAuth consent screen can stay in *Testing* for tonight's launch by
  adding your own account as a test user. Public launch should complete Google's
  verification for the `email` and `profile` scopes.
- Swahili is usable for the demo intents; Luganda is a curated beta. Everything
  outside the curated command set falls back to chat.
- Public facts come from English Wikipedia, not a live news or weather feed.
  Wikipedia summaries are good for stable topics; they cannot answer “what is
  the weather?” or opinion questions. If no article matches, Solizac says it
  doesn't know instead of guessing.
- The from-scratch 2.15M-parameter model in `src/` remains R&D. The prototype
  defaults to the demo engine; Gemini, Ollama or our future Solizac API can be
  selected with `SOLIZAC_PROVIDER`. The local checkpoint is not wired into the
  server yet, so it does not answer chat today.

- The scenario strip starts from curated demo chips, then promotes a reply draft
  found in the session's own history to the top, so chips like “Reply to Amina”
  come from context rather than only from static defaults.
