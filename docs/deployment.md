# Deployment guide

This sets up FraudShield on one Linux server with Docker Compose. For a development machine, follow the [README](../README.md).

> The CI workflow builds the containers and starts the full stack, but it has not been deployed to a public server yet. These parts were also checked separately: the web app and its security policy behind Caddy, the database setup script, and the database backup and restore commands. Rehearse the whole installation in staging first, and read the known limits in [security.md](security.md).

## Free demo from a Windows computer

This shares the demo from a development computer through a free Cloudflare quick tunnel. It needs no account, domain or server, but the computer must stay on. Set up the project as in the [README](../README.md) first. The script expects portable PostgreSQL in `.devtools\pg`.

```powershell
backend\.venv\Scripts\python.exe deploy\share.py start       # prints the public link; Ctrl+C stops sharing
backend\.venv\Scripts\python.exe deploy\share.py password    # for admin@meridian.example; use a second window
backend\.venv\Scripts\python.exe deploy\share.py add-user person@example.com "Their Name" viewer
```

- The shared copy has its own database, files and password. Visitors cannot reach the development database.
- The link changes at every start, and Cloudflare gives no uptime guarantee for it. Use a server for anything permanent.
- Everyone who has the link reaches the sign-in page.
- To start again with fresh dates and a new password, stop sharing and run `share.py reset --yes`.

## Free hosting on Render and Neon

This gives a permanent link that works with your computer off, on free plans. Render runs the app in one container, and Neon holds the database. The first visit after 15 idle minutes takes a minute or more, because Render stops idle apps. Plans change, so check the limits of [Render](https://render.com/docs/free) and [Neon](https://neon.com/pricing).

1. **Neon:** create a project with PostgreSQL 17 or newer in the Singapore region. Under Connect, copy the connection string.
2. **Your computer:** load the demo data. Paste the connection string when asked. It is used once and not saved.

   ```powershell
   backend\.venv\Scripts\python.exe deploy\hosted.py load
   ```

3. **Render:** choose New, then Blueprint, and pick this repository. It reads `render.yaml` and asks for `FS_DATABASE_URL` and `FS_ENCRYPTION_KEY`. Both are in `.devtools\hosted\render.env`.
4. Open the address Render shows. Sign in as `admin@meridian.example` with the password from `hosted.py password`.

- **Visitors:** anyone can choose Explore the demo, without a password. It opens `viewer@meridian.example`, set by `FS_DEMO_VISITOR_EMAIL` in `deploy/render/Dockerfile`. That account can look but not change anything, and its own settings and sessions are closed. The setting works only for a viewer of demo organizations, and production mode refuses it. To close the open demo, set `FS_DEMO_VISITOR_EMAIL` to an empty value in Render.
- **A sign-in that can do more:** `hosted.py add-user person@example.com "Their Name" soc_analyst`. Keep the admin password to yourself.
- **Fresh dates before a pitch:** `hosted.py load --replace`. This erases visitors and their work. The Render settings stay valid.
- **After pushing new code:** choose Manual Deploy in Render. If the change includes a database migration, run `load --replace` as well.
- **Files:** Render wipes its disk at every restart, so evidence and models are also kept in the database (`FS_FILE_STORE=database`). Each copy is signed with `FS_ENCRYPTION_KEY` and checked before use.
- **Limits:** uploads stop at 5 MB. Sign-in limits and lockouts are kept in memory, so a restart clears them. Never load real customer data.

## Hosted demo

For a demo with simulated data only, one script does the installation. You need a fresh Ubuntu 24.04 server with 4 GB of memory, and a DNS name pointing to it. Allow only ports 22, 80 and 443 in the provider's firewall. Then, on the server as root:

```bash
git clone https://github.com/durvesh55/FraudShield.git /opt/fraudshield
cd /opt/fraudshield
sh deploy/demo.sh up demo.example.com
sh deploy/demo.sh password
```

`up` builds the app, creates random secrets in `.env`, gets the certificate and loads 30 days of simulated history. Sign in as `admin@meridian.example`.

- **Keep the demo password to yourself.** It opens every built-in account, admin included. Give each visitor their own sign-in: `sh deploy/demo.sh add-user person@example.com "Their Name" viewer`. A `soc_analyst` can also work on alerts and investigations.
- **Before a pitch,** run `sh deploy/demo.sh reset --yes`. The history is dated from the day it is loaded, so an old demo looks quiet. This erases everything, visitors included.
- **To update,** run `git pull`, then `sh deploy/demo.sh up`.
- **Never load real customer data.** Use the full installation below for that.

## What runs

| Service | Purpose | Reachable from |
|---|---|---|
| `web` | Caddy: HTTPS, the web app, and `/api` | The internet, ports 80 and 443 |
| `api` | FraudShield API, one process | `web` only |
| `db` | PostgreSQL 17 | Internal network only |
| `redis` | Rate limits, lockouts and signed-out sessions | Internal network only |
| `migrate` | Updates the database, then stops | Internal network only |
| `admin` | One-off operator commands | Started by hand |

## Before you start

- A Linux server with Docker Engine and the Compose plugin
- A DNS name pointing to the server, for a public certificate
- Ports 80 and 443 open, and no others besides your own SSH access
- Encrypted disks for the Docker volumes and backups

## Install

1. Copy the settings file, and keep it readable only by you:

   ```bash
   cp .env.example .env && chmod 600 .env
   ```

2. Fill in `POSTGRES_PASSWORD`, `FS_OWNER_PASSWORD`, `FS_APP_PASSWORD`, `FS_REDIS_PASSWORD`, `FS_JWT_SECRET` and `FS_ENCRYPTION_KEY`. Generate each one separately with `openssl rand -hex 32`.

3. Set `FS_SITE_ADDRESS` to your DNS name, for example `fraud.example.com`. Leave `FS_SEED_DEMO_PASSWORD` empty.

4. Fill in the `FS_SMTP_…` settings and `FS_MAIL_FROM` for your email server. Without them, people cannot reset a forgotten password and registration stays closed.

5. Start it:

   ```bash
   docker compose up --build -d --wait
   ```

6. Check it. This should report the database and Redis as healthy:

   ```bash
   curl https://fraud.example.com/api/v1/health/ready
   ```

The database passwords take effect only when the database volume is first created. To change one later, change it in PostgreSQL with `ALTER ROLE` as well as in `.env`.

## Create your organization

An operator creates organizations with the command below. To let people register their own at `/register` instead, set `FS_ALLOW_REGISTRATION=true`. Anyone with an email address can then create one. They see only their own data, but nothing checks that they work for the bank they name.

```bash
docker compose run --rm admin python scripts/manage.py create-org \
  --name "Example Bank" --slug example --timezone Asia/Kolkata \
  --email head@example.com --full-name "First Admin"
```

The command asks for the first admin's password. That person can then invite everyone else under Users. Invitations need working email. Without it, add people from the server:

```bash
docker compose run --rm admin python scripts/manage.py add-user \
  --slug example --admin-email head@example.com \
  --email analyst@example.com --full-name "An Analyst" --role soc_analyst
```

FraudShield rejects events for accounts it does not know, so import the accounts next. An admin can do this on the Organization page, or an operator from the server. The CSV needs the columns `account_ref`, `holder_name` and `last4`, and may include `account_type`, `branch_city` and `opened_at` (YYYY-MM-DD).

```bash
docker compose run --rm -v "$PWD/accounts.csv:/tmp/accounts.csv:ro" admin \
  python scripts/manage.py import-accounts --slug example --email head@example.com /tmp/accounts.csv
```

Existing accounts are left alone. One bad row stops the whole import.

## Send events

An admin creates an API key for each sending system on the Organization page. The key is shown once. The system sends it with every request:

```bash
curl https://fraudshield.example.com/api/v1/auth-events \
  -H "Authorization: Bearer $FRAUDSHIELD_API_KEY" -H "Content-Type: application/json" \
  -d '{"external_event_id": "login-1001", "account_ref": "ACC-1", "occurred_at": "2026-12-25T10:00:00Z",
       "event_type": "login", "outcome": "success"}'
```

A key can only use the four endpoints below. It cannot read data or sign in, and requiring two-factor sign-in does not affect it. Keys outlive the admin who made them, so review the list when an admin leaves. To replace a key without a gap, create the new one, switch the system over, then revoke the old one.

| Endpoint | Sends |
|---|---|
| `POST /api/v1/transactions` | One payment |
| `POST /api/v1/transactions/batch` | Several payments, up to 200 |
| `POST /api/v1/transactions/beneficiaries` | A new payee |
| `POST /api/v1/auth-events` | A sign-in, code check or password reset |

Give every event a unique id, so sending it twice is harmless. Send events in the order they happened: a late event does not change scores already given. Never send one-time codes.

Connect a real banking system only with that bank's written authorization.

## Back up

Back up the database, the evidence files and `.env` together. Evidence records are of no use without their files.

```bash
docker compose exec -T db pg_dump -U postgres -Fc fraudshield > fraudshield.dump
docker compose run --rm -T --no-deps admin tar -C /data -cf - . > fraudshield-files.tar
```

To restore onto a new server, install with the same `.env`, then:

```bash
docker compose stop web api
docker compose exec -T db pg_restore -U postgres -d fraudshield --clean --if-exists < fraudshield.dump
docker compose run --rm -T --no-deps admin tar -C /data -xf - < fraudshield-files.tar
docker compose up -d
```

Afterwards, open Audit Logs and choose **Verify integrity**, then verify a piece of evidence. Rehearse this before you need it.

## Update

Back up first, then:

```bash
git pull
docker compose up --build -d --wait
```

Database changes are applied before the new API starts. There is a short interruption, and any simulator run in progress stops. To go back, restore the backup with the earlier version of the code.

## Look after it

- **Health:** monitor `/api/v1/health/ready`. It fails if the database, its schema version or Redis is not right.
- **Logs:** `docker compose logs api` prints one JSON object per line. Each response carries an `X-Request-ID` that also appears in the log. Send logs to a system that alerts on them.
- **Audit log:** save the latest hash from the integrity check outside the server regularly. That is the only way to notice that the newest entries were removed.
- **Lost phone:** a person can sign in with a recovery code. If those are lost too, confirm who they are, then run `docker compose run --rm admin python scripts/manage.py reset-mfa --email person@example.com`.
- **Encryption key:** never change `FS_ENCRYPTION_KEY`. Two-factor codes stop working for everyone if you do.
- **Signing secret:** changing `FS_JWT_SECRET` ends every current access token. Browsers renew theirs on their own.
- **Security updates:** rebuild monthly with `docker compose build --pull`.

## Limits of this setup

- Run one `api` process only. Simulator runs live inside it, so a second copy would not see them.
- Never publish the `api` port. It trusts the client address passed on by Caddy.
- Everything is on one server, so losing the server means an outage until you restore.
- If a load balancer or CDN sits in front, every visitor appears to share its address, and sign-in limits apply to all of them together. Set Caddy's `trusted_proxies` to that service's addresses.

## If something goes wrong

| Symptom | Cause and fix |
|---|---|
| Compose says `set FS_… in .env` | That value is empty. Fill it in |
| `migrate` fails with a password error | The volume was created with different passwords. Restore the old ones or use `ALTER ROLE` |
| `api` stops at once, mentioning `FS_JWT_SECRET` | The secret is shorter than 32 characters |
| `api` stops at once, mentioning `FS_ENCRYPTION_KEY` | It is empty, shorter than 32 characters, or the same as `FS_JWT_SECRET` |
| Reset emails do not arrive | Look for `email could not be sent` in `docker compose logs api`, and check the `FS_SMTP_…` settings |
| No certificate | The DNS name does not reach this server, or port 80 is closed. See `docker compose logs web` |
| Signing in works but does not last | The site was opened over plain HTTP. Use HTTPS |
| Events are rejected as unknown accounts | Import the accounts first |
