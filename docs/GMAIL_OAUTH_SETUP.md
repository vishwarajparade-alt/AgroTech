# AgroTech AI — Gmail API OAuth 2.0 Email Delivery Setup

This guide explains how to configure Google Cloud OAuth 2.0 and Render environment variables so the AgroTech AI FastAPI backend (`https://agrotech-nn7s.onrender.com`) sends verification and password-reset OTP emails from **`agrotechai.official@gmail.com`** using the **Gmail REST API** (`https://www.googleapis.com/auth/gmail.send`) over HTTPS (port 443).

---

## Email Provider Priority Order

The backend checks configured providers in strict priority order:

1. **Gmail API OAuth 2.0** (`GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`) — primary HTTPS delivery
2. **Resend HTTP API** (`RESEND_API_KEY`) — fallback #1
3. **Gmail SMTP** (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`) — fallback #2

All existing OTP security guarantees (6-digit CSPRNG OTPs, HMAC-SHA256 storage, 5-minute TTL, 60-second resend cooldown, max 5 sends/hour, max 5 verification attempts, single-use reset tokens, and anti-enumeration responses) remain unchanged.

---

## Step 1: Google Cloud OAuth Client Configuration

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create or select your **AgroTech AI** project.
2. Enable the **Gmail API**:
   - Go to **APIs & Services -> Library -> Gmail API -> Enable**.
3. Configure the **OAuth consent screen**:
   - Go to **APIs & Services -> OAuth consent screen**.
   - **User Type:** `External` (unless using a Google Workspace organization).
   - **App name:** `AgroTech AI`
   - **User support email / Developer contact email:** `agrotechai.official@gmail.com`
   - **Scopes:** Add only the minimum required scope:
     - `https://www.googleapis.com/auth/gmail.send`
   - **Test users (while in Testing mode):** Add `agrotechai.official@gmail.com`.
     > **Important:** While the OAuth app is in **Testing** publishing status, Google expires refresh tokens after **7 days**. For long-lived production refresh tokens, submit/publish the OAuth app to **In production** (or re-authorize cleanly if expired).
4. Create **OAuth Client ID Credentials**:
   - Go to **APIs & Services -> Credentials -> Create Credentials -> OAuth client ID**.
   - **Application type:** `Web application`
   - **Name:** `AgroTech AI Render Backend`
   - **Authorized JavaScript origins:**
     - `https://agrotech-nn7s.onrender.com`
     - `https://agrotech-xi-blond.vercel.app`
   - **Authorized redirect URIs:**
     - `https://agrotech-nn7s.onrender.com/api/auth/gmail/callback`
5. Copy the generated **Client ID** and **Client Secret** (never commit them to Git).

---

## Step 2: Render Environment Variables

In your Render Web Service (`agrotech-nn7s`) -> **Environment**, configure:

| Variable Name | Value / Purpose | Secret? |
|---|---|---|
| `GMAIL_CLIENT_ID` | Google Cloud OAuth Web Client ID | Secret |
| `GMAIL_CLIENT_SECRET` | Google Cloud OAuth Web Client Secret | Secret |
| `GMAIL_REDIRECT_URI` | `https://agrotech-nn7s.onrender.com/api/auth/gmail/callback` | Non-secret |
| `GMAIL_SENDER_EMAIL` | `agrotechai.official@gmail.com` | Non-secret |
| `GMAIL_OAUTH_ADMIN_SECRET` | Strong random secret (e.g. `openssl rand -hex 32`) protecting admin OAuth endpoints | Secret |
| `GMAIL_REFRESH_TOKEN` | Obtained in Step 3 below after completing Google consent | Secret |

*(Optional backup fallbacks if needed: `RESEND_API_KEY`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`.)*

---

## Step 3: Complete Admin-Only OAuth Authorization (No Disk Token Storage)

OAuth tokens are **never** stored on Render's ephemeral disk or logged. Follow this one-time admin flow after deploying to Render:

1. Generate and set `GMAIL_OAUTH_ADMIN_SECRET`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REDIRECT_URI`, and `GMAIL_SENDER_EMAIL` in Render, then deploy.
2. Open the admin authorization URL in your browser (replace `<YOUR_ADMIN_SECRET>`):
   ```text
   https://agrotech-nn7s.onrender.com/api/auth/gmail/authorize?admin_secret=<YOUR_ADMIN_SECRET>
   ```
   *(Or fetch the JSON authorization URL via `curl -H "X-Admin-Secret: <YOUR_ADMIN_SECRET>" "https://agrotech-nn7s.onrender.com/api/auth/gmail/authorize?response_mode=json"`.)*
3. Sign in as **`agrotechai.official@gmail.com`** and grant the **`gmail.send`** permission.
4. Google redirects back to `https://agrotech-nn7s.onrender.com/api/auth/gmail/callback`.
   - The backend validates the single-use HMAC-signed `state`, exchanges the `code` for `access_token` + `refresh_token` in RAM only, and renders the setup completion page.
5. On that completion page, enter your `GMAIL_OAUTH_ADMIN_SECRET` and click **Reveal Refresh Token** (`POST /api/auth/gmail/refresh-token` with `X-Admin-Secret`).
6. Copy the `GMAIL_REFRESH_TOKEN` value and save it in **Render -> Environment -> `GMAIL_REFRESH_TOKEN`**, then save/redeploy.

---

## Step 4: Verify Live Gmail API Delivery

1. Check non-secret OAuth status:
   ```bash
   curl -s https://agrotech-nn7s.onrender.com/api/auth/gmail/status
   ```
   Expected: `"configured": true`, `"refresh_token_env_configured": true`, `"scope": "https://www.googleapis.com/auth/gmail.send"`.
2. Send a rate-limited diagnostic email (restricted strictly to `agrotechai.official@gmail.com`):
   ```bash
   curl -i -X POST https://agrotech-nn7s.onrender.com/api/auth/gmail/test
   ```
   *(Or `POST https://agrotech-nn7s.onrender.com/api/auth/otp/test-email`, which now uses Gmail API first -> Resend -> SMTP.)*
3. Check the `agrotechai.official@gmail.com` inbox for **"AgroTech AI — Official Gmail API OAuth Diagnostic Test"**.
