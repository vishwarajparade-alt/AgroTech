# AgroTech AI — Production MySQL 8 Setup, Migration & Cutover Guide

This guide explains how to provision a persistent MySQL 8 database, initialize the schema safely using Alembic, migrate all existing JSON farmer data without loss, and switch the live Render backend (`https://agrotech-nn7s.onrender.com`) without ever exposing credentials or pointing production to an empty database.

---

## Why MySQL 8 Solves Forgot-Password & Account Loss on Render

Previously, AgroTech AI stored registered accounts in `backend/data/farmers.json`. Because `farmers.json` is excluded from Git and Render's standard filesystem is ephemeral across restarts/deploys, real farmer accounts disappeared on restart, causing Render logs to emit:

> `Forgot-password OTP skipped external send (no registered farmer matched in data store)`

With `DATABASE_URL` configured, AgroTech AI persists users, profiles, preferences, OTP challenges, pending registrations, chat threads, crop recommendations, farming history, reports, and disease detection logs in MySQL 8 using SQLAlchemy 2.0 + PyMySQL + InnoDB (`utf8mb4`).

---

## Recommended Cloud MySQL 8 Providers for Render

Render does not include a built-in managed MySQL add-on (only PostgreSQL/Redis natively), so connect an external managed **MySQL 8** database over TLS:

1. **Aiven for MySQL** (Managed MySQL 8, Free/Starter tiers, TLS `REQUIRED` or CA certificate supported)
2. **DigitalOcean Managed MySQL 8** (Automatic backups, private/TLS networking)
3. **Railway MySQL 8** (Quick managed MySQL 8 instance with connection URL)
4. **Amazon RDS / PlanetScale / TiDB Cloud Serverless (MySQL 8 compatible)**

---

## Step 1: Provision Database & Gather Credentials

1. Create a MySQL 8 database named `agrotech_ai` with `utf8mb4` character set (`utf8mb4_unicode_ci`).
2. Create a dedicated application DB user with privileges scoped to `agrotech_ai.*`.
3. Download your provider's SSL CA certificate if your provider requires `VERIFY_CA` / `VERIFY_IDENTITY` (for Aiven/DO, TLS `REQUIRED` works automatically too).
4. Construct your connection URL (do **not** commit this anywhere):

```env
DATABASE_URL=mysql+pymysql://<DB_USER>:<URL_ENCODED_PASSWORD>@<DB_HOST>:<DB_PORT>/agrotech_ai?charset=utf8mb4&ssl=true
DB_SSL_MODE=REQUIRED
```

> **Note:** Special characters (`@`, `:`, `/`, `%`, `#`) inside `<URL_ENCODED_PASSWORD>` must be URL-encoded (for example via `python3 -c 'import urllib.parse; print(urllib.parse.quote("..."))'`).

---

## Step 2: Back Up Existing Local / JSON Data First

Before running any migration against MySQL, keep an offline backup copy of `backend/data/`:

```bash
mkdir -p ~/agrotech_backups
cp -R "backend/data" "~/agrotech_backups/data_$(date +%Y%m%d_%H%M%S)"
```

Never store database backups or `.env` files inside the Git repository.

---

## Step 3: Initialize Schema with Alembic

Export `DATABASE_URL` temporarily in your shell (never commit it) and apply versioned migrations:

```bash
cd backend
export DATABASE_URL="mysql+pymysql://<DB_USER>:<URL_ENCODED_PASSWORD>@<DB_HOST>:<DB_PORT>/agrotech_ai?charset=utf8mb4&ssl=true"
export DB_SSL_MODE="REQUIRED"

venv/bin/alembic upgrade head
```

This creates all 11 InnoDB `utf8mb4` tables:
- `users`
- `farmer_profiles`
- `user_preferences`
- `otp_records`
- `pending_registrations`
- `chat_conversations`
- `chat_messages`
- `crop_recommendations`
- `farming_records`
- `farm_reports`
- `disease_detection_records`

---

## Step 4: Dry-Run & Run Non-Destructive JSON-to-MySQL Import

First preview source counts vs empty DB counts:

```bash
cd backend
venv/bin/python migrate_json_to_db.py --dry-run
```

Then run the idempotent migration script (it preserves exact user IDs, hashes any legacy plaintext password with PBKDF2-SHA256, never deletes JSON files, and verifies zero missing accounts):

```bash
venv/bin/python migrate_json_to_db.py --report-out ~/agrotech_backups/migration_report.json
```

Confirm `"verification_passed": true` and `"missing_emails_after_migration": []` in the JSON output before continuing.

---

## Step 5: Configure Render Environment Variables (Safe Cutover)

Only **after** Step 3 and Step 4 succeed and all existing accounts are verified in MySQL:

1. Open **Render Dashboard -> `agrotech-ai-backend` -> Environment**.
2. Set / verify these environment variables (keep existing Gmail OAuth, Resend, and AI keys untouched):
   - `DATABASE_URL` = `mysql+pymysql://<DB_USER>:<URL_ENCODED_PASSWORD>@<DB_HOST>:<DB_PORT>/agrotech_ai?charset=utf8mb4&ssl=true`
   - `DB_SSL_MODE` = `REQUIRED` (or `VERIFY_CA` + `DB_SSL_CA` if supplying a CA PEM path/value)
   - `AGROTECH_AUTH_SECRET` = strong 32+ char persistent random secret (so JWT/HMAC sessions & OTP hashes survive deploys!)
   - Existing verified keys: `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `GMAIL_SENDER_EMAIL`, `GMAIL_REDIRECT_URI`, `GMAIL_OAUTH_ADMIN_SECRET`, `GEMINI_API_KEY`, `RESEND_API_KEY` (optional), `OPENAI_API_KEY` (optional), `HF_TOKEN` (optional)
3. Redeploy Render backend (`Manual Deploy -> Deploy latest commit`).

> **Important:** Keep `backend/.env` local only. Never commit `backend/.env`, `DATABASE_URL`, passwords, or backups to GitHub.

---

## Step 6: Verify Production Health & Recovery

1. Verify database connectivity on the live backend:

```bash
curl -s https://agrotech-nn7s.onrender.com/api/health
```

Confirm `"database": { "configured": true, "connected": true, "dialect": "mysql", ... }` and `"otp_channels": { "email": true, ... }`.

2. Test **Forgot Password -> Email OTP** using an existing migrated farmer email (for example your own registered account) and verify you receive the 6-digit OTP email and can reset + log in.

3. **Backup & Recovery Best Practice**:
   - Enable daily automated snapshots on your managed MySQL 8 host (retained >= 7–14 days).
   - Periodically verify backups with `mysqldump --single-transaction --routines --triggers agrotech_ai > backup.sql` stored outside GitHub in encrypted storage.
