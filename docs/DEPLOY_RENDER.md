# Deploy Solizac AI on Render

This is the shortest safe path to a public URL with personal email-code
accounts, verified addresses, clean per-account workspaces and HTTPS microphone
access. Google sign-in is optional; email verification is the primary method.

## 1. Prerequisites

- The repository pushed to GitHub.
- A Render account and a paid web service. SQLite needs a persistent disk; the
  free tier cannot attach one, sleeps, and blocks outbound SMTP.
- An email account that can send SMTP. Gmail with an app password is the
  quickest option; a transactional email provider is better for scale.
- Optional: a Google Cloud project if you also want **Continue with Google**.

> Render blocks port `25` on every plan. Free web services also block `465` and
> `587`. The paid Starter plan in `render.yaml` can reach `465` (implicit TLS)
> and `587` (STARTTLS).

## 2. Create the SMTP credentials

### Gmail (fastest)

1. Open your Google Account → **Security**.
2. Turn on **2-Step Verification** if it is not already on.
3. Open **App passwords**, create one named `Solizac`, and copy the
   16-character value. This is not your normal account password.
4. Use these values in Render:

   | Variable | Value |
   | --- | --- |
   | `SOLIZAC_SMTP_HOST` | `smtp.gmail.com` |
   | `SOLIZAC_SMTP_PORT` | `587` |
   | `SOLIZAC_SMTP_STARTTLS` | `1` |
   | `SOLIZAC_SMTP_SSL` | `0` |
   | `SOLIZAC_SMTP_USER` | your full Gmail address |
   | `SOLIZAC_SMTP_PASSWORD` | the 16-character app password |
   | `SOLIZAC_SMTP_FROM` | the same Gmail address |

### Other providers

Use the provider's SMTP host and port. For port `465`, set
`SOLIZAC_SMTP_SSL=1`; for port `587`, set `SOLIZAC_SMTP_STARTTLS=1`. Never enable
both. Keep the sender address on a domain the provider authorises, or mail may
be rejected as spoofing.

## 3. Create the Render service

### Blueprint path (recommended)

1. In Render, choose **New → Blueprint** and connect the repository.
2. Render reads [`render.yaml`](../render.yaml):
   - build: `pip install -r requirements-web.txt`
   - start: `uvicorn prototype.app:app --host 0.0.0.0 --port $PORT`
   - health check: `/api/health`
   - disk: 1 GB at `/var/data`
   - plan: Starter (paid; required for the disk and outbound SMTP)
3. When Render prompts for secret values, enter the SMTP host, mailbox and app
   password from section 2. Leave `GOOGLE_CLIENT_ID` and
   `GOOGLE_CLIENT_SECRET` blank unless you are also enabling Google. Leave
   `SOLIZAC_GEMINI_API_KEY` blank if you want the demo engine for now.
4. Approve the plan and let the first deploy finish. Note the exact URL, for
   example `https://solizac-xxxx.onrender.com`.
5. Open the URL and send yourself a code. If the email does not arrive, check
   the [common failures](#7-common-failures) section. Google is not required.

### Manual path

Create a **Web Service** with the repository, Python runtime, the build and
start commands above, health check `/api/health`, and a 1 GB disk mounted at
`/var/data`. Add the environment variables from `render.yaml` and section 4.

## 4. Environment variables

| Variable | Value |
| --- | --- |
| `SOLIZAC_ENV` | `production` |
| `SOLIZAC_DB` | `/var/data/solizac.db` |
| `SOLIZAC_BACKUP_ENABLED` | `1` |
| `SOLIZAC_BACKUP_DIR` | `/var/data/backups` |
| `SOLIZAC_BACKUP_KEEP` | `7` |
| `SOLIZAC_BACKUP_HOURS` | `24` |
| `SOLIZAC_SEED_DEMO` | `0` |
| `SOLIZAC_DEMO_MODE` | `0` |
| `SOLIZAC_DEV_LOGIN` | `0` |
| `SOLIZAC_SMTP_HOST` | e.g. `smtp.gmail.com` |
| `SOLIZAC_SMTP_PORT` | `587` for STARTTLS, `465` for SSL |
| `SOLIZAC_SMTP_STARTTLS` | `1` when the port is `587` |
| `SOLIZAC_SMTP_SSL` | `1` when the port is `465` |
| `SOLIZAC_SMTP_USER` | the full mailbox address |
| `SOLIZAC_SMTP_PASSWORD` | the provider's app password |
| `SOLIZAC_SMTP_FROM` | sender address, usually the same mailbox |
| `SOLIZAC_CONTACT_EMAIL` | monitored privacy/support mailbox shown on `/privacy` and `/terms`; defaults to the sender |
| `SOLIZAC_OPERATOR_TOKEN` | long random secret enabling `/api/operator/teacher`; leave unset to keep it 404 |
| `SOLIZAC_PROVIDER` | `gemini` or `demo` |
| `SOLIZAC_GEMINI_API_KEY` | required for `gemini`; paid tier recommended |
| `SOLIZAC_GEMINI_API_KEYS` | optional failover keys from separate projects |
| `SOLIZAC_GEMINI_MODEL` | primary teacher model; keep the default unless a model id is retired |
| `SOLIZAC_GEMINI_MODELS` | ordered fallback models for the multi-model teacher |
| `SOLIZAC_GEMINI_TIMEOUT` | `30` seconds per attempt |
| `SOLIZAC_GEMINI_BUDGET` | `45` seconds total before local fallback |
| `GOOGLE_CLIENT_ID` | optional; only for Google sign-in |
| `GOOGLE_CLIENT_SECRET` | optional; only for Google sign-in |

A free Gemini key cannot keep a public workspace online 24/7: quotas are small
and shared by every key in the same Google project. Enable billing, set a budget
alert, use a stable model id, and add an external monitor on `/api/health`.
`status: degraded` means the hosted teacher is not serving and replies are coming
from the local composer. The browser only ever sees **Solizac Teacher**; vendor,
model and key details stay server-side. See **Keeping Gemini online** in
`prototype/README.md` for the model-chain and key-rotation details, and
**Teacher, branding and legal pages** for the operator diagnostics route.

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

## 5. Verify after deploy

1. Open `https://<service>.onrender.com`.
2. The sign-in card asks for an email. Enter one you can open.
3. The card says a code was sent and masks the address. Check the inbox and
   spam folder.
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
   contact address, Render and Google named as subprocessors, and the developer
   credit. Confirm the sign-in card and sidebar link to them.
9. With `SOLIZAC_OPERATOR_TOKEN` set, call the diagnostics route from a trusted
   shell; without the header it must return 404:
   `curl -H "X-Solizac-Operator: $TOKEN" https://<service>.onrender.com/api/operator/teacher`
10. Sign out. `/api/bootstrap` returns 401 and the sign-in card returns.
11. Sign in again with the same address and confirm the chat history is intact.
12. Open **Trust Center → Account** and download the JSON export. Confirm it
    contains your workspace and no session-token or verification-code hashes.
13. If you created a throwaway account, delete it there. The app signs out at
    once and the address can register cleanly again. Do not delete your only
    real account while testing.

To test the whole flow locally before SMTP exists, run in development mode.
The server prints the code and shows a **Local test code** line on the card.
Production never does this.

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

- **No email arrives** — confirm all `SOLIZAC_SMTP_*` values are set, the
  port/TLS pair is right (`587` + STARTTLS, or `465` + SSL), and the password is
  an app password, not the mailbox password. Check spam and the Render logs.
- **`Email verification is not configured`** — `SOLIZAC_SMTP_HOST` or
  `SOLIZAC_SMTP_FROM` is missing. Set both and redeploy.
- **`I couldn't send the email`** — the SMTP login or connection failed. The
  Render log shows the provider error. Gmail needs 2-Step Verification and an
  app password.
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
  not under `/var/data`.
- **`/docs` returns 404** — expected in production.

## 8. Custom domain later

1. Add the domain in Render → Settings → Custom Domains.
2. Create the DNS records Render shows.
3. Wait for the certificate to be issued.
4. Set `SOLIZAC_PUBLIC_URL=https://your-domain.com`.
5. Add the custom-domain origin and redirect URI to the Google OAuth client, if
   Google is enabled.
6. Redeploy and repeat the verification steps.
