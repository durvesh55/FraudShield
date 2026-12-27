# FraudShield

Multi-tenant fraud detection and SOC platform: FastAPI + PostgreSQL (RLS) + React.

## Start of every session

1. Read `docs/checklist.md`. It records what is done, what is next and the known problems.
2. When the user says "resume" or "continue", carry on from its "Next" list without asking for the brief again.
3. Read `docs/master-prompt.md` (the user's full specification, verbatim) or `docs/phase-0-plan.md` (approved architecture) when a task needs that detail.

Update `docs/checklist.md` after each piece of work, not only at the end: sessions can stop without warning.

## Standing decisions from the user

- All phases are approved. Build autonomously; no per-phase approval.
- 2026-12-25: the interface looked too basic. Make it modern and attractive, with 3D elements, at Claude's discretion, with a light theme by default. This overrides the restrained styling in the master prompt where they conflict.
- From the master prompt: real functionality only (no fake buttons, dead links or hardcoded metrics), and never claim a test passed unless it ran.
- Never commit secrets. Never print `backend/.env`.
- 2026-12-25: the look should be professional, like an established enterprise vendor. No floating coins on the home or sign-in page.
- 2026-12-25: use vibrant, refreshing colours (mint, cobalt and soft tints), not navy and grey. No yellow. The user likes the blue gradient band with flowing lines.
- Commit locally; push only when the user asks.

## Run locally (Windows, no Docker)

From the project root; PostgreSQL must be started again after a reboot.

```powershell
.devtools\pg\Library\bin\pg_ctl.exe -D .devtools\pgdata -l .devtools\pg.log -o "-p 5440" start
cd backend; .venv\Scripts\python.exe -m uvicorn app.main:app --port 8020
cd frontend; npm run dev
```

App: http://127.0.0.1:5173. Sign in as `admin@meridian.example`; the password is `FS_SEED_DEMO_PASSWORD` in `backend/.env`.
Port 8000 belongs to the user's Splunk service, and 5433, 5434, 8010 and 8080 to their other projects. Leave them alone.

## Checks

- Backend, in `backend/`: `.venv\Scripts\python.exe -m pytest` and `.venv\Scripts\python.exe -m ruff check .`
- Frontend, in `frontend/`: `npm run build`, `npm test`, `npm run e2e` (e2e serves `dist`, so build first; it uses the test database)

## Operator commands

`backend/scripts/manage.py` creates organizations, imports accounts and resets two-factor sign-in; `backend/scripts/seed_demo.py` creates the demo data. See `docs/deployment.md`.
