# Status and remaining work

Updated 17 December 2026. This is the launch view: what is shipped, what is
still missing, and what is blocked on accounts, credentials or decisions.

## Shipped

- Verified accounts: email one-time codes (HMAC-hashed, 10-minute lifetime,
  one use, resend and hourly limits), HTTP-only sessions, per-account data
  ownership, optional Google sign-in.
- Preview guest demo: with `SOLIZAC_DEMO_ACCESS=1` and
  `SOLIZAC_PROVIDER=demo`, the sign-in card offers **Try the demo — no sign-in**
  and creates a rate-limited, disposable guest workspace seeded with fictional
  sample data. No email, Brevo account or Gemini key is needed; the flag is
  ignored for hosted providers, and verified accounts still require email
  verification and stay unseeded in production.
- Consent layer, per-scope grants, revocation and audit export. Device actions
  are simulated behind the same consent checks.
- Memory, document/image/audio attachments, browser text-to-speech, and a
  voice-note / voice-call path. Uploads are streamed and size-limited, so an
  oversized or mislabelled body is rejected before it is buffered.
- Four languages (`en`, `sw`, `lg`, `fr`). French is full-stack: UI copy,
  intent matching, replies, permission text, dates, TTS, tests and docs.
- Desktop-first dashboard with a responsive off-canvas sidebar, the
  Obsidian & Ivory theme (dark by default, warm ivory light mode) and a static
  desktop layout.
- Multi-model teacher reliability layer: an ordered model chain, key pool with
  cooldowns, `Retry-After` and daily quota handling, invalid-key parking,
  jittered retries, header auth, a 45-second request budget, a concurrency cap,
  truthful audit engine labels, a degraded health state and a visible degraded
  badge.
- White-label boundary: clients receive only the public teacher view
  (`Solizac Teacher`, kind, online, cloud, fallback, `multi_model`). Vendor,
  model ids and key health stay server-side and appear only behind the
  operator-only `/api/operator/teacher` route when `SOLIZAC_OPERATOR_TOKEN` is
  set. `/api/health` returns HTTP 200 with `status: degraded` when the hosted
  teacher is not serving.
- Bilingual English/French `/privacy` and `/terms` pages naming the real
  subprocessors (Render, Google Gemini, Brevo or the configured email provider,
  Wikipedia for public facts), with a configurable contact address and links
  from the sign-in card, sidebar and Trust Center.
- Email delivery with two transports: Brevo transactional email over HTTPS
  (works on Render's free tier, where outbound SMTP ports are blocked; free
  plan: 300 emails/day with a verified sender) and SMTP with implicit TLS or
  STARTTLS as fallback. Selection is controlled by
  `SOLIZAC_EMAIL_PROVIDER=auto|brevo|smtp`; missing credentials still fail
  closed.
- Developer credit “Built by Solomon Sserugo · Uganda” on the sign-in card, in
  the sidebar and in the Trust Center.
- Deployment preflight (`scripts/preflight.py`): read-only, secret-safe checks
  for production flags, HTTPS origin, secure cookie, SQLite health/writability,
  disk/backup paths, email transport, teacher credentials, Google pairing and
  operator-token strength. Exits non-zero on launch blockers.
- Health monitor helper (`scripts/check_health.py`): checks the public
  `/api/health` JSON for `status: ok` (HTTP stays 200 when degraded), with
  optional `--require-email` / `--require-teacher` checks, `--json` output and
  exit codes for cron or external monitors.
- Operations runbook (`docs/OPERATIONS.md`): monitoring/alert setup, incident
  triage, secret rotation for Gemini/Brevo/SMTP/Google/operator credentials,
  backup/restore drills and deploy/upgrade checklists.
- GitHub Actions CI (`/.github/workflows/tests.yml`) running the full web test
  suite on pushes and pull requests.
- Automated tests, Render blueprint and deployment/privacy/demo docs.
- GitHub remote `https://github.com/Solo7373/Solizac-Ai.git` configured and
  pushed to both `master` and `main`.
- Account data export and typed-confirmation deletion, including a full
  workspace export and one-transaction erase of account-owned rows.
- Verified SQLite backups at startup and daily in production, with retention,
  manual verify/restore commands and an off-instance copy recommendation.
- Fresh-account browser acceptance pass on 14 December 2026: six-digit code
  onboarding (debug delivery), clean workspace with no seeded rows, theme
  persistence, full French flow, attachment upload and 10 MB rejection, 390px
  drawer, account export without security hashes, and returning sign-in
  without the name step.

## Not built yet

### P0 - required for the public launch

1. **Render service.** The blueprint in `render.yaml` is ready but has not been
   applied. For a durable public launch use the paid Starter plan and the 1 GB
   persistent disk at `/var/data`. For a zero-cost preview, deploy
   `render.free.yaml` (free web service, no disk, no keys required): it opens a
   disposable guest demo with fictional data. Treat guest workspaces, accounts
   and chats as temporary and sleeping as expected; add Brevo later only if you
   want to test verified email accounts on the preview.
2. **Email delivery.** No Brevo API key or SMTP credentials are configured yet.
   The code supports both paths. Free-tier launch route: create a Brevo account,
   verify a sender address, create a transactional API key, and set
   `SOLIZAC_BREVO_API_KEY`, `SOLIZAC_EMAIL_FROM` and `SOLIZAC_CONTACT_EMAIL`
   in Render. On a paid Render instance, Gmail SMTP with an app password is the
   fallback. Brevo free plan allows 300 emails/day (marketing + transactional
   combined), adds Brevo branding and may require account approval.
3. **Gemini production key and billing.** No key is configured locally. A free
   Google AI Studio key can demo the hosted teacher but cannot serve 24/7;
   enable billing, set a budget alert, and add the key in Render only.
4. **Uptime monitoring.** Add an external monitor that checks the JSON body of
   `/api/health` for `"status":"degraded"` and alerts (or run
   `scripts/check_health.py` on a schedule). The script and alert recipe are
   ready in `docs/OPERATIONS.md`; Render's own health check only keeps the
   process alive and does not tell anyone the teacher stopped serving.
5. **Off-instance backup copy.** The app snapshots the database to the same
   Render disk on paid instances. Copy the newest snapshot to separate storage
   on a schedule and rehearse a restore; same-disk copies do not survive losing
   the disk.
6. **Public contact address.** Set `SOLIZAC_CONTACT_EMAIL` to a monitored
   mailbox (or confirm the verified sender is acceptable) so the Privacy and
   Terms pages publish a real route for data requests. Set
   `SOLIZAC_OPERATOR_TOKEN` in Render for private diagnostics, and never in the
   browser.
7. **Legal review.** The pages are written to match the service, but an
   individual operator charging businesses should have the privacy policy and
   terms reviewed for Ugandan data-protection and consumer law before paid use.

### Zero-cost preview path (no upfront payment)

1. In Render choose **New → Blueprint**, connect this repository, and set the
   Blueprint Path to `render.free.yaml` (`plan: free`, no disk).
2. Deploy with no environment variables. The Blueprint starts with
   `SOLIZAC_PROVIDER=demo`, `SOLIZAC_DEMO_ACCESS=1` and
   `SOLIZAC_BACKUP_ENABLED=0`; no Brevo account, Gemini key or card is needed.
3. Open the `onrender.com` URL and click **Try the demo — no sign-in**. A
   disposable guest workspace opens with fictional sample data; sign-up and
   email delivery are not required to test chat, consent, language and mobile
   layout.
4. Run `python scripts/preflight.py` from the Render Shell. Warnings about the
   guest demo, missing email transport/contact, no persistent disk, backups off
   and the demo teacher are expected on this preview; FAIL rows are not.
5. Optional later: add Brevo values in Render → Environment to test verified
   email accounts, or add a free Google AI Studio key and switch
   `SOLIZAC_PROVIDER` to `gemini` (also set `SOLIZAC_DEMO_ACCESS=0`; guest
   access closes automatically for non-demo providers).
6. Move to the paid Starter blueprint (`render.yaml`) before inviting real users
   or storing real work, since free instances sleep and lose all data on
   restart/redeploy.

### P1 - reliability, security and scale

- Move accounts, sessions and chat tables to Postgres before running more than
  one instance. SQLite and the key cooldowns are per process.
- Add error tracking and alerting (for example Sentry or Render log alerts).
- Run a load/soak test against the deployed instance, including attachment and
  voice paths.
- Move Brevo from the free branded plan to a paid plan or a custom-domain
  sender before relying on it for public sign-up volume.
- Complete Google OAuth verification only if Google sign-in is enabled for the
  public.
- Rehearse the secret-rotation procedures in `docs/OPERATIONS.md` at least once
  before public launch (the runbook is written).
- Commercial readiness before charging businesses: pick a payment processor,
  define plan limits and usage metering, add tenant/workspace isolation for
  business accounts, and publish a data-processing addendum. The plan and open
  decisions are in `docs/COMMERCIAL.md`.

### P2 - product and R&D

- Build the provider-agnostic Solizac API (`/v1/health`, `/v1/models`,
  `/v1/generate`, `/v1/chat`) described in `docs/API_ROADMAP.md`.
- Train and serve the 30M-60M local dialogue model; the current 2.15M
  checkpoint is R&D and does not answer chat.
- Add a model card with data, limits, evaluations and failure modes.
- Build the Android device bridge behind the existing consent boundary.
- Add video analysis with its own consent and retention path.
- Add a workspace switcher for accounts with more than one workspace.
- Expand Swahili and Luganda beyond the curated command set with evaluated
  data, not machine translation alone.
- Revisit per-account appearance only as a small, accessibility-tested token
  set. Wallpapers, arbitrary accents, gradients, opacity and blur are
  deliberately excluded: they make contrast user-dependent and inflate the
  database and every backup with base64 image data.

## Blocked on you

| Item | Needed |
| --- | --- |
| Render | Create the Blueprint (paid Starter + disk) or a free preview web service |
| Email | Brevo API key + verified sender (free path) for verified accounts, or SMTP host/port/mailbox/app password on paid Render; not needed for the no-signup guest preview |
| Gemini | Paid-tier project, API key and budget alert (free key works for a demo only) |
| Monitoring | Uptime monitor endpoint and alert recipient |
| Domain | Optional custom domain and DNS access |
| Legal contact | Monitored support/privacy mailbox for `SOLIZAC_CONTACT_EMAIL` |
| Operator token | Long random `SOLIZAC_OPERATOR_TOKEN` if `/api/operator/teacher` is wanted |
| Paid use | Pricing, billing provider and business-terms decision |

## Gemini 24/7 in one paragraph

The code now fails over between keys, parks throttled or rejected keys, honours
Google's retry hints, stops a bad request after 45 seconds and reports a
degraded state instead of pretending everything is fine. That makes outages
shorter and visible, but it cannot create quota. A free-tier key is rate-limited
by project and will still return `429` under real use. Sustained 24/7 service
requires the paid Gemini tier (or Vertex AI), a stable model id, a quota
increase if traffic needs it, billing alerts, an external monitor and one Render
instance. The operator checklist and key-rotation rules live in
`prototype/README.md` under **Keeping Gemini online**.
