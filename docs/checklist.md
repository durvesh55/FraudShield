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
- [x] 8. Reports, testing, hardening. Nine security findings fixed; see `docs/security.md`
- [x] 9. Deployment files and documentation. The containers and the CI workflow have never been run: Docker is not installed here and there is no git remote

## Next

1. Run `docker compose up --build` on a machine with Docker, following `docs/deployment.md`, and fix what appears.
2. When the user adds a git remote and asks for a push, watch the first CI run.
3. Upgrade Pillow when GHSA-rr9w-vmjp-9cg9 has a fixed release, and remove the exception from `.github/workflows/ci.yml`.

Done on 2026-12-25 after phase 9: two-factor sign-in, password reset, organization registration, account import and sample accounts in the web app. Systems send events with API keys (Organization page). An organization can require two-factor sign-in (Organization page). Emailed invitations replaced direct user creation, which had become unsafe once strangers could register (F-08 in `docs/security.md`). Local emails land in `backend/data/outbox`.

Not built, and worth offering: recording which API key sent each event, limiting keys to network addresses, passkeys, malware scanning of evidence.

Work is committed locally on `main`. Nothing has been pushed.

## Test status

| Check | Last result |
|---|---|
| Backend `pytest` | 261 passed, 2026-12-25 |
| Backend `ruff` | Clean, 2026-12-25 |
| Frontend build and unit tests | Build passes, 8 passed, 2026-12-25 |
| Browser tests | 21 tests: 20 passed in the full run; the API key test failed on its own selector, was corrected and passed on a rerun of `access.spec.ts`, 2026-12-25 |
| Production build behind Caddy | All 14 pages load, no policy violations, 2026-12-25 |
| Database backup and restore | Rehearsed on a throwaway PostgreSQL 17; data, policies and grants identical, 2026-12-25 |
| Email over SMTP | Delivered to a local test server without TLS; refuses a server that lacks TLS when TLS is required. Not tried with a real provider, 2026-12-25 |
| Docker images, Compose, GitHub Actions | Never run |

## Interface design

- Tokens are in `frontend/src/styles.css`. Display type is Red Hat Display; body type is Inter.
- The user rejected a hero of floating coins, then a plain page as "very basic", then asked for vibrant, refreshing colours. The home page is a full enterprise landing page in blocks of colour: mint hero, tinted feature tiles, and the blue `--band` with flowing lines (`Streams`), which the user singled out as the part they like. They disliked yellow, so amber appears only for Medium risk. Red, orange and amber are reserved for risk.
- The 3D coin scene in `frontend/src/scene/` remains on Command Center and the simulator, where each coin is a real monitored transaction. Riskier ones sit closer to the centre.
- The sidebar is cobalt in the light theme (`.rail`). On cobalt or mint use the `onBand` button variant; colour overrides through `className` lose to the base style.
- The scene is decorative and hidden from screen readers, so its numbers must always be written beside it. It loads separately, pauses off screen, stays still for reduced motion, and drops to a still picture on slow graphics.
- The home page is `frontend/src/features/home.tsx` and `home-sections.tsx`, at `/`. Its takeover story, access table and the two `public/home-*.webp` screenshots come from the seeded demo data; keep them truthful if scoring changes, and retake the screenshots if the app's colours change.
- Light is the default theme (the user asked for it on 2026-12-25). Dark is one click away in the header.
- Everything around it stays quiet. Severity is never shown by colour alone.
- Browser tests freeze if the laptop sleeps during a run; rerun them before believing a timeout.
- If styles look stale after installing a font or package, restart `npm run dev`.
