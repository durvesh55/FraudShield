# FraudShield

**Spot suspicious payments, see why each one was flagged, and investigate it to a documented conclusion.**

[![CI](https://github.com/durvesh55/FraudShield/actions/workflows/ci.yml/badge.svg)](https://github.com/durvesh55/FraudShield/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/live_demo-open-1557ea)](https://fraudshield-demo-dycf.onrender.com)
[![MIT licence](https://img.shields.io/badge/licence-MIT-1aa886)](LICENSE)

FraudShield is a fraud detection and investigation platform for a bank's security team. It receives payments, sign-ins and account changes, scores each from 0 to 100 with ten explainable rules, and groups risky activity into alerts. Several organizations can share one installation without seeing each other's data.

**[Open the live demo](https://fraudshield-demo-dycf.onrender.com)** | [Run it yourself](#try-it-with-docker) | [How it is built](#how-it-is-built) | [Security review](docs/security.md)

![Command Center: a week of transactions as a 3D skyline, with critical activity at 2 am in red](docs/images/command-center.webp)

*Each tower is one hour of the week. Here the critical transactions stand alone at 2 am. All data shown is simulated.*

> The demo runs on free hosting, so the first visit after a quiet period can take a minute or more to load. Anyone can see the home page. To look inside, ask the repository owner for a sign-in.

## What makes it different

### It finds rings that single-transaction rules miss

Four customers, one device, one IP address and one new payee. Every transfer looked normal, so no rule raised an alert. Fraud Network links them and opens an investigation in one click.

![Fraud Network: four customers linked by one device, one IP address and one new payee](docs/images/fraud-network.webp)

### Every score explains itself

No black box: each alert lists the rules that fired, the facts behind them and the points each one added.

![An alert scored 82 of 100, with the contribution of each rule](docs/images/alert.webp)

### You can test a rule before you switch it on

**Try on past events** replays real history with your change and shows how alerts, missed fraud and false alarms would have moved. The test itself saves nothing.

### Tenants are separated by the database itself

PostgreSQL row-level security is forced on every table with an organization's banking, alert and case data, and the API runs as a role that cannot bypass it. A forgotten filter in a query returns nothing instead of another bank's records.

## Features

- **Detection:** ten rules with adjustable thresholds and weights. Every score lists what contributed to it.
- **Alerts and incidents:** assignment, escalation, notes, timeline and resolution.
- **Evidence:** private storage, with a SHA-256 check before every download.
- **Audit log:** append-only and hash-chained, with a check that finds altered entries.
- **Reports:** PDF and CSV exports.
- **Fraud Network:** links customers who share a device, an IP address or a newly added payee. It shows mule rings whose transfers each look normal.
- **Try on past events:** replays recent events with a changed rule or weight and compares alerts, missed fraud and false alarms before you save.
- **Simulator:** fraud scenarios to demonstrate and test with. The mule ring scenario raises no alert on purpose; open Fraud Network to see it.
- **Models:** optional anomaly detection beside the rules, never mixed into the score. See [ml/README.md](ml/README.md).
- **Accounts:** two-factor sign-in with recovery codes, which an organization can require, password reset by email, organization registration, and invitations for new users.
- **API keys:** for systems that send events. They can do nothing else.
- **Roles:** Admin, Security Manager, SOC Analyst, Auditor and Viewer.

## What it does not do

- It never moves money, freezes accounts or connects to a bank by itself.
- It never stores one-time codes, only whether a check passed.
- A score is a guide for triage, not a probability of fraud.
- The demo data is synthetic and labelled SIMULATED. No result here says how well it would detect real fraud.

It has not been independently tested or used in production. Read [the security review](docs/security.md) first.

## Try it with Docker

You need Docker with Compose, and ports 80 and 443 free.

```bash
cp .env.example .env        # fill in every empty value; the file explains how
docker compose up --build -d
docker compose run --rm admin python scripts/seed_demo.py
```

Open https://localhost and accept the local certificate. Sign in as `admin@meridian.example` with the `FS_SEED_DEMO_PASSWORD` you chose. To use your own organization instead of the demo, see the [deployment guide](docs/deployment.md).

> The CI workflow builds the containers and starts the full stack on GitHub. The live demo runs on Render and Neon instead; this Compose setup has not been deployed to a public server yet.

## Develop

You need Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js 22 and PostgreSQL 17. Redis is optional: `FS_REDIS_URL=memory://` replaces it in development.

```bash
# Once: create the roles and databases, as a PostgreSQL superuser
psql -h localhost -p 5440 -U postgres -v owner_pw=OWNER_PASSWORD -v app_pw=APP_PASSWORD -f backend/scripts/init_local_db.sql

cd backend
cp .env.example .env        # fill in the passwords and a signing secret
uv sync
uv run alembic upgrade head
uv run python scripts/seed_demo.py
uv run uvicorn app.main:app --port 8020
```

In a second terminal:

```bash
cd frontend
npm ci
npm run dev                 # http://127.0.0.1:5173
```

Without an email server, messages such as password reset links are saved in `backend/data/outbox`. After pulling changes, run `uv run alembic upgrade head` again.

API documentation is at http://127.0.0.1:8020/api/v1/docs in development.

## Test

| Suite | Tests | Covers |
|---|---|---|
| Backend | 283 | Scoring, API, tenant isolation, access control and past security findings, on a real PostgreSQL |
| Browser | 23 | Whole journeys, every page, phone width, and accessibility in light and dark |
| Web app units | 11 | Formatting and chart calculations |

All passed on 2026-12-27. Every push runs them on GitHub, with a secret scan, a dependency check and a start of the full container stack.

The tests erase the test database, whose name must end in `_test`. Do not run the backend and browser tests at the same time, because they share it.

```bash
cd backend && uv run pytest && uv run ruff check .
cd frontend && npm test && npm run build && npx playwright install chromium && npm run e2e
```

## How it is built

```mermaid
flowchart LR
    bank["Bank systems"] -- "API keys" --> web
    team["Security team"] -- "HTTPS" --> web
    web["Caddy<br/>web app and /api"] --> api["FastAPI"]
    api --> score["Rules and risk score"]
    api -.-> ml["Optional model<br/>shown beside the score"]
    score --> alerts["Alerts and investigations"]
    api --> db[("PostgreSQL<br/>row-level security")]
    api --> redis[("Redis<br/>limits and sessions")]
```

| Part | Technology |
|---|---|
| Web app | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query, Radix UI, Recharts, three.js |
| API | Python 3.13, FastAPI, SQLAlchemy 2, Pydantic, Alembic |
| Data | PostgreSQL 17 with row-level security, Redis |
| Models | scikit-learn |
| Tests | Pytest, Vitest, Playwright, axe |
| Delivery | Docker Compose, Caddy, GitHub Actions |

| Folder | Contents |
|---|---|
| `backend/app` | API, detection rules, simulator, reports and model code |
| `backend/migrations` | Database schema and access policies |
| `backend/scripts` | Demo data and operator commands |
| `frontend/src` | Web app |
| `deploy` | Database setup for containers, and the scripts and settings for hosted demos |
| `docs` | Guides and design records |

## Documentation

- [Deployment guide](docs/deployment.md)
- [Security review](docs/security.md)
- [Threat model](docs/threat-model.md)
- [Model card](ml/README.md)
- [Original architecture plan](docs/phase-0-plan.md); the code has since moved on in places
- [Progress and test results](docs/checklist.md)

## Licence

[MIT](LICENSE)
# FraudShield
