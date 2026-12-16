# Operations runbook

Updated 15 December 2026. This is the day-2 guide for running Solizac on
Render: health monitoring, incident triage, secret rotation, backups and
restores. Copy-paste launch steps are in
[`DEPLOY_RENDER.md`](DEPLOY_RENDER.md), and open launch gaps are tracked in
[`STATUS.md`](STATUS.md).

Never paste secret values into chat, issues, logs or this repository. Keep
`SOLIZAC_BREVO_API_KEY`, `SOLIZAC_SMTP_PASSWORD`, `GOOGLE_CLIENT_SECRET`,
`SOLIZAC_GEMINI_API_KEY` / `SOLIZAC_GEMINI_API_KEYS`,
`SOLIZAC_OPERATOR_TOKEN` and any storage credentials in Render's environment
variables (or a password manager) only.

## 1. Service shape and expectations

- **Paid launch shape:** Render Starter web service + 1 GB persistent disk at
  `/var/data`, SQLite at `/var/data/solizac.db`, verified snapshots in
  `/var/data/backups` (startup and every 24h, keep 7 by default).
- **Free preview shape:** Render free web service from `render.free.yaml`, no
  disk, `SOLIZAC_PROVIDER=demo`, `SOLIZAC_DEMO_ACCESS=1`,
  `SOLIZAC_BACKUP_ENABLED=0`, no `SOLIZAC_DB` override. The preview works with
  no environment values: **Try the demo — no sign-in** opens a disposable guest
  workspace seeded with fictional data. Add Brevo HTTPS email only if you also
  want to test verified accounts. Guest workspaces, accounts, chats and backups
  are lost on sleep/restart/redeploy; treat everything as disposable.
- **Health endpoint:** `GET /api/health` is public and always returns HTTP 200
  while the process is up. Inspect the JSON body: `"status": "ok"` is healthy;
  `"status": "degraded"` means a hosted teacher was configured but is not
  serving (or every key is cooling down) and replies may come from the local
  composer. The top-level `ready` field mirrors the same decision. Vendor,
  model ids and key health are not exposed.
- **Readiness endpoint:** `GET /api/ready` is the status-only monitor: it
  returns HTTP 200 when the configured service is ready, and HTTP 503 when a
  hosted teacher has fallen back to the demo engine. Keep Render's own health
  check on `/api/health`; pointing Render at `/api/ready` would restart a
  healthy process in a loop during an upstream provider outage.
- **Operator diagnostics:** `GET /api/operator/teacher` returns 404 unless
  `SOLIZAC_OPERATOR_TOKEN` is set and the request sends
  `X-Solizac-Operator: <token>`. Use it only from a trusted shell; never embed
  the token in browser code or share the raw response publicly.
- **Email delivery:** Brevo HTTPS API is the free-tier path. SMTP (ports
  `465`/`587`) only works on a paid Render instance; port `25` is always
  blocked by Render. Missing credentials fail closed.

## 2. Monitoring and alerts

### External uptime monitor

Point any HTTP monitor (for example a free uptime monitor with keyword checks)
at:

```text
https://<service>.onrender.com/api/health
```

If the monitor can only check the HTTP status code, point it at:

```text
https://<service>.onrender.com/api/ready
```

Configure two alerts:

1. **Availability:** alert when the request fails, times out, or returns
   non-200.
2. **Degraded teacher:** on `/api/health`, alert when the HTTP 200 body
   contains `"status": "degraded"` (or does not contain `"status": "ok"`);
   `/api/ready` returns 503 for the same condition.

A periodic monitor also reduces Render free-tier sleep, but it does not make
free storage durable. Set the monitor timeout high enough for free-tier cold
starts (for example 60 seconds), and send alerts to a mailbox you actually read.

### Command-line check

The helper script uses only the public endpoint and returns useful exit codes
for cron jobs or scripts:

```bash
python scripts/check_health.py https://<service>.onrender.com
python scripts/check_health.py https://<service>.onrender.com --require-email
python scripts/check_health.py https://<service>.onrender.com --require-teacher --timeout 60
python scripts/check_health.py https://<service>.onrender.com --json
```

Exit codes: `0` healthy, `1` degraded or a required check failed, `2` network
or invalid-response error. `--require-email` fails if Brevo/SMTP is not
configured (leave it off for a guest-only demo preview); `--require-teacher`
fails if the app is serving the demo engine instead of the hosted teacher. The
health payload's `auth.demo_access` and the healthy summary both show when the
no-signup preview demo is enabled.

### Configuration and logs

- From the Render Shell, run `python scripts/preflight.py` after every deploy
  or environment change. It never prints secrets; exit code 0 means no FAIL
  rows. Warnings on a free preview are expected.
- Render logs are the server log. Email delivery failures log the transport
  name and error class/reason (for example `Verification email delivery via
  brevo failed: Brevo transactional email returned HTTP 401`) without codes or
  keys. Client responses stay generic.
- Set Render/provider budget alerts before enabling paid Gemini billing.

## 3. Incident triage

### A. `/api/health` reports `degraded`

1. Check the public payload:
   ```bash
   python scripts/check_health.py https://<service>.onrender.com --json
   ```
2. If `SOLIZAC_OPERATOR_TOKEN` is set, inspect the operator view from a trusted
   shell:
   ```bash
   curl -H "X-Solizac-Operator: $SOLIZAC_OPERATOR_TOKEN" \
     https://<service>.onrender.com/api/operator/teacher
   ```
   Look at key-pool availability, cooldowns, last error class and model ids.
   Remember that `SOLIZAC_OPERATOR_TOKEN` is a secret; do not paste the raw
   output into public channels.
3. Common causes and fixes:
   - **Quota exhausted / all keys cooling down:** wait for the cooldown or add
     a key from a separate Google project to `SOLIZAC_GEMINI_API_KEYS`, then
     restart/redeploy. Free-tier keys share quota per project and cannot
     guarantee 24/7 service.
   - **Invalid or revoked key:** replace `SOLIZAC_GEMINI_API_KEY` (or the entry
     in `SOLIZAC_GEMINI_API_KEYS`) in Render and redeploy.
   - **Retired model id:** update `SOLIZAC_GEMINI_MODEL` and/or
     `SOLIZAC_GEMINI_MODELS` in Render and redeploy. The defaults already use
     `gemini-3.8-flash` with `gemini-3.6-flash` and `gemini-flash-latest`
     fallbacks.
   - **Billing/account issue:** check Google AI Studio / Cloud billing and
     quotas.
   - **Unexpected provider outage:** the deterministic local composer keeps
     basic chat working while the health badge shows degraded. Monitor until
     the hosted teacher returns.
4. If `SOLIZAC_PROVIDER=demo` intentionally, `degraded` is not expected; check
   that a hosted provider was not accidentally configured.

### B. Sign-in email does not arrive

1. Confirm `/api/health` shows `auth.email_code: true`.
2. Open the sign-in card and confirm it says the code was sent; check spam and
   promotions folders.
3. In Render logs, look for `Verification email delivery via ... failed`.
4. **Brevo path:**
   - Confirm `SOLIZAC_EMAIL_PROVIDER` is `auto` or `brevo`.
   - Confirm `SOLIZAC_BREVO_API_KEY` is active and copied whole.
   - Confirm `SOLIZAC_EMAIL_FROM` is a sender verified in Brevo.
   - Check the free-plan limit (300 emails/day, marketing + transactional
     combined) and whether Brevo is still reviewing a new account.
   - Confirm `SOLIZAC_CONTACT_EMAIL` is monitored and appears on `/privacy`.
5. **SMTP path:**
   - On Render, confirm the instance is paid; free services cannot reach ports
     `465` or `587`.
   - Pair the port and TLS mode correctly: `465` needs
     `SOLIZAC_SMTP_SSL=1` and `SOLIZAC_SMTP_STARTTLS=0`; `587` needs
     `SOLIZAC_SMTP_STARTTLS=1` and `SOLIZAC_SMTP_SSL=0`. Never enable both.
   - Recheck `SOLIZAC_SMTP_HOST`, `SOLIZAC_SMTP_USER`,
     `SOLIZAC_SMTP_PASSWORD` (app password, not mailbox password) and
     `SOLIZAC_EMAIL_FROM` / `SOLIZAC_SMTP_FROM`.
6. After fixing, request a new code (old codes expire in 10 minutes and wrong
   attempts consume them). Run `python scripts/preflight.py` to catch config
   mistakes.

### C. App will not start, returns 5xx, or restarts repeatedly

1. Check Render Events and Logs for build failures, crash traces, port binding
   errors or disk-full messages.
2. Confirm the service uses build `pip install -r requirements-web.txt` and
   start `uvicorn prototype.app:app --host 0.0.0.0 --port $PORT`.
3. If a recent deploy caused the failure, roll back to the last known-good
   deploy/commit in Render, or revert the bad commit and push. Re-run tests and
   `python scripts/preflight.py` before redeploying.
4. If the disk is full, remove stale attachments/backups only after taking a
   verified copy; upgrade disk size if needed. On free previews, expect data
   loss and recreate the service instead of repairing ephemeral files.
5. If `SOLIZAC_DB` points to `/var/data/...` on a free service without a disk,
   fix either the plan/disk or the variable. Never point paid data at a path
   that is not under the mounted disk.

### D. Suspected data loss or database corruption

1. Stop the web service before touching the live database file.
2. List snapshots and verify the newest candidate **before** restoring:
   ```bash
   python scripts/backup_db.py --verify /var/data/backups/solizac-backup-....db
   ```
3. Restore the verified snapshot from the Render Shell:
   ```bash
   python scripts/backup_db.py --restore /var/data/backups/solizac-backup-....db
   ```
   The restore copies the current database to `solizac.db.before-restore`
   first. Start the service and check `/api/health` plus a test sign-in.
4. If the Render disk itself is lost, restore the newest off-instance copy to a
   new disk. Same-disk snapshots do not survive disk loss; see section 5.
5. If a snapshot predates an account deletion, do not restore just to recover
   that account; if a full restore is unavoidable, honor pending deletion
   requests promptly per the Privacy Policy.

### E. Account/security or data-subject request

1. Use the signed-in **Trust Center → Account** export and typed-confirmation
   deletion flow where possible; deletions revoke sessions and remove owned
   rows in one transaction.
2. Verify support/privacy requests through the monitored
   `SOLIZAC_CONTACT_EMAIL` mailbox. Never reveal another account's data,
   workspace ids or diagnostic details.
3. If a secret is suspected leaked, rotate it immediately using section 4,
   review Render logs and provider usage, and do not copy the leaked value into
   tickets or commits.

## 4. Secret rotation runbook

Rotate on schedule and immediately after any suspected exposure. Prefer creating
the new credential before revoking the old one so there is a short overlap.
Changing Render environment variables triggers a restart/redeploy.

### Gemini API key (`SOLIZAC_GEMINI_API_KEY`, `SOLIZAC_GEMINI_API_KEYS`)

1. Create a new key in Google AI Studio / Google Cloud in the same or a
   separate project. For failover pools, a separate project adds quota.
2. In Render → Environment, replace the old value (or update the
   comma-separated pool to include the new key first).
3. Redeploy/restart. Verify `python scripts/preflight.py`, `/api/health`, and
   an actual chat reply. If configured, check `/api/operator/teacher`.
4. Revoke the old key in Google. Confirm health remains `ok`.
5. Keep local development keys separate from production.

### Brevo API key (`SOLIZAC_BREVO_API_KEY`)

1. In Brevo, create a new transactional API key and copy it.
2. Update `SOLIZAC_BREVO_API_KEY` in Render and redeploy.
3. Request a fresh sign-in code to your own mailbox and confirm delivery.
   Check `/api/health` for `auth.email_code: true` and Render logs for delivery
   errors.
4. Delete/deactivate the old Brevo API key.
5. Confirm the verified sender in `SOLIZAC_EMAIL_FROM` is still active.

### SMTP app password (`SOLIZAC_SMTP_PASSWORD`)

1. Create a new app password with the mail provider (for Gmail: Account →
   Security → 2-Step Verification → App passwords). Do not use the account
   password.
2. Update `SOLIZAC_SMTP_PASSWORD` in Render and redeploy.
3. Send a test sign-in code, then revoke the old app password.
4. Recheck the port/TLS pairing if delivery fails (`465` + SSL or `587` +
   STARTTLS).

### Google OAuth client secret (`GOOGLE_CLIENT_SECRET`)

Only applies if Google sign-in is enabled.

1. In Google Cloud Console → Credentials, rotate/add a client secret for the
   OAuth web client; copy the new secret.
2. Update `GOOGLE_CLIENT_SECRET` in Render and redeploy. Keep the same client
   id and redirect URI `https://<service>.onrender.com/auth/google/callback`
   (plus custom-domain URI if attached).
3. Test **Continue with Google**, then delete the old secret in Google Cloud.

### Operator token (`SOLIZAC_OPERATOR_TOKEN`)

1. Generate a strong random value locally:
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
2. Update `SOLIZAC_OPERATOR_TOKEN` in Render and redeploy. The old token stops
   working immediately.
3. Verify the route still returns 404 without the header and works with the new
   header from a trusted shell. Store the token in a password manager, never in
   browser code. To disable diagnostics entirely, remove the variable.

### Contact email (`SOLIZAC_CONTACT_EMAIL`)

1. Set the new monitored mailbox in Render and redeploy.
2. Open `/privacy` and `/terms` and confirm the new address appears in both
   English and French sections. Update the support mailbox autoresponder or
   forwarding as needed.

## 5. Backups, off-instance copies and restore drills

- **On Render (paid disk):** SQLite snapshots are written to
  `/var/data/backups` at startup and every 24 hours. Each snapshot is verified
  before being kept; old copies are pruned to `SOLIZAC_BACKUP_KEEP` (default 7).
- **Manual snapshot:** `python scripts/backup_db.py --out-dir /var/data/backups
  --keep 14` (from the Render Shell) or locally against a development DB.
- **Off-instance copy:** at least weekly, copy the newest verified backup to
  storage outside Render (for example an object-storage bucket reachable with a
  scoped CLI user, or an encrypted backup on a machine you control). Keep those
  storage credentials out of this repository. The copy is what survives losing
  the Render disk.
- **Restore drill (without touching production):** on a laptop, copy a backup
  to a temporary folder and verify it:
  ```bash
  python scripts/backup_db.py --verify /path/to/solizac-backup-....db
  ```
  To rehearse an actual restore, point `--db` at a throwaway path:
  ```bash
  python scripts/backup_db.py --db /tmp/restore-test.db \
    --restore /path/to/solizac-backup-....db
  ```
  Never run a restore against the live Render database while the service is
  running.
- **Retention caveat:** deleting an account removes it from the live database,
  but an older backup may still contain it until it ages out. Do not restore a
  backup to bring back a deleted account.

## 6. Deploy, maintenance and upgrade checklist

### Routine deploy

1. Run tests locally or wait for GitHub Actions on the push:
   `python -m unittest discover -s prototype/tests`
2. Render auto-deploys `master`/`main` (or trigger a manual deploy).
3. Open `/api/health`, run `python scripts/preflight.py` in Render Shell, and
   smoke-test sign-in if auth/email code changed.
4. Watch Render logs for the first few minutes after deploy.

### Free preview → paid durable launch

1. Upgrade the Render service to Starter and attach a 1 GB disk at `/var/data`
   (or apply `render.yaml` directly as a Blueprint).
2. Set `SOLIZAC_DB=/var/data/solizac.db`,
   `SOLIZAC_BACKUP_ENABLED=1`,
   `SOLIZAC_BACKUP_DIR=/var/data/backups`,
   `SOLIZAC_BACKUP_KEEP=7`, `SOLIZAC_BACKUP_HOURS=24`.
3. Decide email transport: keep Brevo HTTPS (works on any plan) or switch to
   Gmail/SMTP app password on the paid instance. Do not configure both unless
   you intend `auto` preference for Brevo.
4. Add a paid Gemini key/budget alert if 24/7 hosted replies matter, set
   `SOLIZAC_DEMO_ACCESS=0` (verify guest sign-in is gone), configure an external
   monitor, set `SOLIZAC_CONTACT_EMAIL`, optionally set
   `SOLIZAC_OPERATOR_TOKEN`, and rehearse a backup restore.
5. Repeat the verification checklist in
   [`DEPLOY_RENDER.md`](DEPLOY_RENDER.md) and `scripts/preflight.py` before
   inviting real users.

### Custom domain

1. Attach the domain in Render and wait for DNS/certificate issuance.
2. Set `SOLIZAC_PUBLIC_URL=https://your-domain.com` only after DNS is live.
3. Update Google OAuth origins/redirect URIs if Google sign-in is enabled.
4. Redeploy and verify HTTPS sign-in, cookies and `/privacy` / `/terms`.

## 7. Quick reference commands

```bash
# Configuration preflight (never prints secrets)
python scripts/preflight.py

# Public health check (exit 0 healthy, 1 degraded, 2 network/parse error)
python scripts/check_health.py https://<service>.onrender.com --require-email --require-teacher

# Verify / restore a backup
python scripts/backup_db.py --verify /var/data/backups/solizac-backup-....db
python scripts/backup_db.py --restore /var/data/backups/solizac-backup-....db

# Operator diagnostics (trusted shell only; never in browser code)
curl -H "X-Solizac-Operator: $SOLIZAC_OPERATOR_TOKEN" \
  https://<service>.onrender.com/api/operator/teacher
```
