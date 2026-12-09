# Deploy Solizac AI on Render

This is the shortest safe path to a public URL with Google sign-in, verified
email, clean per-account workspaces and HTTPS microphone access.

## 1. Prerequisites

- The repository pushed to GitHub.
- A Render account.
- A Google Cloud project.
- A paid Render web service. SQLite needs a persistent disk; the free tier
  cannot attach one and sleeps, so accounts and chats would disappear.

## 2. Create the Google OAuth client

> If you don't know the final Render URL yet, do section 3 first. You can create
> the Google client and add the secrets after the first deploy; the app will
> show `google_not_configured` until then.

1. Open <https://console.cloud.google.com/> and create or select a project.
2. Go to **APIs & Services → OAuth consent screen**.
   - User type: **External**.
   - App name: `Solizac AI`; add your support email and developer contact.
   - Scopes: `openid`, `email`, `profile`.
   - While the app is in **Testing**, add your Google account under **Test
     users**. A public launch should complete Google verification.
3. Go to **APIs & Services → Credentials → Create credentials → OAuth client
   ID** and choose **Web application**.
4. Add the Render origin and redirect URI (replace `<service>` with the actual
   Render service name):
   - Authorized JavaScript origin: `https://<service>.onrender.com`
   - Authorized redirect URI: `https://<service>.onrender.com/auth/google/callback`
5. Copy the client ID and client secret. They go into Render only.

If you deploy on the custom domain later, add both the origin and redirect URI
for that domain as well.

## 3. Create the Render service

### Blueprint path (recommended)

1. In Render, choose **New → Blueprint** and connect the repository.
2. Render reads [`render.yaml`](../render.yaml):
   - build: `pip install -r requirements-web.txt`
   - start: `uvicorn prototype.app:app --host 0.0.0.0 --port $PORT`
   - health check: `/api/health`
   - disk: 1 GB at `/var/data`
3. Enter the secret environment variables when prompted:
   - `GOOGLE_CLIENT_ID`
   - `GOOGLE_CLIENT_SECRET`
   - `SOLIZAC_GEMINI_API_KEY` (optional; without it the demo composer answers)
4. Deploy.

### Manual path

Create a **Web Service** with the repository, Python runtime, the build and
start commands above, health check `/api/health`, and a 1 GB disk mounted at
`/var/data`. Add the environment variables from `render.yaml`.

## 4. Environment variables

| Variable | Value |
| --- | --- |
| `SOLIZAC_ENV` | `production` |
| `SOLIZAC_DB` | `/var/data/solizac.db` |
| `SOLIZAC_SEED_DEMO` | `0` |
| `SOLIZAC_DEMO_MODE` | `0` |
| `SOLIZAC_DEV_LOGIN` | `0` |
| `SOLIZAC_PROVIDER` | `gemini` or `demo` |
| `GOOGLE_CLIENT_ID` | Google client ID |
| `GOOGLE_CLIENT_SECRET` | Google client secret |
| `SOLIZAC_GEMINI_API_KEY` | optional Gemini key |

Do **not** set `SOLIZAC_PUBLIC_URL` while using the `onrender.com` address.
Render sets `RENDER_EXTERNAL_URL`; the app uses it to build the OAuth redirect
URI. Set `SOLIZAC_PUBLIC_URL=https://your-domain.com` only after the custom
domain is attached and DNS is live.

## 5. Verify after deploy

1. Open `https://<service>.onrender.com`.
2. You should see the Solizac sign-in card, not the app shell.
3. Choose **Continue with Google**, pick your account, and approve the scopes.
4. The app opens with a clean workspace: no Joan inbox, no demo scenarios, no
   seeded notes. The avatar/name comes from your Google profile.
5. Open **Trust Center → Access**. The microphone card should say `Ask when
   used` or `Allowed`; on HTTPS, **Allow microphone** should trigger the browser
   prompt.
6. Send a chat message. Without a Gemini key the demo engine answers; with a
   key, Gemini answers when it is reachable and the deterministic composer takes
   over if it is not.
7. Sign out. The browser returns to the sign-in card and `/api/bootstrap`
   returns 401.
8. Sign in again and confirm the account's chat history is still there.

## 6. Common failures

- `redirect_uri_mismatch` — the Google redirect URI must match
  `PUBLIC_URL + /auth/google/callback` exactly, including `https`.
- Sign-in loops back with `auth_error=google_state` — the OAuth state expired or
  was already used. Start again; states are single-use.
- `auth_error=google_not_configured` — the client ID or secret is missing from
  the Render environment.
- The microphone says `Needs HTTPS` — you are on a plain-HTTP origin. Use the
  Render URL, not a LAN IP. `localhost` is the only non-HTTPS exception.
- Accounts vanish after a deploy — the disk is missing or `SOLIZAC_DB` is not
  under `/var/data`.
- `/docs` returns 404 — expected in production.

## 7. Custom domain later

1. Add the domain in Render → Settings → Custom Domains.
2. Create the DNS records Render shows.
3. Wait for the certificate to be issued.
4. Set `SOLIZAC_PUBLIC_URL=https://your-domain.com`.
5. Add the custom-domain origin and redirect URI to the Google OAuth client.
6. Redeploy and repeat the verification steps.
