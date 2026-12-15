# Commercial readiness plan

Updated 15 December 2026. Solizac is free to use today. This document is the
path to charging businesses without breaking the privacy, consent and
white-label rules already shipped.

It is a plan, not a public offer. No price here is active until checkout,
terms and a payment processor exist.

## What is already usable for business

- Verified email accounts and per-account workspaces, with no seeded demo data
  in production.
- Explicit, scoped consent for workspace actions and for cloud attachment
  analysis, plus a metadata-only audit trail.
- Account export and typed-confirmation deletion.
- A white-label teacher surface: clients see **Solizac Teacher**, never the
  upstream vendor, model id or key health.
- Degraded health reported truthfully in `/api/health` instead of a false green.
- Bilingual English/French privacy and terms pages naming the real
  subprocessors.
- Daily verified SQLite snapshots on the Render disk.

## What must be true before charging

### 1. Billing and plans

| Item | Decision needed |
| --- | --- |
| Payment processor | Flutterwave (Africa-friendly), Paystack, Stripe or Paddle |
| Billing model | Flat monthly seat, usage-based, or a hybrid with a message quota |
| Currency | USD for international card billing; UGX only if a local processor supports it cleanly |
| Tax | Confirm how VAT and withholding apply to a Uganda-based sole operator selling abroad |
| Refunds | 7-day first-payment refund is simple and reduces support disputes |
| Dunning | Grace period, then read-only access; never delete content for non-payment without notice |

Recommended first shape: a free tier with a daily message cap and small
attachments, and one paid "Business" seat with a monthly message allowance and a
named contact. Keep the number of plans small until usage data exists.

### 2. Metering

The app needs a per-account usage ledger before usage-based pricing:

- Messages sent per day and per billing month.
- Input and output tokens where the provider returns them.
- Attachment analyses, split by document, image and audio.
- Storage held and backup size.
- Failed/fallback requests, so a customer is not charged for a degraded reply.

Add a `usage_events` table keyed by account, workspace, kind, quantity and
timestamp. Aggregate on read; do not mutate billing history. A monthly rollup
per account should be exportable, and the Trust Center should show the current
period's usage to the account owner.

### 3. Tenant isolation

Today one account owns its workspaces and every row is scoped to the account.
For business use:

- Add an organisation/tenant table with owner, admin and member roles.
- Scope workspaces, invites, billing and usage to the tenant, not only the
  personal account.
- Keep the existing per-account boundary underneath; a tenant is an additional
  check, never a replacement.
- Decide whether a member can take data when leaving a tenant. Default: tenant
  owners control workspace data, and the leaver keeps only their personal
  account.
- Add an admin audit view, but keep message content out of it unless the tenant
  explicitly enables content access for named roles.
- Move to PostgreSQL before running more than one web instance; SQLite and key
  cooldowns are per process.

### 4. API access

A paid API is a separate product from the browser app. Keep the same
white-label boundary:

- `POST /v1/chat` with an API key, returns a reply and usage.
- `GET /v1/health` returns the public teacher view only.
- `GET /v1/usage` returns the current period for the calling key.
- Keys are shown once, stored hashed, scoped to one tenant, and revocable.
- Per-key rate limits and monthly quotas are enforced server-side.
- Never expose `describe()`, model ids, provider errors or key-pool state.
- Publish an OpenAPI schema and a short quickstart in English and French.

Do not ship API keys before usage metering, revocation and a support path exist.
The roadmap sketch is in [`API_ROADMAP.md`](API_ROADMAP.md).

### 5. Business terms and data protection

- Add a data-processing addendum covering Render, the AI subprocessor and the
  email provider, with breach-notification and deletion timelines.
- Offer a tenant-level export and deletion path, not only a personal one.
- State retention for backups, audit data and attachments per plan.
- Confirm whether business customers need data residency; if yes, that is a
  hosting decision, not a copy change.
- Keep the current rule: no customer content is used to train Solizac's own
  models, and no advertising use.
- Have the Privacy Policy and Terms reviewed for Uganda's Data Protection and
  Privacy Act and for the consumer law of the main markets served.

### 6. Operations

- Uptime monitor on `/api/health` that alerts on `status: degraded` (setup and
  `scripts/check_health.py` are in [`OPERATIONS.md`](OPERATIONS.md)).
- Budget alerts on the AI provider and Render.
- Error tracking with account identifiers redacted.
- A support mailbox with a published response target (for example two business
  days).
- A secret-rotation runbook for the AI key, Brevo API key / SMTP password and
  operator token.
- An off-instance backup copy and a rehearsed restore.

## Suggested sequence

1. Finish the launch blockers in [`STATUS.md`](STATUS.md): Render, Brevo
   sender/API key (or SMTP on paid hosting), paid AI key, monitor,
   off-instance backup and legal contact.
2. Run a private beta with a handful of known businesses on the free tier.
   Measure messages, attachments, failures and support load.
3. Add the usage ledger and show it in the Trust Center. No billing yet.
4. Add tenants and roles, then PostgreSQL.
5. Add the payment processor behind a feature flag, with one paid plan and a
   seven-day refund window.
6. Publish the API only after the browser product has stable usage data.

## Open decisions

- Payment processor and currency.
- One paid plan versus a small tier ladder.
- Message and attachment allowances, and whether unused messages roll over.
- Whether tenants can buy multiple seats and who owns the data.
- Whether API access is a separate plan or an add-on.
- Whether a custom domain and branded emails are part of the paid offer.
- The final support address and response target.
