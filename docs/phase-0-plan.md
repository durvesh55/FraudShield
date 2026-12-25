# FraudShield: Phase 0 architecture and plan

## Workspace inspection

| Check | Result | What it means |
|---|---|---|
| `d:\Claude Projects\FraudShield` | Empty, not a git repo | New project. Nothing will be overwritten. I'll run `git init` in Phase 1. |
| Python | 3.13.9 (3.14 also installed) | Good. The backend will target 3.13. |
| Node / npm | 22.17 / 10.9 | Good. This meets Vite 7's minimum. |
| Git | 2.53 | Good. |
| **Docker** | **Not installed** | **Blocks Phase 1.** PostgreSQL row-level security (RLS) and Redis both need it. |
| PostgreSQL / Redis | Not installed | Docker Compose will provide both, so no native installs are needed. |

**You need to do one thing before Phase 1:** install Docker Desktop for Windows with the WSL2 backend, start it, and confirm `docker compose version` works. I can write code without it, but I can't run the database, migrations, RLS tests or the full stack. That means I couldn't verify anything honestly.

---

## 1. My understanding of the product

FraudShield is a **multi-tenant fraud detection and security operations (SOC) platform** for financial institutions. It takes in banking events (transactions, logins, OTP results, beneficiary changes, password resets) and runs each one through an **explainable rule engine plus an anomaly model**. Each event gets a **0–100 risk score with a per-factor breakdown**. Risky activity is grouped into **deduplicated alerts**, which analysts triage, assign and escalate into **incidents**. An incident carries notes, **hash-verified evidence**, a timeline and an exported **PDF/CSV report**. Every sensitive action goes into an **append-only, tamper-evident audit log**.

Until an authorised pilot exists, a **seeded simulator** feeds the platform with synthetic events, all labelled SIMULATED. The simulator is also how the platform demonstrates itself. The headline demo: a simulated ₹8 lakh transfer to a new beneficiary, shortly after a login from a new device, becomes a CRITICAL alert. An analyst investigates it and exports a report.

Hard limits: no real banking connections, no payment execution, no OTP storage, no automatic account freezes. Scores are risk indicators, never fraud probabilities.

---

## 2. Architecture proposal

The backend is a **modular monolith**: one FastAPI codebase with clear module boundaries. It deploys as two processes from the same image.

```
                ┌──────────────────────────── Browser ────────────────────────────┐
                │ React + TS + Vite · TanStack Query · Router · Tailwind tokens    │
                │ Access token in memory · refresh token in HttpOnly cookie        │
                └──────────────┬──────────────────────────────▲───────────────────┘
                               │ HTTPS /api/v1 (JSON)          │ SSE (simulator stream,
                               ▼                               │  notifications)
┌───────────────────────── FastAPI "api" process ─────────────────────────────────┐
│ Middleware: request-id · structured logs · secure headers · CORS · rate limit   │
│ Deps: auth (JWT) → tenant context → RBAC permission check → DB session (RLS)    │
│ Routers → Services → Repositories → SQLAlchemy 2 (async, asyncpg)               │
│ Modules: auth · users · orgs · ingestion · detection · scoring · alerts ·       │
│          incidents · evidence · audit · reports · simulator · ml · analytics    │
└──────┬───────────────────────────┬──────────────────────────────┬───────────────┘
       │                           │ enqueue jobs / pub-sub        │ private files
       ▼                           ▼                               ▼
┌──────────────┐        ┌────────────────────┐          ┌─────────────────────────┐
│ PostgreSQL 17│        │ Redis 7            │          │ Volume: /data/evidence  │
│ RLS enforced │◄───────│ rate-limit buckets │          │         /data/models    │
│ app role is  │        │ job queue (arq)    │          │         /data/reports   │
│ NOT owner    │        │ SSE pub/sub        │          └─────────────────────────┘
└──────▲───────┘        └─────────┬──────────┘
       │                          ▼
       │        ┌──────────── "worker" process (arq, same codebase) ───────────┐
       └────────│ simulator runs · ML training/evaluation · large report jobs  │
                └───────────────────────────────────────────────────────────────┘
```

**Key decisions:**

| Decision | Choice | Why |
|---|---|---|
| DB access | SQLAlchemy 2 async + asyncpg | High-throughput ingestion. Works with per-transaction `SET LOCAL` for RLS. |
| Detection timing | **Synchronous**, inside the ingestion transaction | When the simulator sends an event, its alert exists the moment the API responds. No eventual-consistency surprises in the demo. |
| Background jobs | **arq** (asyncio Redis queue) worker | Simulator runs, model training and big reports shouldn't block requests or die with a web worker. arq is lighter than Celery and fits async code. *(This is an addition to your stack.)* |
| Live stream | **Server-Sent Events** over `fetch` | One-way server→client is all we need. Works through proxies. `fetch` lets us send the Bearer header, which `EventSource` can't. |
| ML placement | Separate **model score**, stored alongside the rule score | Keeps the 0–100 score explainable. The model output is extra context, never mixed in silently. |
| Money | `NUMERIC(18,2)` + ISO currency column, default INR | Exact arithmetic, and supports the ₹ demo. |

---

## 3. Folder structure

```
FraudShield/
├── backend/
│   ├── app/
│   │   ├── main.py                  # app factory, middleware, router mounting
│   │   ├── core/                    # config (pydantic-settings), security, logging,
│   │   │                            # errors, rate_limit, tenancy, permissions
│   │   ├── db/                      # engine, session-with-RLS dependency, base model
│   │   ├── models/                  # SQLAlchemy ORM models (one file per aggregate)
│   │   ├── schemas/                 # Pydantic request/response models (never ORM)
│   │   ├── repositories/            # query logic, pagination/filter helpers
│   │   ├── services/                # business logic: alerts, incidents, evidence, audit…
│   │   ├── api/v1/                  # routers: auth, users, organizations, transactions,
│   │   │                            # auth_events, fraud, alerts, incidents, evidence,
│   │   │                            # reports, audit_logs, detection_rules, simulator, health
│   │   ├── detection/
│   │   │   ├── rules/               # fs001_high_value.py … fs010_post_reset.py
│   │   │   ├── features.py          # account baselines, windows, velocity calcs
│   │   │   ├── engine.py            # runs rules → signals
│   │   │   └── scoring.py           # factor grouping, weights, caps, classification
│   │   ├── simulator/               # scenarios/, seeded generator, runner (arq job)
│   │   ├── ml/                      # feature pipeline, inference, model registry
│   │   ├── reports/                 # ReportLab templates, CSV exporters
│   │   └── worker.py                # arq worker settings
│   ├── migrations/                  # Alembic (incl. RLS policies, roles, grants)
│   ├── scripts/                     # seed_demo.py, create_admin.py
│   ├── tests/                       # unit/, integration/, security/ (pytest)
│   ├── pyproject.toml               # pinned deps (uv lockfile)
│   └── Dockerfile
├── ml/
│   ├── datasets/                    # generated synthetic datasets (gitignored, script-built)
│   ├── training/                    # train_isolation_forest.py, train_logreg.py
│   ├── evaluation/                  # metrics, false-positive analysis notebooks/scripts
│   └── models/                      # local artifacts (gitignored)
├── frontend/
│   ├── src/
│   │   ├── app/                     # router, providers (Query, Theme, Auth, Toast)
│   │   ├── design-system/           # tokens.css, primitives (Button, Input, Badge,
│   │   │                            # Card, Table, Dialog, Menu, Tabs, Skeleton, Empty…)
│   │   ├── layout/                  # AppShell, Sidebar, Topbar, OrgSwitcher, Breadcrumbs,
│   │   │                            # NotificationCenter, CommandPalette, PageHeader
│   │   ├── features/                # one folder per domain: dashboard, transactions,
│   │   │                            # auth-events, detection, alerts, incidents, evidence,
│   │   │                            # reports, audit, simulator, users, organization, settings
│   │   ├── lib/                     # api client (auth refresh), query keys, formatters, sse
│   │   └── charts/                  # Recharts wrappers bound to tokens
│   ├── e2e/                         # Playwright specs
│   ├── nginx.conf                   # production static serving + /api proxy + headers
│   └── Dockerfile
├── docs/                            # architecture.md, api.md, security.md, threat-model.md,
│                                    # detection.md, ml.md, deployment.md, checklist.md
├── .github/workflows/ci.yml
├── docker-compose.yml               # postgres, redis, api, worker, frontend
├── docker-compose.override.yml      # dev: hot reload, exposed ports
├── .env.example
├── README.md
└── LICENSE                          # MIT unless you prefer otherwise
```

I made two changes to your proposed structure. I added `db/`, because session and RLS wiring deserves its own home. I also kept runtime ML inference in `backend/app/ml/`, while offline training and evaluation scripts live in the top-level `ml/`.

---

## 4. Database ER diagram

Your 18 tables, plus **6 additions** that the requirements imply (marked ★):

```mermaid
erDiagram
  organizations ||--o{ user_roles : has
  users ||--o{ user_roles : "member via"
  roles ||--o{ user_roles : grants
  roles ||--o{ role_permissions : "★ has"
  users ||--o{ refresh_tokens : "★ owns"
  organizations ||--o{ bank_accounts : owns
  bank_accounts ||--o{ beneficiaries : registers
  bank_accounts ||--o{ transactions : "debits"
  beneficiaries ||--o{ transactions : receives
  bank_accounts ||--o{ auth_events : "login activity"
  bank_accounts ||--o{ account_devices : "★ known devices/IPs"
  transactions ||--o| risk_assessments : scored_by
  auth_events ||--o| risk_assessments : scored_by
  risk_assessments ||--o{ rule_hits : "★ explains"
  detection_rules ||--o{ rule_hits : triggered
  model_versions ||--o{ model_predictions : "★ produced"
  risk_assessments ||--o| model_predictions : "model score"
  alerts ||--o{ alert_events : "★ links txns/auth events"
  risk_assessments ||--o{ alerts : raises
  users ||--o{ alerts : assigned
  incidents ||--o{ incident_alerts : groups
  alerts ||--o{ incident_alerts : "in"
  incidents ||--o{ investigation_notes : has
  incidents ||--o{ evidence : has
  users ||--o{ audit_logs : actor
  organizations ||--o{ event_ingestion_logs : receives
  organizations ||--o{ simulation_runs : "★ runs"
```

**Key columns per table** (every tenant table has `id UUID PK`, `organization_id UUID NOT NULL FK`, `created_at timestamptz`, and an RLS policy):

| Table | Notable columns / constraints |
|---|---|
| organizations | name, slug (unique), country, default_currency, settings JSONB (alert threshold, timezone) |
| users | email (unique, citext), password_hash (Argon2id), full_name, is_active, mfa placeholder, last_login_at. **Global identity, no RLS.** Only reachable through membership joins. |
| roles / ★role_permissions | Built-in roles + permission strings (`alerts:assign`, `evidence:read`, …) |
| user_roles | user_id, organization_id, role_id. Unique(user, org). Membership is what makes the org switcher possible. |
| ★refresh_tokens | token_hash, family_id, user_id, org_id, expires_at, revoked_at, replaced_by. Used for rotation and reuse detection. |
| bank_accounts | account_number_masked, account_hash, holder_name, type, home_city, baseline stats JSONB, is_simulated |
| beneficiaries | account_id, name, bank_ifsc, account_masked, added_at, is_simulated |
| transactions | external_event_id (**unique per org**), account_id, beneficiary_id, amount NUMERIC(18,2) CHECK > 0, currency, channel, ip, device_id, geo, status, occurred_at, is_simulated |
| auth_events | external_event_id (unique per org), account_id, type (login_success / login_failed / otp_passed / otp_failed / password_reset / device_change), ip, device_id, user_agent, occurred_at. **Records the OTP outcome only, never the value.** |
| ★account_devices | account_id, device_id, ip_prefix, first_seen, last_seen. The baseline FS-005 checks against. |
| detection_rules | code (FS-001…), name, factor, enabled, thresholds JSONB, version, updated_by |
| risk_assessments | subject_type+subject_id, total_score 0–100 CHECK, level, factor_contributions JSONB, weights_snapshot JSONB, engine_version |
| ★rule_hits | assessment_id, rule_id, strength 0–1, contribution, evidence JSONB ("amount ₹8,00,000 > threshold ₹2,00,000") |
| ★model_predictions | assessment_id, model_version_id, anomaly_score, features JSONB |
| alerts | dedup_key, severity, risk_score, status (new/triaged/in_progress/escalated/resolved), assignee_id, resolution (true_positive/false_positive/benign/duplicate), partial unique index on (org, dedup_key) WHERE status is open |
| ★alert_events | alert_id, subject_type, subject_id. Lets one deduplicated alert cover many transactions. |
| incidents | reference (INC-2026-0001), title, priority, status, assignee_id, resolution_summary, opened/closed_at |
| incident_alerts | incident_id, alert_id (unique pair) |
| investigation_notes | incident_id, author_id, body, created_at. Append-only, so editing creates a new version. |
| evidence | incident_id, original_filename, storage_key (random UUID), mime_type, size_bytes, sha256, uploaded_by, last_verified_at, verification_status |
| audit_logs | actor_id, action, target_type, target_id, ip, user_agent, details JSONB, **prev_hash, hash** (hash chain). UPDATE/DELETE revoked from the app role. |
| event_ingestion_logs | external_event_id, payload_sha256, status, result_ref, received_at. Unique(org, external_event_id). |
| model_versions | algorithm, version, params, feature_list, trained_at, metrics JSONB, artifact_path, is_active |
| ★simulation_runs | scenario, seed, params, status, events_generated, alerts_generated, started_by |

**How RLS works:**
- Alembic runs as the **owner** role.
- The app connects as `fraudshield_app`. That role is non-owner and has no `BYPASSRLS`.
- Every tenant table gets `ENABLE` + `FORCE ROW LEVEL SECURITY` with the policy `organization_id = current_setting('app.current_org_id')::uuid`.
- The session dependency runs `SET LOCAL app.current_org_id = :org` inside each transaction. The org ID comes from the **verified JWT**, never from a client header or body.
- If the app forgets to scope a query, the database still returns nothing.

---

## 5. API architecture

The base path is `/api/v1`. Every response uses a Pydantic schema, and every error uses one envelope: `{"error": {"code", "message", "details", "request_id"}}`. Lists return `{items, total, page, page_size}` with whitelisted `sort` and filter parameters.

| Router | Main endpoints | Permission (example) |
|---|---|---|
| `/auth` | `POST login`, `POST refresh` (rotates), `POST logout`, `GET me`, `POST switch-org` | public / authenticated |
| `/users` | list, invite/create, update role, deactivate | `users:manage` |
| `/organizations` | `GET current`, `PATCH settings`, `GET memberships` | `org:manage` |
| `/transactions` | `POST` (idempotent ingest), `POST /batch`, list/filter/sort, `GET {id}` (incl. assessment, alerts), `GET /accounts/{id}/history` | `events:ingest`, `transactions:read` |
| `/auth-events` | `POST` (idempotent ingest), list, `GET /sessions/suspicious`, stats | `events:ingest`, `auth_events:read` |
| `/fraud` | `GET /assessments/{id}` (explanation), `GET /analytics/*`, `GET /dashboard`, ML: `POST /models/train`, `GET /models`, `GET /models/{id}/evaluation`, `POST /models/{id}/activate` | `detection:read`, `ml:manage` |
| `/detection-rules` | list, `PATCH {code}` (thresholds, enabled), `GET /weights`, `PUT /weights` | `rules:manage` (audited) |
| `/alerts` | list/filter, `GET {id}`, `POST {id}/assign`, `POST {id}/status`, `POST {id}/resolve`, `POST {id}/escalate` → creates incident | `alerts:*` |
| `/incidents` | CRUD, `POST {id}/notes`, `POST {id}/alerts`, `GET {id}/timeline`, `POST {id}/resolve` | `incidents:*` |
| `/evidence` | `POST` (multipart → incident), `GET {id}`, `GET {id}/download` (streamed, audited), `POST {id}/verify` | `evidence:*` |
| `/reports` | `GET /incidents/{id}.pdf`, `GET /incidents/{id}.csv`, `GET /transactions.csv`, `GET /alerts.csv` | `reports:export` (audited) |
| `/audit-logs` | list/filter, `GET /verify-chain` | `audit:read` |
| `/simulator` | `GET /scenarios`, `POST /runs`, `POST /runs/{id}/stop`, `GET /runs/{id}`, `GET /runs/{id}/stream` (SSE), `POST /reset` | `simulator:run` |
| `/health` | `GET /live`, `GET /ready` (DB + Redis + migrations at head) | public |

**Idempotent ingestion:**
- The pair `(organization_id, external_event_id)` is unique.
- A replay with the **same payload hash** returns the original result with `200` and `"duplicate": true`.
- A replay with a **different payload** under the same ID returns `409`.
- The ingestion log, the event, the assessment and any alert are written in **one DB transaction**.

---

## 6. Detection and scoring design

**Rule → scoring factor mapping.** Within a factor I take the **max**, not the sum. That's how correlated signals avoid double-counting.

| Factor (weight) | Rules | Signal |
|---|---|---|
| Unusual amount (20) | FS-001 | Amount ≥ configurable threshold, or ≥ k× the account's p95. Strength is graded. |
| New beneficiary (15) | FS-003, FS-007 | Beneficiary < N hours old with a large transfer; ≥ M additions in a window |
| Unusual IP/device (15) | FS-005 | Device or IP prefix not in `account_devices` |
| Auth anomaly (15) | FS-004, FS-009, FS-010 | Failed-login burst; anomaly → transfer within T minutes; activity soon after a password reset |
| Transaction frequency (15) | FS-002 | Count in a sliding window > threshold |
| Unusual timing (10) | FS-006 | Outside the account's usual hours (or 00:00–05:00 local by default) |
| Behavioural deviation (10) | FS-008 | Value velocity: sum in the window vs. the account's baseline (z-score) |

- `contribution = weight × strength` (strength 0–1). The total is capped at 100.
- Levels: 0–29 LOW, 30–59 MEDIUM, 60–79 HIGH, 80–100 CRITICAL.
- Weights and thresholds are configurable per org. Changes are versioned and audited. Every assessment stores a weights snapshot, so old scores stay explainable.
- **Alerting:** a score at or above the org threshold (default 60) opens or updates an alert. The dedup key is `org + account + factor-set + time bucket`. If an alert is already open, the new event is linked to it and the alert keeps its highest score.
- **Isolation Forest** output is stored as a separate model score and shown next to the rule score. It never changes the 0–100 total, unless you later choose to map it into the behavioural factor explicitly.
- **Honesty rules:**
  - UI copy says "risk score", never "fraud probability".
  - Precision, recall and F1 are computed against **simulator ground-truth labels** (and later analyst resolutions). Every place they appear will say they measure performance on synthetic data.
  - Logistic regression unlocks only after a minimum number of labelled examples, with both classes present.

---

## 7. Frontend page architecture

The **AppShell** wraps every page:
- **Sidebar:** collapsible to icons; becomes a drawer below 1024px.
- **Topbar:** breadcrumbs, a ⌘K search/command palette, org switcher, theme toggle, notification bell (glass panel) and user menu.
- **PageHeader:** title, description, actions.

| Route | Content |
|---|---|
| `/login` | Split layout: brand panel and form. Rate-limit and lockout messaging. |
| `/dashboard` | Command Center bento (below) with date-range and org filters |
| `/transactions`, `/:id` | Server-side table (search, filters, sort, pagination). Detail view: amount hero, score breakdown bars, rule hits with evidence text, beneficiary card, account history, related alerts. |
| `/authentication` | Login success/fail trends, OTP outcome chart, suspicious sessions table, device/IP changes |
| `/detection` | Rules list with toggles and threshold editors, weights editor (live 100-point sum check), model registry, evaluation metrics, false-positive analysis |
| `/alerts`, `/:id` | Queue with severity filters and bulk assign. Detail view: score explanation, linked events timeline, assign, status, resolve, escalate. |
| `/incidents`, `/:id` | List view. Detail view tabs: Overview · Timeline · Notes · Evidence · Linked alerts. Plus resolve and PDF/CSV export. |
| `/evidence` | Org-wide evidence register: hash, verifier status, uploader, re-verify, audited download |
| `/reports` | Export centre: incident reports, alert/transaction CSVs with filters, export history |
| `/audit-logs` | Filterable log, hash-chain verification badge |
| `/simulator` | Scenario cards, account picker, amount/frequency/seed, Start/Stop, live event stream, detection results, generated alerts, Reset (confirmation dialog) |
| `/users` | Members table, invite, role change, deactivate |
| `/organizations` | Org profile, memberships, alert threshold, timezone |
| `/settings` | Profile, password, theme, sessions (revoke), system health |

**Command Center bento layout** (12-column grid, desktop):

```
┌────────────┬────────────┬────────────┬────────────┐
│ Monitored  │ Suspicious │ Critical   │ Open       │   KPI tiles + sparklines
│ txns       │ txns       │ alerts     │ incidents  │
├────────────┴────────────┴─────┬──────┴────────────┤
│ Transaction volume & value    │ Risk distribution │
│ (area, flagged overlay)       │ (stacked bar)     │
├───────────────────┬───────────┴───────┬───────────┤
│ Recent security   │ Top detection     │ Monitored │
│ events (live)     │ rules (bar)       │ value ₹   │
├───────────────────┴───────────────────┼───────────┤
│ Recent analyst activity               │ Detection │
│                                       │ perf.     │
└───────────────────────────────────────┴───────────┘
```

Every page has explicit **loading** (skeleton), **empty** (with a "Run the simulator" CTA where relevant) and **error** (retry + request ID) states. All data comes from the API, with no hardcoded metrics.

---

## 8. Design system

- **Tokens:** CSS variables, defined once in `tokens.css` and mapped into Tailwind v4 `@theme`. Themes switch with `data-theme` on `<html>`. Dark is the default, and the choice is persisted.
- **Font:** Inter, self-hosted through `@fontsource-variable`, so there's no external CDN and the content security policy (CSP) stays clean. Amounts and scores use `tabular-nums`. JetBrains Mono is used for hashes and IDs.

| Token | Dark (default) | Light |
|---|---|---|
| `--bg` | `#0B1120` | `#F6F8FB` |
| `--sidebar` | `#101827` | `#FFFFFF` |
| `--surface` (cards) | `#151F30` | `#FFFFFF` |
| `--surface-elevated` | `#1B293B` | `#F1F5F9` |
| `--border` | `#263449` | `#E2E8F0` |
| `--text` / `--text-muted` | `#F8FAFC` / `#94A3B8` | `#0F172A` / `#475569` |
| `--accent` (cyan) | `#22D3EE` | `#0891B2` † |
| `--accent-2` (indigo) | `#818CF8` | `#4F46E5` |
| `--critical` / `--warning` / `--success` | `#F05252` / `#F5B942` / `#34D399` | `#DC2626` / `#B45309` / `#059669` |

† Your cyan `#22D3EE` fails WCAG contrast on white. Light mode uses darker variants that keep the same hues. In dark mode, primary buttons use cyan with **dark text** (`#0B1120`), because white on cyan also fails contrast.

| Scale | Values |
|---|---|
| Spacing | 4px base: 4 · 8 · 12 · 16 · 20 · 24 · 32 · 40 · 48 |
| Type | 12 caption · 13 table/meta · **14 body** · 16 emphasis · 20 section · 24 page title · 30 KPI. Weights 400/500/600. |
| Radius | 6 inputs/badges · 10 buttons · 14 cards/modals |
| Shadow | `sm`: hairline + 1px blur · `md`: dropdowns · `lg`: modals. Very soft in dark mode, where borders carry depth. |
| Motion | 150ms hover/focus, 200ms panels, `prefers-reduced-motion` respected. The only "pulse" is the live-stream indicator and new critical alerts. |
| Glass (the 10%) | **Only** on the command palette, notification panel, dropdown menus, toasts and modal backdrop: `backdrop-blur(12px)` and a translucent surface with a 1px light border. **Cards stay opaque.** |

**Components:** Button (primary/secondary/ghost/danger, sm/md), Input, Select, Checkbox, Switch, Textarea, FormField (label/help/error), Badge, SeverityBadge, RiskScoreMeter, StatusPill, Card, KpiTile, DataTable, Tabs, Dialog, ConfirmDialog, DropdownMenu, Popover, Tooltip, Toast, Skeleton, EmptyState, ErrorState, Timeline, ChartCard, CodeHash.

Accessible primitives (focus trapping, keyboard menus, ARIA) come from **Radix UI**. Tables use **TanStack Table** in server-driven mode. Both are additions to your stack: they make "accessible form controls" and "interactive data tables" achievable without reinventing the hard parts.

Before wiring the backend, I'll build a **clickable UI prototype** of the main pages on this design system, as your notes recommend, so you can approve the visuals.

---

## 9. Security architecture

| Area | Implementation |
|---|---|
| Passwords | Argon2id (`argon2-cffi`, OWASP parameters), rehash on parameter change, minimum length 12 plus a breached-password-style denylist |
| Tokens | 10-min JWT access token (HS256, with `iss`, `aud`, `sub`, `org`, `roles`, `jti`) held **in memory only**. 7-day refresh token is opaque and random, stored **hashed** in the DB and sent as an `HttpOnly; Secure; SameSite=Strict` cookie scoped to `/api/v1/auth`. |
| Rotation | Every refresh issues a new token and revokes the old one. **Reuse of a revoked token revokes the whole family** and writes an audit log entry. |
| CSRF | Only the refresh/logout endpoints use cookies, and they're protected by `SameSite=Strict` plus a double-submit CSRF token header. All other endpoints use a Bearer header, which CSRF can't forge. |
| AuthZ | Roles: Org Admin · Security Manager · SOC Analyst · Auditor (read and audit) · Viewer. A `require_permission()` dependency guards every route, and is backed by a permissions matrix test. |
| Tenancy | Org comes from the JWT → `SET LOCAL` → PostgreSQL RLS (FORCE). Plus explicit filters in repositories (defence in depth). A foreign-tenant ID returns `404` (not `403`) so object existence doesn't leak. |
| Rate limiting | Redis token buckets: login by IP and by account (with progressive lockout), ingestion by org, general API by user |
| Headers | CSP, HSTS (prod), X-Content-Type-Options, frame-ancestors none, Referrer-Policy, Permissions-Policy, all set by middleware and nginx |
| Input | Pydantic strict models, size limits, whitelisted sort fields, SQLAlchemy bound params only, with no f-string SQL anywhere |
| Evidence | 25 MB limit, extension + magic-byte allowlist (PDF, PNG, JPG, CSV, TXT, JSON, EML). Stored under a random key on a **private volume**. Never served statically; downloaded only through an authenticated, audited, `Content-Disposition: attachment` stream. SHA-256 computed on upload, re-verifiable. |
| Audit | Append-only (UPDATE/DELETE revoked at DB level), hash-chained per org, with a chain-verification endpoint |
| Secrets | `.env` (gitignored) + `.env.example`. The app refuses to start with default secrets outside `dev`. Logs scrub tokens, passwords and account numbers. |
| Docs | `docs/security.md` and `docs/threat-model.md` (STRIDE per component, with trust boundaries) |

---

## 10. Development phases

| Phase | Deliverable | Verified by |
|---|---|---|
| **1** Setup | git init, Compose (Postgres, Redis, api, worker, frontend), FastAPI skeleton + `/health`, Alembic baseline, Vite app with design tokens, AppShell and the **UI prototype** of key pages | `docker compose up` healthy, `/health/ready` green, pytest smoke, frontend builds |
| **2** Auth and tenancy | All models and migrations, RLS policies and roles, login/refresh/logout/switch-org, RBAC, users and orgs, audit logging core | Auth tests, **cross-tenant RLS tests**, privilege-escalation tests |
| **3** Events and simulator | Idempotent ingestion, transactions and auth-event APIs, seeded scenarios, arq runner, SSE stream, seed script | Dedup tests, deterministic-seed tests, live stream works in the UI |
| **4** Detection | FS-001…010, scoring with factor caps, configurable thresholds and weights, alert dedup and lifecycle | Unit test per rule, scoring property tests, end-to-end scenario → expected alert |
| **5** Investigations | Incidents, notes, timeline, evidence upload/verify/download, audit chain | Workflow tests, hash-tamper detection test, IDOR tests |
| **6** Frontend integration | Every page wired to real endpoints, all states, responsive and accessibility pass | Playwright navigation and responsive specs |
| **7** ML and analytics | Feature pipeline, Isolation Forest train/eval/version/activate, prediction history, analytics endpoints and charts | Metrics computed from real runs, nothing hardcoded |
| **8** Reports and hardening | ReportLab PDF, CSV exports, security review, rate-limit tuning, header checks | Report tests, security regression suite |
| **9** Release | Production-style Compose (nginx, no dev ports), GitHub Actions (lint, type check, pytest with a Postgres service, Playwright), README, deployment docs | CI run green, clean-clone setup works |

After every phase I'll report what was built, the files changed, how to run it, and the **actual** test output.

---

## 11. Technical risks and dependencies

1. **Docker isn't installed.** This is the critical-path blocker (see above). RLS tests must run against real PostgreSQL. I won't fall back to SQLite, because it would make the tenant-isolation claims meaningless.
2. **RLS with pooled async connections.** If org context leaked across pooled connections, tenants could see each other's data. Mitigation: `SET LOCAL` (transaction-scoped only) and a test that interleaves two tenants on one pool.
3. **Synthetic data limits ML credibility.** Isolation Forest metrics on simulator data show the pipeline works, not real-world efficacy. They'll be labelled that way everywhere.
4. **Scope.** This is a large build. Phases keep it runnable, but Phases 6–8 will take several sessions. I'll keep `docs/checklist.md` current so nothing is silently dropped.
5. **Windows dev quirks.** Line endings (I'll add `.gitattributes`), file-watch hot reload inside Docker on Windows mounts (polling fallback), and native wheels. Running Python inside containers avoids most of this.
6. **Dependency versions.** I'll resolve current stable releases when scaffolding and pin them exactly (a `uv` lockfile and `package-lock.json`), rather than trusting remembered version numbers. Planned majors: FastAPI, SQLAlchemy 2.0.x, Pydantic 2, React 19, Vite 7, Tailwind 4, TanStack Query 5, React Router 7, Recharts 3.
7. **Additions to your stated stack:** arq, Radix UI, TanStack Table, the `filetype` library and `uv`. Say if you'd rather I avoid any of them.

---

### Decisions for you
- **Approve the plan,** or tell me what to change.
- **Defaults I'll use unless you say otherwise:**
  - MIT licence
  - INR as the default currency
  - Alert threshold 60
  - These five roles: Org Admin, Security Manager, SOC Analyst, Auditor, Viewer
- **Install Docker Desktop** before I start Phase 1.

Do you approve this plan, so that I start Phase 1 (git init, Docker Compose setup, backend and frontend skeletons, design tokens and the UI prototype) in this folder?
