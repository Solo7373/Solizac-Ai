# Deploy Solizac AI on Render

This is the shortest safe path to a public URL with personal email-code
accounts, verified addresses, clean per-account workspaces and HTTPS microphone
access. Google sign-in is optional; email verification is the primary method.

## 1. Prerequisites

- The repository pushed to GitHub.
- A Render account. Choose the hosting shape deliberately:
  - **Paid Starter + persistent disk** (`render.yaml`): durable accounts and
    chats, daily snapshots, and outbound SMTP on ports `465`/`587` if you want
    Gmail SMTP. This is the public-launch shape.
  - **Free web service** (no card, no disk): works for a throwaway preview or
    demo. It sleeps after inactivity, its filesystem resets on restart or
    redeploy, and Render blocks outbound SMTP on ports `25`, `465` and `587`.
    `render.free.yaml` starts with `SOLIZAC_PROVIDER=demo` and
    `SOLIZAC_DEMO_ACCESS=1`, so visitors can click **Try the demo — no sign-in**
    and get a disposable, fictional guest workspace without any email or AI key
    configured. Treat all accounts and chats as temporary.
- For verified accounts (required for the durable launch), one email delivery
  path:
  - **Brevo transactional API over HTTPS** (free plan: 300 emails/day, verified
    sender required, Brevo branding on emails). Works on both free and paid
    Render services because it uses port `443`.
  - **Gmail SMTP with an app password** on a paid Render instance, or
    self-hosting. Gmail needs 2-Step Verification enabled.
- Optional: a Google Cloud project if you also want **Continue with Google**.

> Render blocks port `25` on every plan and blocks `465`/`587` on free web
> services. Never put the free plan in production with SMTP configured; use
> Brevo's HTTPS API instead.

## 2. Configure email delivery

### Option A — Brevo HTTPS API (recommended; free and paid)

1. Create a free Brevo account at <https://www.brevo.com/>. No card is needed.
   Brevo may review a new account before enabling sending.
2. In Brevo, open **Senders, Domains & Dedicated IPs → Senders**, add the
   address you want to send from, and click the verification link Brevo emails
   you. On the free plan, a verified sender address is enough; no custom domain
   is required.
3. Open **SMTP & API → API keys**, create a transactional API key, and copy it
   (it starts with `xkeysib-`). Never commit it.
4. Use these values in Render:

   | Variable | Value |
   | --- | --- |
   | `SOLIZAC_EMAIL_PROVIDER` | `brevo` (or `auto`) |
   | `SOLIZAC_BREVO_API_KEY` | the Brevo API key |
   | `SOLIZAC_EMAIL_FROM` | the verified Brevo sender address |
   | `SOLIZAC_CONTACT_EMAIL` | a monitored support/privacy mailbox (defaults to the sender) |

Leave `SOLIZAC_SMTP_*` blank when using Brevo.

### Option B — Gmail SMTP (paid Render instance)

1. Open your Google Account → **Security**.
2. Turn on **2-Step Verification** if it is not already on.
3. Open **App passwords**, create one named `Solizac`, and copy the
   16-character value. This is not your normal account password.
4. Use these values in Render:

   | Variable | Value |
   | --- | --- |
   | `SOLIZAC_EMAIL_PROVIDER` | `smtp` (or `auto` with no Brevo key) |
   | `SOLIZAC_SMTP_HOST` | `smtp.gmail.com` |
   | `SOLIZAC_SMTP_PORT` | `587` |
   | `SOLIZAC_SMTP_STARTTLS` | `1` |
   | `SOLIZAC_SMTP_SSL` | `0` |
   | `SOLIZAC_SMTP_USER` | your full Gmail address |
   | `SOLIZAC_SMTP_PASSWORD` | the 16-character app password |
   | `SOLIZAC_EMAIL_FROM` | the same Gmail address (`SOLIZAC_SMTP_FROM` also works) |
   | `SOLIZAC_CONTACT_EMAIL` | a monitored support/privacy mailbox |

### Other providers

For SMTP, use the provider's host and port. For port `465`, set
`SOLIZAC_SMTP_SSL=1`; for port `587`, set `SOLIZAC_SMTP_STARTTLS=1`. Never enable
both. Keep the sender address on a domain the provider authorises, or mail may
be rejected as spoofing. For another HTTPS email API, add a small adapter next
to `_send_brevo_email` in `prototype/verification.py`.

## 3. Create the Render service

### Blueprint path — durable paid service (recommended for launch)

1. In Render, choose **New → Blueprint** and connect the repository.
2. Render reads [`render.yaml`](../render.yaml):
   - build: `pip install -r requirements-web.txt`
   - start: `uvicorn prototype.app:app --host 0.0.0.0 --port $PORT`
   - health check: `/api/health`
   - disk: 1 GB at `/var/data`
   - plan: Starter (paid; required for the disk, and for SMTP if you use it)
3. When Render prompts for secret values, enter either the Brevo values or the
   SMTP values from section 2; leave the unused path blank. Leave
   `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` blank unless you are also
   enabling Google. Leave `SOLIZAC_GEMINI_API_KEY` blank only if you accept the
   demo engine or configure it later.
4. Approve the plan and let the first deploy finish. Note the exact URL, for
   example `https://solizac-xxxx.onrender.com`.
5. Open the URL and send yourself a code. If the email does not arrive, check
   the [common failures](#7-common-failures) section. Google is not required.
   For a zero-cost preview, use `render.free.yaml` instead of `render.yaml` as
   described below.

### Manual path — same durable setup

Create a **Web Service** with the repository, Python runtime, the build and
start commands above, health check `/api/health`, and a 1 GB disk mounted at
`/var/data`. Add the environment variables from `render.yaml` and section 4.

### Free preview path — no card, no keys, ephemeral data

Use this only to demo the hosted app or test the onboarding flow.
`render.free.yaml` requires no environment variables or accounts: it runs the
demo engine with `SOLIZAC_DEMO_ACCESS=1`, so a visitor clicks **Try the demo —
no sign-in** and gets a disposable guest workspace seeded with fictional sample
data. Guest workspaces, real accounts, chats, attachments and backups disappear
when the free service sleeps or redeploys, and the browser may wait while Render
cold-starts it.

**Blueprint path (recommended for preview):**

1. In Render, choose **New → Blueprint**, connect this repository, and set
   **Blueprint Path** to `render.free.yaml`.
2. Deploy with no prompted environment variables. The service starts on the
   free plan with no disk, `SOLIZAC_PROVIDER=demo`, `SOLIZAC_DEMO_ACCESS=1` and
   `SOLIZAC_BACKUP_ENABLED=0`.
3. Open the `https://<service>.onrender.com` URL and click **Try the demo — no
   sign-in**. You can test chat, consent cards, notes, reminders and French
   without signing up. The card labels it as a temporary workspace with
   fictional data.
4. Optional, to test verified email accounts too: add `SOLIZAC_BREVO_API_KEY`,
   `SOLIZAC_EMAIL_FROM` and `SOLIZAC_CONTACT_EMAIL` in Render → Environment (and
   set `SOLIZAC_EMAIL_PROVIDER=brevo`), using section 2 Option A.
5. Optional later: add `SOLIZAC_GEMINI_API_KEY`, change `SOLIZAC_PROVIDER` to
   `gemini` for hosted teacher replies, and set `SOLIZAC_DEMO_ACCESS=0` (guest
   access also closes automatically whenever the provider is not `demo`), or
   add Google OAuth variables.
6. Move to the paid Starter blueprint (`render.yaml`) before inviting real
   users or storing real work.

**Manual path (equivalent):**

1. In Render, create a **Web Service** manually.
2. Build command: `pip install -r requirements-web.txt`.
   Start command: `uvicorn prototype.app:app --host 0.0.0.0 --port $PORT`.
   Health check path: `/api/health`. Choose the **Free** instance type and do
   **not** attach a disk.
3. Set these environment variables:

   | Variable | Value |
   | --- | --- |
   | `SOLIZAC_ENV` | `production` |
   | `SOLIZAC_PROVIDER` | `demo` for preview, or `gemini` with a free Google AI Studio key |
   | `SOLIZAC_DEMO_ACCESS` | `1` for the no-signup preview demo; needed only with `SOLIZAC_PROVIDER=demo` |
   | `SOLIZAC_BACKUP_ENABLED` | `0` |
   | `SOLIZAC_SEED_DEMO` | `0` |
   | `SOLIZAC_DEMO_MODE` | `0` |
   | `SOLIZAC_DEV_LOGIN` | `0` |

   Optional for verified accounts: `SOLIZAC_EMAIL_PROVIDER=brevo`,
   `SOLIZAC_BREVO_API_KEY`, `SOLIZAC_EMAIL_FROM`, `SOLIZAC_CONTACT_EMAIL`.
   Without them, email sign-in shows as unavailable and the guest demo remains
   usable.

   Do **not** set `SOLIZAC_DB=/var/data/solizac.db` without a disk; leave it
   unset so SQLite lives in the ephemeral app directory. Render supplies
   `RENDER_EXTERNAL_URL`, so do not set `SOLIZAC_PUBLIC_URL` for the
   `onrender.com` URL.
4. Deploy and click **Try the demo — no sign-in**, or configure Brevo to test
   verified accounts. Treat every account and guest workspace as disposable and
   do not ask real users to store important work there. Move to the paid Starter
   blueprint before a real launch.

## 4. Environment variables

| Variable | Value |
| --- | --- |
| `SOLIZAC_ENV` | `production` |
| `SOLIZAC_DB` | `/var/data/solizac.db` (paid disk only) |
| `SOLIZAC_BACKUP_ENABLED` | `1` on the paid blueprint; `0` on a free preview |
| `SOLIZAC_BACKUP_DIR` | `/var/data/backups` (paid disk only) |
| `SOLIZAC_BACKUP_KEEP` | `7` |
| `SOLIZAC_BACKUP_HOURS` | `24` |
| `SOLIZAC_SEED_DEMO` | `0` |
| `SOLIZAC_DEMO_MODE` | `0` |
| `SOLIZAC_DEV_LOGIN` | `0` |
| `SOLIZAC_DEMO_ACCESS` | `0` on durable launch; `1` only on a free preview with `SOLIZAC_PROVIDER=demo` (guest access closes automatically for hosted providers) |
| `SOLIZAC_EMAIL_PROVIDER` | `auto`, `brevo` or `smtp`; `auto` prefers Brevo when configured |
| `SOLIZAC_BREVO_API_KEY` | Brevo API key (secret; Brevo path) |
| `SOLIZAC_EMAIL_FROM` | verified sender address (Brevo or SMTP) |
| `SOLIZAC_CONTACT_EMAIL` | monitored privacy/support mailbox shown on `/privacy` and `/terms`; defaults to the sender |
| `SOLIZAC_SMTP_HOST` | e.g. `smtp.gmail.com` (SMTP path only) |
| `SOLIZAC_SMTP_PORT` | `587` for STARTTLS, `465` for SSL |
| `SOLIZAC_SMTP_STARTTLS` | `1` when the port is `587` |
| `SOLIZAC_SMTP_SSL` | `1` when the port is `465` |
| `SOLIZAC_SMTP_USER` | full mailbox address |
| `SOLIZAC_SMTP_PASSWORD` | provider's app password |
| `SOLIZAC_SMTP_FROM` | legacy alias for `SOLIZAC_EMAIL_FROM` |
| `SOLIZAC_EMAIL_TIMEOUT` | `20` seconds per delivery request (or legacy `SOLIZAC_SMTP_TIMEOUT`) |
| `SOLIZAC_OPERATOR_TOKEN` | long random secret enabling `/api/operator/teacher`; leave unset to keep it 404 |
| `SOLIZAC_PROVIDER` | `gemini` or `demo` |
| `SOLIZAC_GEMINI_API_KEY` | required for `gemini`; paid tier recommended for 24/7 |
| `SOLIZAC_GEMINI_API_KEYS` | optional failover keys from separate projects |
| `SOLIZAC_GEMINI_MODEL` | primary teacher model; keep the default unless a model id is retired |
| `SOLIZAC_GEMINI_MODELS` | ordered fallback models for the multi-model teacher |
| `SOLIZAC_GEMINI_TIMEOUT` | `30` seconds per attempt |
| `SOLIZAC_GEMINI_BUDGET` | `45` seconds total before local fallback |
| `GOOGLE_CLIENT_ID` | optional; only for Google sign-in |
| `GOOGLE_CLIENT_SECRET` | optional; only for Google sign-in |

A free Gemini key cannot keep a public workspace online 24/7: quotas are small
and shared by every key in the same Google project. Enable billing, set a budget
alert, use a stable model id, and add an external monitor on `/api/health` (or
`/api/ready` if it can only inspect the HTTP status). `/api/health` stays HTTP
200 while the process is alive; `status: degraded` in its body means the hosted
teacher is not serving and replies are coming from the local composer.
`/api/ready` returns 503 for that same condition, but keep Render's own health
check on `/api/health` so an upstream outage does not restart the service.
The browser only ever sees **Solizac Teacher**; vendor, model and key details
stay server-side. See **Keeping Gemini online** in
`prototype/README.md` for the model-chain and key-rotation details, and
**Teacher, branding and legal pages** for the operator diagnostics route.

Brevo's free plan allows 300 emails/day (campaigns and transactional combined),
adds Brevo branding to emails, and needs a verified sender; use a paid Brevo
plan when real sign-up volume or branded mail matters. For Gmail SMTP on Render
you need a paid instance because free services cannot reach ports `465`/`587`.

`SOLIZAC_OTP_TTL`, `SOLIZAC_OTP_RESEND` and `SOLIZAC_OTP_ATTEMPTS` can stay at
their defaults (10 minutes, 45 seconds, 5 tries). Production always disables
`SOLIZAC_OTP_DEBUG`, so a code is never returned in the API response there.

With `SOLIZAC_BACKUP_ENABLED=1`, the app writes a verified SQLite snapshot at
startup and every 24 hours, keeping seven copies in `/var/data/backups`. That is
backup against a bad write, not against losing the disk: copy the newest
snapshot off Render on a schedule. To check or restore manually from the Render
shell:

```bash
python scripts/backup_db.py --verify /var/data/backups/solizac-backup-....db
# Stop the web service first, then:
python scripts/backup_db.py --restore /var/data/backups/solizac-backup-....db
```

A restore first copies the current database to `solizac.db.before-restore`.

Do **not** set `SOLIZAC_PUBLIC_URL` while using the `onrender.com` address.
Render sets `RENDER_EXTERNAL_URL`; the app uses it for redirects. Set
`SOLIZAC_PUBLIC_URL=https://your-domain.com` only after the custom domain is
attached and DNS is live.

### Run the read-only preflight

Before inviting anyone, run this with the target environment variables loaded
locally or from the Render Shell:

```bash
python scripts/preflight.py
python scripts/preflight.py --json
```

It checks the production environment, HTTPS origin and secure cookie, SQLite
writability/quick_check, disk/backup paths, email transport configuration,
teacher credentials, optional Google pairing and operator-token strength. It
never sends email or AI requests, never writes to the database and never prints
secret values. Exit code `0` means no blocking failures; warnings highlight
free-preview tradeoffs or optional hardening.

For ongoing monitoring, incident triage, secret rotation and backup/restore
drills, use [`OPERATIONS.md`](OPERATIONS.md) and
`scripts/check_health.py`.

## 5. Verify after deploy

1. Open `https://<service>.onrender.com`.
2. The sign-in card asks for an email. Enter one you can open.
3. The card says a code was sent and masks the address. Check the inbox and
   spam folder. Brevo free-plan emails may carry Brevo branding.
4. Enter the six-digit code. A new address asks for the display name; a
   returning address signs straight in.
5. The workspace should greet you by that name, for example **“Hi Solomon,”**,
   with no Joan inbox, demo scenarios or seeded notes.
6. Open **Trust Center → Access**. The microphone card should say `Ask when
   used` or `Allowed`; on HTTPS, **Allow microphone** should trigger the browser
   prompt.
7. Send a chat message. With a Gemini key, the multi-model teacher answers when
   reachable; if every model and key is cooling down, the deterministic composer
   takes over and `/api/health` reports `degraded`. Without a key, the demo engine
   answers. The reply header should say **Solizac Teacher**, never a model or
   vendor name.
8. Open `/privacy` and `/terms`. Both should show EN/FR tabs, the configured
   contact address, Render and Google named as subprocessors (Brevo as well when
   its email API is configured), and the developer credit. Confirm the sign-in
   card and sidebar link to them.
9. With `SOLIZAC_OPERATOR_TOKEN` set, call the diagnostics route from a trusted
   shell; without the header it must return 404:
   `curl -H "X-Solizac-Operator: $TOKEN" https://<service>.onrender.com/api/operator/teacher`
10. Run `python scripts/preflight.py` inside the Render Shell and fix any FAIL
    rows. On the free preview, persistence/backup/SMTP/demo-access warnings are
    expected.
11. Sign out. `/api/bootstrap` returns 401 and the sign-in card returns.
12. Sign in again with the same address and confirm the chat history is intact
    (paid disk only; free previews reset on sleep/redeploy).
13. Open **Trust Center → Account** and download the JSON export. Confirm it
    contains your workspace and no session-token or verification-code hashes.
14. If you created a throwaway account, delete it there. The app signs out at
    once and the address can register cleanly again. Do not delete your only
    real account while testing.

To test the whole flow locally before email credentials exist, run in
development mode. The server prints the code and shows a **Local test code**
line on the card. Production never does this.

On the free preview, steps 2–4 are replaced by clicking **Try the demo — no
sign-in**: the guest workspace opens with fictional seeded data and needs no
email, Brevo account or Gemini key. The remaining checks (teacher label,
Privacy/Terms links, health, mobile layout, language switching) still apply.

## 6. Optional: Google OAuth

> If you don't know the final Render URL yet, deploy first. Add the Google
> client after the URL is known; the email button works without it.

1. Open <https://console.cloud.google.com/> and create or select a project.
2. Go to **APIs & Services → OAuth consent screen**.
   - User type: **External**.
   - App name: `Solizac AI`; add your support email and developer contact.
   - Scopes: `openid`, `email`, `profile`.
   - While the app is in **Testing**, add your Google account under **Test
     users**. A public launch should complete Google verification.
3. Go to **APIs & Services → Credentials → Create credentials → OAuth client
   ID** and choose **Web application**.
4. Add the Render origin and redirect URI:
   - Authorized JavaScript origin: `https://<service>.onrender.com`
   - Authorized redirect URI:
     `https://<service>.onrender.com/auth/google/callback`
5. Copy the client ID and secret into Render's `GOOGLE_CLIENT_ID` and
   `GOOGLE_CLIENT_SECRET`, then redeploy.
6. A Google address that already has an email-code account links to that same
   workspace; it does not create a duplicate.

If you deploy on the custom domain later, add both the origin and redirect URI
for that domain as well.

## 7. Common failures

- **No email arrives** — confirm sign-in reports email configured in
  `/api/health` (`auth.email_code: true`). For Brevo, confirm the sender address
  is verified, the API key is active, and the free daily limit (300/day) has not
  been reached. For SMTP, confirm all `SOLIZAC_SMTP_*` values are set and the
  port/TLS pair is right (`587` + STARTTLS, or `465` + SSL), and that the
  password is an app password. Check spam and the Render logs.
- **No “Try the demo” button on the free preview** — confirm
  `SOLIZAC_PROVIDER=demo` and `SOLIZAC_DEMO_ACCESS=1`, and check that
  `/api/health` shows `auth.demo_access: true`. The flag is intentionally
  ignored when `SOLIZAC_PROVIDER` is `gemini` or another hosted provider, and
  `preflight.py` reports a FAIL if the two settings disagree.
- **`Email verification is not configured`** — neither transport is complete.
  Set `SOLIZAC_BREVO_API_KEY` with `SOLIZAC_EMAIL_FROM` (or `SOLIZAC_SMTP_FROM`)
  for Brevo, or `SOLIZAC_SMTP_HOST` with `SOLIZAC_EMAIL_FROM` /
  `SOLIZAC_SMTP_FROM` for SMTP, then redeploy.
- **`I couldn't send the email`** — the provider rejected the request or the
  connection failed. The Render log shows the transport reason without secrets.
  For Gmail check 2-Step Verification and the app password; for Brevo check the
  sender verification and API key.
- **SMTP times out on a free Render service** — free services block ports
  `465` and `587`. Use Brevo's HTTPS API (`SOLIZAC_EMAIL_PROVIDER=brevo`) or
  upgrade the Render instance.
- **`Wait N seconds`** — the per-address resend cooldown is active. Wait, then
  request another code.
- **`That code expired`** or **`Too many tries`** — request a fresh code. Old
  codes are consumed after five wrong guesses.
- **`redirect_uri_mismatch`** — the Google redirect URI must match
  `PUBLIC_URL + /auth/google/callback` exactly, including `https`.
- **`auth_error=google_state`** — the OAuth state expired or was already used.
  Start again; states are single-use.
- **The microphone says `Needs HTTPS`** — you are on a plain-HTTP origin. Use
  the Render URL, not a LAN IP. `localhost` is the only non-HTTPS exception.
- **Accounts vanish after a deploy** — the disk is missing or `SOLIZAC_DB` is
  not under `/var/data`, or you are on the free preview (expected: its disk is
  ephemeral).
- **`/docs` returns 404** — expected in production.

## 8. Custom domain later

1. Add the domain in Render → Settings → Custom Domains.
2. Create the DNS records Render shows.
3. Wait for the certificate to be issued.
4. Set `SOLIZAC_PUBLIC_URL=https://your-domain.com`.
5. Add the custom-domain origin and redirect URI to the Google OAuth client, if
   Google is enabled.
6. Redeploy and repeat the verification steps.
