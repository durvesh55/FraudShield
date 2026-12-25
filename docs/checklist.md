# FraudShield progress

Last updated: 2026-12-25. Update this file after each piece of work.

## Phases

- [x] 0. Architecture and plan (`docs/phase-0-plan.md`)
- [x] 1. Project setup and database. Docker files are not written yet; see phase 9
- [x] 2. Authentication, users, roles, multi-tenancy
- [x] 3. Banking events, transactions, simulator
- [x] 4. Detection rules, scoring, alerts
- [x] 5. Incidents, evidence, audit log
- [x] 6. Frontend connected to the backend, redesigned with 3D, light theme by default, and given a public home page on 2026-12-25
- [x] 7. Machine learning and analytics
- [ ] 8. Reports, testing, hardening. Reports and tests exist; the security review and its documents remain
- [ ] 9. Deployment, documentation, release

## Next

1. Write `docs/security.md` and `docs/threat-model.md`. Include: rules look backward from each event's own time, so late arrivals are not re-evaluated; lockout is per email, so someone can lock another user out; removing the newest audit entries cannot be detected from the table alone.
2. Write the frontend and backend Dockerfiles, `docker-compose.yml`, `.env.example` and the GitHub Actions workflow. Docker is not installed on this machine, so these cannot be verified here; say so.
3. Write `README.md`, `LICENSE` and the deployment guide.
4. Fill or remove the empty `ml/` folders. The model code lives in `backend/app/ml`.

Nothing has been committed to git yet.

## Test status

| Check | Last result |
|---|---|
| Backend `pytest` | 200 passed, 2026-12-25 |
| Backend `ruff` | Clean, 2026-12-25 |
| Frontend build and unit tests | Build passes, 8 passed, 2026-12-25, after the redesign |
| Browser tests | 15 passed, 2026-12-25, after the redesign and home page (4.4 min) |

## Interface design

- Tokens are in `frontend/src/styles.css`. Display type is Red Hat Display; body type is Inter.
- The signature element is the 3D shield in `frontend/src/scene/`: one coin per monitored transaction (scaled down above 420), coloured by risk, with riskier ones closer to the shield. It appears on the home page and sign-in (example data), Command Center and the simulator.
- The scene is decorative and hidden from screen readers, so its numbers must always be written beside it. It loads separately, pauses off screen, stays still for reduced motion, and drops to a still picture on slow graphics.
- The home page is `frontend/src/features/home.tsx`, at `/`. Its takeover story and `public/home-alert.webp` come from the seeded demo data; keep them truthful if scoring changes.
- Light is the default theme (the user asked for it on 2026-12-25). Dark is one click away in the header.
- Everything around it stays quiet. Severity is never shown by colour alone.
- Browser tests freeze if the laptop sleeps during a run; rerun them before believing a timeout.
- If styles look stale after installing a font or package, restart `npm run dev`.
