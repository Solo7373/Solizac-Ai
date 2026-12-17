# Solizac AI prototype

A browser-based personal assistant website for Joan Namusoke, a fictional
final-year student and thrift seller in Kampala. Solizac chats, remembers,
learns rules you teach it, and performs workspace actions only after an explicit,
scoped permission grant.

**Built by Solomon Sserugo · Uganda.** The public teacher is branded
**Solizac Teacher**: the browser shows one Solizac service surface while the
model chain, vendor and key health stay server-side. The upstream provider is
still disclosed in the published Privacy Policy, as data-protection law
requires.

It is a real responsive web app: open the same URL on a laptop, desktop or
phone browser. On desktop it shows a two-column browser workspace with a trust
sidebar; on smaller screens that sidebar becomes a drawer opened by the menu
button, and the chat fills the page. The optional **Workspace** panel is a
normal web panel for demo messages, notes, reminders, calendar and contacts —
there is no phone mockup, bezel or app install.

The hosted app creates **personal accounts with an emailed six-digit code**.
Enter an email, receive a code, verify it, then choose the name Solizac greets
you with (“Hi Solomon,”). The first verified sign-in creates the account and a
clean workspace: no Joan demo data, no demo scenarios, no dev login. Google
sign-in remains available as an optional second method. On a local development
server, the code is shown on the sign-in card so the flow can be tested before
email credentials exist; production sends real email through Brevo's HTTPS API
or SMTP and never shows the code.

On a preview deployment with `SOLIZAC_DEMO_ACCESS=1` and
`SOLIZAC_PROVIDER=demo`, the sign-in card also offers **Try the demo — no
sign-in**. That creates a disposable guest workspace seeded with fictional
sample data, so the app can be tested without an email provider or AI key. Real
accounts still require email verification; the guest option is ignored for
hosted providers and never seeds verified accounts.

Simple greetings and small talk work out of the box in English, Swahili,
Luganda and French — “hi”, “how are you?”, “thanks”, “tell me a joke”, “who are
you?” and “goodbye” all get a natural reply without touching the device.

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
start_solizac.cmd
```

The menu starts the guest demo, a local account, or Solizac Teacher, and can
open or stop the running server. The older `run_solizac*.cmd` launchers still
work for direct starts.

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

For local sign-in, the email-code flow works out of the box in development:
the six-digit code is shown on the sign-in card and printed in the server
terminal instead of being emailed. No email provider is needed for local testing.

For a one-click local account you can also start with:

```powershell
$env:SOLIZAC_DEV_LOGIN = "1"
D:\AI\venv\Scripts\python.exe -m prototype
```

The sign-in card then also shows **Continue locally (dev)**. Dev login is
ignored when `SOLIZAC_ENV=production`.

## Accounts and sign-in

- **Email one-time code** is the primary method. The member enters an email,
  receives a six-digit code, and proves control of the address by entering it.
  No password is ever handled by the app.
- A **new address** gets one more step: choose the display name used for the
  greeting. A **returning address** signs straight in after the code and keeps
  the original workspace and name.
- Codes are stored as HMAC hashes, not plain text. They expire after 10 minutes,
  are single-use, allow five attempts, and are rate-limited per address and per
  client. The name step uses a separate single-use token that expires after
  10 minutes.
- **Google OAuth 2.0 Authorization Code + PKCE** is optional and uses scopes
  `openid email profile`. A verified Google address is linked to the same
  personal account instead of creating a second workspace.
- The browser receives an opaque session token in an `HttpOnly`, `SameSite=Lax`
  cookie. Only its SHA-256 hash is stored in SQLite. Production cookies are
  `Secure` because the public URL is HTTPS.
- A stored session is released only for an account with a verified email or
  phone. Every personal API route also checks the route's session ownership: a
  browser-supplied `session_id` is accepted only when it belongs to the
  signed-in account. The model cannot create users, sessions or grants.
- `POST /auth/logout` revokes the stored session and clears the cookie.
- **Trust Center → Account** lets a signed-in person download a JSON copy of
  their account and workspaces, or delete the account. Export excludes
  session-token and one-time-code hashes. Deletion runs in one transaction,
  erases chats, attachments, memories, grants and audit history, and revokes
  every sign-in for the account.
- Production starts clean: `SOLIZAC_ENV=production` forces debug codes off,
  requires a configured email transport (Brevo HTTPS API or SMTP) for email
  sign-in, and disables the demo seed, demo scenarios, dev login and the API
  docs. Existing demo data is local only. The one explicit exception is a
  preview deployment with `SOLIZAC_DEMO_ACCESS=1` and `SOLIZAC_PROVIDER=demo`:
  its disposable guest workspaces are seeded, while verified accounts remain
  clean and email sign-in still fails closed without a transport.

## Teacher, branding and legal pages

- **Solizac Teacher is a multi-model service.** The primary model is
  `SOLIZAC_GEMINI_MODEL` (default `gemini-3.8-flash`) and the ordered fallback
  chain is `SOLIZAC_GEMINI_MODELS` (default `gemini-3.6-flash` and
  `gemini-flash-latest`). If a model id is retired, the primary is rate-limited,
  or a key is rejected, the adapter walks the chain and rotates keys before it
  falls back to the local composer. This is the "multi-model teacher" in the
  product, not a claim that every vendor is different. Note that as of December
  2026 `gemini-3.5-flash` is a legacy alias that still resolves for existing
  callers but routes to `gemini-3.6-flash`; new deployments should use the
  current GA ids above. Operators can override both settings without a code
  change.
- **Clients do not see the upstream vendor or model.** `/api/bootstrap` and
  `/api/health` return only the public teacher view: label, kind, online, cloud,
  fallback and `multi_model`. The health payload deliberately stays HTTP 200 and
  reports `"status": "degraded"` when a hosted teacher is configured but not
  serving; monitors must inspect the JSON body.
- **Operator diagnostics are separate.** Set `SOLIZAC_OPERATOR_TOKEN` and call
  `GET /api/operator/teacher` with the `X-Solizac-Operator` header from a trusted
  shell to see the full backend `describe()` payload (vendor, model, key pool,
  last error). Without the token the route returns 404, so a browser cannot
  discover it. Never put the operator token in client-side code.
- **Published legal pages.** `/privacy` and `/terms` are bilingual English/French
  pages linked from the sign-in card, sidebar and Trust Center. They name Render,
  Google and, where configured, Brevo as subprocessors, explain temporary
  attachment handling and point to the configured contact.
  `SOLIZAC_CONTACT_EMAIL` sets that address; if it is unset, the verified
  `SOLIZAC_EMAIL_FROM` / `SOLIZAC_SMTP_FROM` mailbox is used.
- **Developer credit.** "Built by Solomon Sserugo · Uganda" appears on the
  sign-in card, in the sidebar and in the Trust Center. The same credit is in
  this README and the launch docs.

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

The full launch checklist (Render service, email delivery, Gemini billing,
monitoring, backups and the remaining product work) is tracked in
[`docs/STATUS.md`](../docs/STATUS.md). This section covers the service itself.

Requirements: a Render account, an email delivery option (Brevo's HTTPS API or
Gmail SMTP), and a paid Render web service with a persistent disk for durable
accounts. A free Render preview can run with Brevo, but its disk is ephemeral,
so accounts and chats reset on restart or redeploy. Google Cloud is optional and
only needed if you also want **Continue with Google**.

A copy-paste checklist with troubleshooting and the zero-cost preview path lives
in [`docs/DEPLOY_RENDER.md`](../docs/DEPLOY_RENDER.md). The paid launch shape is
in `render.yaml`; the free preview Blueprint is `render.free.yaml`, which needs
no email or AI keys and opens the no-signup guest demo. Add Brevo values later
only if you want to test verified email accounts on the preview. Day-2
monitoring, incident triage, secret rotation and restore drills are in
[`docs/OPERATIONS.md`](../docs/OPERATIONS.md).

1. Push this repository to GitHub.
2. Create the Render **Blueprint** from `render.yaml`:
   - Build: `pip install -r requirements-web.txt`
   - Start: `uvicorn prototype.app:app --host 0.0.0.0 --port $PORT`
   - Health check: `/api/health`
   - Disk: 1 GB mounted at `/var/data`

   Render prompts for the email secrets during Blueprint creation. Enter the
   Brevo values **or** the SMTP values, or add them in **Environment** later;
   email sign-in shows as unavailable until one transport is configured. Note
   the final `https://<service>.onrender.com` URL. If `solizac.onrender.com` is
   already taken, Render assigns a suffix.
3. These are the environment values the app uses:

   | Variable | Value |
   | --- | --- |
   | `SOLIZAC_ENV` | `production` |
   | `SOLIZAC_DB` | `/var/data/solizac.db` |
   | `SOLIZAC_SEED_DEMO` | `0` |
   | `SOLIZAC_DEMO_MODE` | `0` |
   | `SOLIZAC_DEV_LOGIN` | `0` |
   | `SOLIZAC_DEMO_ACCESS` | `0` (durable launch; only `1` on a free preview with `SOLIZAC_PROVIDER=demo`) |
   | `SOLIZAC_EMAIL_PROVIDER` | `auto`, `brevo` or `smtp` |
   | `SOLIZAC_BREVO_API_KEY` | Brevo transactional API key (HTTPS email path) |
   | `SOLIZAC_EMAIL_FROM` | Verified sender address for Brevo or SMTP |
   | `SOLIZAC_SMTP_HOST` | e.g. `smtp.gmail.com` (SMTP path only) |
   | `SOLIZAC_SMTP_PORT` | `587` for STARTTLS, `465` for SSL (SMTP path only) |
   | `SOLIZAC_SMTP_STARTTLS` | `1` when the port is `587` (SMTP path only) |
   | `SOLIZAC_SMTP_SSL` | `1` when the port is `465` (SMTP path only) |
   | `SOLIZAC_SMTP_USER` | the full mailbox address (SMTP path only) |
   | `SOLIZAC_SMTP_PASSWORD` | the provider's **app password** (SMTP path only) |
   | `SOLIZAC_SMTP_FROM` | sender address, usually the same mailbox (legacy alias) |
   | `SOLIZAC_GEMINI_API_KEY` | optional; enables free-form chat |
   | `SOLIZAC_PROVIDER` | `gemini` (or `demo`) |
   | `SOLIZAC_BACKUP_ENABLED` | `1` |
   | `SOLIZAC_BACKUP_DIR` | `/var/data/backups` |
   | `SOLIZAC_BACKUP_KEEP` | `7` |
   | `SOLIZAC_BACKUP_HOURS` | `24` |
   | `GOOGLE_CLIENT_ID` | optional; only for Google sign-in |
   | `GOOGLE_CLIENT_SECRET` | optional; only for Google sign-in |

   Render blocks outbound SMTP on port 25 for every plan, and blocks 465/587 on
   free services. The Blueprint uses the paid Starter instance, so SMTP works;
   on a free preview use Brevo's HTTPS API instead. Never commit the Brevo key,
   SMTP password or Google secret.

   Do not set `SOLIZAC_PUBLIC_URL` on the `onrender.com` URL. Render supplies
   `RENDER_EXTERNAL_URL` and the app uses it for OAuth redirects. Set it to
   `https://your-domain.com` only after the custom domain is attached.

4. Run the read-only preflight with the deployed environment loaded (or from the
   Render Shell) to catch missing production settings before inviting anyone:

   ```bash
   python scripts/preflight.py
   ```

   It prints pass/warn/fail rows, never prints secret values, and exits non-zero
   when a launch blocker is still present.
5. Deploy, open the Render URL, enter your email, and use the code that arrives.
   The first screen should be the Solizac sign-in card, followed by the name
   step and a clean “Hi Solomon,” workspace. Returning addresses skip the name
   step.

### Email delivery

Two transports are supported. `SOLIZAC_EMAIL_PROVIDER=auto` (the default)
prefers Brevo when its API key and a sender are present, then SMTP.

**Option A — Brevo HTTPS API (recommended; works on free Render).** Render's
free web services block outbound SMTP on ports 25, 465 and 587, but HTTPS on
port 443 works. Brevo's free plan allows 300 emails/day (campaigns and
transactional combined), requires a verified sender address and adds Brevo
branding to emails.

1. Create a free Brevo account (no card required). Brevo may review a new
   account before enabling sending.
2. Under **Senders, Domains & Dedicated IPs → Senders**, add the address you
   want to send from and click the verification link Brevo emails you.
3. Under **SMTP & API → API keys**, create a transactional API key (starts with
   `xkeysib-`).
4. Set `SOLIZAC_EMAIL_PROVIDER=brevo` (or leave `auto`),
   `SOLIZAC_BREVO_API_KEY` to that key, `SOLIZAC_EMAIL_FROM` to the verified
   sender, and `SOLIZAC_CONTACT_EMAIL` to a monitored mailbox.

**Option B — Gmail SMTP (paid Render instance or self-hosting).** Gmail with
2-Step Verification enabled:

1. In your Google Account, open **Security → 2-Step Verification → App
   passwords** and create one named `Solizac`.
2. Use `smtp.gmail.com`, port `587`, STARTTLS on, your full Gmail address as
   `SOLIZAC_SMTP_USER` and the 16-character app password as
   `SOLIZAC_SMTP_PASSWORD`. Do not use your normal account password.
3. Set `SOLIZAC_EMAIL_FROM` (or `SOLIZAC_SMTP_FROM`) to the same Gmail address.

If delivery fails, the sign-in card says the email could not be sent, and the
Render logs show the transport error class/reason without secrets. For SMTP,
check the port/TLS pairing first: `465` needs `SOLIZAC_SMTP_SSL=1`; `587` needs
`SOLIZAC_SMTP_STARTTLS=1`. For Brevo, confirm the sender is verified, the API key
is active, and the free daily limit has not been reached.

### Optional: Google Cloud Console

Email codes are enough to launch. Do this only if you want the extra
**Continue with Google** button:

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
   in the **Workspace** panel's **Sent** tab.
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

The scenario chips use English prompts by default and switch to French prompts
when the interface is French; replies follow the selected language (English,
Swahili, Luganda or French). Common Swahili, Luganda and French commands are
also recognized directly, and French matching ignores accents so “réponds” and
“reponds” both work. See the demo script for examples.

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
| `prototype/auth.py` | Email-code accounts, optional Google OAuth/PKCE, hashed cookie sessions, rate limits |
| `prototype/verification.py` | Email one-time codes, Brevo HTTPS / SMTP delivery, hashed codes, resend limits, registration tokens |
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
| `SOLIZAC_ENV` | `development` | `production` enables secure hosted defaults: no demo seed, no demo mode, no dev login, no debug codes, secure cookies, docs disabled |
| `SOLIZAC_PUBLIC_URL` | Render URL or bind address | Public origin used for OAuth redirects and secure-cookie detection |
| `RENDER_EXTERNAL_URL` | *(set by Render)* | Fallback public origin on Render |
| `SOLIZAC_EMAIL_PROVIDER` | `auto` | `auto`, `brevo` or `smtp`; `auto` prefers Brevo when configured, then SMTP |
| `SOLIZAC_BREVO_API_KEY` | *(unset)* | Brevo transactional API key; HTTPS delivery works on Render free or paid |
| `SOLIZAC_EMAIL_FROM` | SMTP sender | Shared sender address for Brevo and SMTP verification emails |
| `SOLIZAC_EMAIL_TIMEOUT` | `20` | Seconds before an email delivery request fails |
| `SOLIZAC_SMTP_HOST` | *(unset)* | SMTP server for email codes; required for the SMTP transport |
| `SOLIZAC_SMTP_PORT` | `587` (or `465` with SSL) | SMTP port; Render allows 465/587 on paid instances |
| `SOLIZAC_SMTP_STARTTLS` | `1` when not SSL | Upgrade the connection with STARTTLS (port 587) |
| `SOLIZAC_SMTP_SSL` | `0` | Use implicit TLS (port 465); mutually exclusive with STARTTLS |
| `SOLIZAC_SMTP_USER` | *(unset)* | SMTP login, usually the full mailbox address |
| `SOLIZAC_SMTP_PASSWORD` | *(unset)* | SMTP app password; never the mailbox password |
| `SOLIZAC_SMTP_FROM` | SMTP user | Legacy alias for the sender address |
| `SOLIZAC_SMTP_TIMEOUT` | `20` | Legacy alias for `SOLIZAC_EMAIL_TIMEOUT` |
| `SOLIZAC_CONTACT_EMAIL` | sender address | Public contact on the Privacy and Terms pages and privacy requests |
| `SOLIZAC_OPERATOR_TOKEN` | *(unset)* | Enables the operator-only `/api/operator/teacher` diagnostics route; unset means 404 |
| `SOLIZAC_OTP_TTL` | `600` | Verification-code lifetime in seconds |
| `SOLIZAC_OTP_RESEND` | `45` | Minimum seconds between codes to one address |
| `SOLIZAC_OTP_ATTEMPTS` | `5` | Wrong guesses before a code is consumed |
| `SOLIZAC_OTP_DEBUG` | `1` locally, `0` in production | Show the code on the local sign-in card instead of sending mail; forced off in production |
| `GOOGLE_CLIENT_ID` | *(unset)* | Optional Google OAuth web client ID |
| `GOOGLE_CLIENT_SECRET` | *(unset)* | Optional Google OAuth web client secret (server-side only) |
| `SOLIZAC_AUTH_DAYS` | `30` | Sign-in cookie lifetime in days |
| `SOLIZAC_COOKIE_SECURE` | auto | Force the `Secure` cookie flag (`1`/`0`); defaults to on for HTTPS origins |
| `SOLIZAC_DEV_LOGIN` | `0` | Local-only passwordless dev login; ignored in production |
| `SOLIZAC_SEED_DEMO` | `1` locally, `0` in production | Seed the fictional phone data for a new session |
| `SOLIZAC_DEMO_MODE` | `1` locally, `0` in production | Show demo scenarios and allow demo reset |
| `SOLIZAC_DEMO_ACCESS` | `0` | Preview-only no-signup guest demo: **Try the demo — no sign-in** creates a disposable, seeded guest workspace. Works only with `SOLIZAC_PROVIDER=demo`; ignored/closed for hosted providers |
| `SOLIZAC_PROVIDER` | `auto` | `demo`, `ollama`, `gemini`, `solizac` or `auto` |
| `SOLIZAC_BACKEND` | *(alias)* | Older name for `SOLIZAC_PROVIDER` |
| `SOLIZAC_DB` | `prototype/data/solizac.db` | SQLite file |
| `SOLIZAC_BACKUP_ENABLED` | `1` in production, `0` locally | Verified SQLite snapshots at startup and on an interval |
| `SOLIZAC_BACKUP_DIR` | next to the database | Snapshot folder |
| `SOLIZAC_BACKUP_KEEP` | `7` | Snapshots kept before pruning |
| `SOLIZAC_BACKUP_HOURS` | `24` | Hours between snapshots |
| `SOLIZAC_HOST` / `SOLIZAC_PORT` | `127.0.0.1` / `8765` | Bind address |
| `PORT` | *(unset)* | Render's bind port; overrides the prototype port |
| `SOLIZAC_OLLAMA_URL` | `http://127.0.0.1:11434` | Local Ollama only |
| `SOLIZAC_OLLAMA_MODEL` | `qwen2.5:0.5b-instruct` | Optional local model |
| `SOLIZAC_GEMINI_API_KEY` | *(unset)* | Primary Gemini key (required for `SOLIZAC_PROVIDER=gemini`) |
| `SOLIZAC_GEMINI_API_KEYS` | *(unset)* | Optional comma-separated failover keys from separate projects |
| `SOLIZAC_GEMINI_MODEL` | `gemini-3.8-flash` | Primary teacher model |
| `SOLIZAC_GEMINI_MODELS` | `gemini-3.6-flash, gemini-flash-latest` | Ordered fallback models for the multi-model teacher; comma/space separated |
| `SOLIZAC_GEMINI_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta` | Gemini API base |
| `SOLIZAC_GEMINI_TIMEOUT` | `30` | Seconds per Gemini attempt |
| `SOLIZAC_GEMINI_BUDGET` | `45` | Total seconds for one teacher request before local fallback |
| `SOLIZAC_GEMINI_MAX_CONCURRENCY` | `4` | Simultaneous Gemini calls per process |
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
origin. Cookies are `Secure`, debug codes and dev login are unavailable, the
demo reset endpoint returns 404 for normal accounts (preview guest workspaces
are the exception when `SOLIZAC_DEMO_ACCESS=1` and `SOLIZAC_PROVIDER=demo`),
`/docs` and `/openapi.json` are disabled, and email sign-in fails closed unless
Brevo or SMTP is configured. Keep
`SOLIZAC_BREVO_API_KEY`, `SOLIZAC_SMTP_PASSWORD`, `GOOGLE_CLIENT_SECRET`,
`SOLIZAC_OPERATOR_TOKEN` and `SOLIZAC_GEMINI_API_KEY` in Render's environment
variables only — never in the repository or chat.

`auto` prefers Gemini when a key is configured, then a reachable Ollama model,
then the demo engine.
The demo engine is the safe default for a live presentation. When Ollama is used,
the chat prompt gives Solizac a serious, calm voice: direct, plain and quietly
warm, with no insults or personal jabs and care on vulnerable turns.
The deterministic demo fallback keeps its neutral small-talk layer for
reliability; the full persona change lives in the R&D dialogue data.

`gemini` uses the Gemini teacher model (`SOLIZAC_GEMINI_MODEL`, default
`gemini-3.8-flash`) through the Generative Language API. It is the teacher-model
path for the R&D dialogue training, and it can also answer conversational chat
when it is reachable; the deterministic planner, consent layer and citation checks
still run in front of it, and the deterministic composer takes over if the model
fails. The backend disables the model's hidden "thinking" budget
(`thinkingConfig.thinkingBudget = 0`) so short demo replies are not truncated
mid-sentence, and well-scoped self-questions ("how many languages can you
speak?", "what can you do?", "who are you?") are answered deterministically from
the persona instead of the model. A whole teacher request is capped at
`SOLIZAC_GEMINI_BUDGET` seconds (45 by default); if the upstream hangs, the local
composer takes over instead of leaving the chat spinning. The request uses the
`x-goog-api-key` header, never a key in the URL.

## Keeping Gemini online

The app already retries transient failures, rotates keys, and falls back to the
curated composer instead of breaking the chat. That is reliability, not a
guarantee: **a free-tier Gemini key cannot be active 24/7**. Free quotas are
small, per project and shared by every key in that project, so a busy workspace
will hit `429` and local replies will appear intermittently by design.

For a production workspace:

1. Enable billing on the Google AI Studio project (paid tier) and set a budget
   alert. Paid-tier prompts are not used to improve Google's products; free-tier
   prompts may be.
2. Use a stable GA model id, not a preview or experimental alias, and request a
   quota increase if the expected chats per minute exceed the default.
3. Keep the key server-side in Render's environment variables. Restrict it to
   the Generative Language API, keep local and production keys separate, and
   rotate it on a schedule or immediately if it leaks.
4. `SOLIZAC_GEMINI_API_KEYS` adds failover keys from *separate* projects. Two
   keys from one project share one quota and do not add capacity. Do not use
   extra projects to evade Google's limits; use the paid tier and a quota
   increase instead.
5. Watch `/api/health`. `status: degraded` means the requested Gemini backend is
   not serving: no key, a configuration fallback, or every key cooling down
   after `429`/`401`/`403`. Add an external uptime monitor and a Render alert on
   this endpoint.
6. Keep one Render instance. SQLite and the key-cooldown state are per process;
   horizontal scaling would need Postgres and a shared rate-limit store.

If a request still fails after keys, models and retries are exhausted, the reply
falls back to the local composer and the attachment audit records `local`, not a
cloud provider. The member sees an answer; monitoring sees the degradation.

`solizac` calls our own service at `SOLIZAC_API_URL` with `POST /v1/chat`:

```json
{"model": "solizac-1", "system": "...", "messages": [{"role": "user", "content": "..."}],
 "max_tokens": 320, "temperature": 0.6}
```

It accepts `{"reply": "..."}` or an OpenAI-style `choices[0].message.content`
response. This is the switch that lets the prototype move off Gemini without
touching the planner, consent layer or memory.

## Backups and account data

- **Export.** `GET /api/account/export` (Trust Center → Account) returns one
  JSON file with the profile, linked sign-in methods, workspaces, messages,
  attachments, permission requests, grants, memories, device data and audit
  history. Session-token hashes and one-time codes are excluded because they are
  security material, not personal content.
- **Delete.** `DELETE /api/account` needs a typed `DELETE` or `SUPPRIMER`
  confirmation. It erases the account and every owned workspace row in one
  transaction, removes pending codes for its email addresses and phone number,
  and clears the cookie. There is no soft-delete copy in the live database;
  older snapshots can still hold one until they age out of the retention window.
- **Automatic snapshots.** In production, `SOLIZAC_BACKUP_ENABLED=1` writes a
  verified SQLite snapshot at startup and every `SOLIZAC_BACKUP_HOURS` (24 by
  default) into `SOLIZAC_BACKUP_DIR`, keeping `SOLIZAC_BACKUP_KEEP` copies
  (7 by default). The snapshot uses SQLite's online backup API, so it is
  consistent while the app is serving.
- **Manual backup and restore.**
  `python scripts/backup_db.py --out-dir D:\backups --keep 14` creates a
  snapshot; `--verify FILE` checks one; `--restore FILE` replaces the database
  after copying the current file to `<name>.before-restore`. Stop the app before
  restoring.
- **Off-instance copy.** The automatic snapshots live on the same Render disk as
  the database. That protects against a bad write or accidental deletion, not
  against losing the disk. Copy the latest snapshot to separate storage on a
  schedule you can verify.

## Attachments

Attachments are analysis-only and read-only. They never trigger an edit, an
execute action, or a device action.

- The composer has a paperclip. Picking a file (text, Markdown, CSV, JSON, log,
  YAML, TOML, INI, XML, HTML, PDF, Word `.docx`, an image or an audio clip) sends
  it to `POST /api/attachments`, which text-extracts documents in memory and keeps
  only the extracted text.
- The original document bytes are discarded after text extraction. Only the
  extracted text is stored, with a 60-minute retention window and a delete
  endpoint. Images and audio are kept as a temporary server-side copy for the
  same window so multimodal analysis can run; the copy is blanked after expiry.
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

The default is **Obsidian & Ivory**: a near-black obsidian canvas with elevated
charcoal surfaces and restrained champagne-gold actions. The sun/moon button in
the top bar switches to the warm ivory light palette. A first visit starts in
Obsidian dark; once someone chooses a theme, that choice is saved and wins on
the next visit.

The design is intentionally curated rather than a full appearance editor.
Per-account wallpapers, arbitrary accent colours, gradients, patterns, surface
opacity and background blur are not part of the product UI. They make contrast
and readability account-dependent, add megabytes of base64 image data to the
database and every backup, and weaken a recognisable product identity. The
tokens live in `prototype/static/styles.css`; both themes use the local system
font stack, so the strict `default-src 'self'` policy needs no font exception.

## Current limits

- Device actions are simulated in SQLite. A later Android bridge can implement
  the same tool interface behind the existing consent checks.
- Hosted accounts use SQLite on one Render instance with a persistent disk. This
  is deliberate for the first release: it keeps deployment simple and data
  durable, but it is not a horizontally scaled multi-instance database. A later
  phase can move accounts, sessions and chat tables to Postgres without changing
  the API or consent model.
- Each verified email address gets one personal account and one app
  workspace on the hosted app. Google, when enabled, links to the same account.
  The session list can grow into a workspace switcher later; today the clean
  first account is the intended experience.
- Email delivery uses Brevo's HTTPS transactional API (works on Render free or
  paid; free plan: 300 emails/day with a verified sender and Brevo branding) or
  an SMTP provider when configured. Gmail SMTP needs a paid Render instance
  because free services block outbound SMTP ports and has daily sending limits.
  The Google OAuth consent screen is optional and can stay in *Testing* by
  adding your own account as a test user.
- French is a full-stack language: interface copy, intent matching, permission
  reasons, scope labels, replies, dates, TTS and tests all have French variants.
  Swahili is usable for the demo intents; Luganda is a curated beta. Everything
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
