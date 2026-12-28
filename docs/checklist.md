# FraudShield progress

Last updated: 2026-12-28. Update this file after each piece of work.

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
- [x] 9. Deployment files and documentation. The first CI run on GitHub (2026-12-26) built the images and started the whole Compose stack successfully. Docker is not installed on this laptop

## Next

1. Free demo (the user asked on 2026-12-27, instead of a paid server). `deploy/share.py` shares a separate copy from this laptop through a Cloudflare quick tunnel; see `docs/deployment.md`. Tested with `--local`: sign-in, visitor accounts and separation from the development data work. It runs with `FS_ENV=demo` (strict like production, but without Redis), listens on this computer only, and takes visitor addresses from Cloudflare's header. Also tested through the public link. `deploy/demo.sh` is the paid-server route and passed its first real run in CI.
1b. Free hosting on Render and Neon is live since 2026-12-27: https://fraudshield-demo-dycf.onrender.com (Neon in Singapore, `render.yaml`, `deploy/hosted.py`; see "Free hosting" in `docs/deployment.md`). Checked from outside: sign-in, main pages, security headers, the API documentation is off, visitor addresses are right, a false `X-Forwarded-For` is ignored and a false `CF-Connecting-IP` is refused by Cloudflare. Deploys are manual in Render. After a push with a migration, also run `hosted.py load --replace`.
2. Dependency updates: the history rewrite on 2026-12-27 closed every Dependabot pull request, and their branches were deleted at the user's request. Dependabot may not offer those versions again, so review them by hand: SQLAlchemy 2.1, @hookform/resolvers 7, lucide-react 1, TypeScript 7, React 19.3 (react and react-dom together), uv 0.14, Node 26. Python 3.15 is outside `requires-python`.
3. Upgrade Pillow when GHSA-rr9w-vmjp-9cg9 has a fixed release, and remove the exception from `.github/workflows/ci.yml`. Checked 2026-12-27: 13.0.0 is still the newest.
4. Try a full deployment with an email provider, following `docs/deployment.md`.

Done on 2026-12-25 after phase 9: two-factor sign-in, password reset, organization registration, account import and sample accounts in the web app. Systems send events with API keys (Organization page). An organization can require two-factor sign-in (Organization page). Emailed invitations replaced direct user creation, which had become unsafe once strangers could register (F-08 in `docs/security.md`). Local emails land in `backend/data/outbox`.

Done on 2026-12-27: Fraud Network (`/network`, `app/repositories/network.py`), rule backtesting (`app/services/backtest.py`, "Try on past events" on the Fraud Detection page) and a ninth scenario, `mule_ring`, which stays under every limit so that only the network shows it. Things shared by more than 25 customers are left out of the network and counted. A backtest reads at most 50,000 events, plus as many devices and payees, and two run at once across all organizations. On the demo data its replay gives the recorded score for 99.6% of events.

Done on 2026-12-28: Explore the demo, a view-only sign-in without a password for visitors (`POST /auth/demo`, `FS_DEMO_VISITOR_EMAIL`, tests in `tests/security/test_demo_visitor.py`). Off unless configured; the Render image turns it on. A demo session is marked in its tokens and rechecked on every use, so closing the demo or changing the role ends it. The hosted demo shows it only after a push and a Manual Deploy in Render. No migration, so Neon needs no reload.

Not built, and worth offering: recording which API key sent each event, limiting keys to network addresses, passkeys, malware scanning of evidence.

The repository is public: `durvesh55/FraudShield`. Later commits are local until the user asks for a push. A push of the whole history needs `git -c http.postBuffer=104857600 push`.

Local ports moved on 2026-12-27 to 5440 (PostgreSQL) and 8020 (API), because the user's other projects hold 5433, 5434 and 8010.

## Test status

| Check | Last result |
|---|---|
| Backend `pytest` | 296 passed, 2026-12-28 |
| Backend `ruff` | Clean, 2026-12-28 |
| Frontend build and unit tests | Build passes, 11 passed, 2026-12-28 |
| Browser tests | 25 passed, 2026-12-28. Earlier, the API key test was flaky (scanned a dialog while it faded in); fixed, then 6 of 6 repeats passed |
| Production build behind Caddy | All 14 pages load, no policy violations, 2026-12-25 |
| Database backup and restore | Rehearsed on a throwaway PostgreSQL 17; data, policies and grants identical, 2026-12-25 |
| Email over SMTP | Delivered to a local test server without TLS; refuses a server that lacks TLS when TLS is required. Not tried with a real provider, 2026-12-25 |
| GitHub Actions on `main` | All four jobs passed, 2026-12-27, including the real run of `deploy/demo.sh` |

## GitHub page

Rebuilt on 2026-12-27 at the user's request. The README leads with the live demo and three screenshots in `docs/images`, taken from the seeded demo data; retake them when those screens change. Its test counts and date need an update when the suites change. `docs/images/social-preview.png` must be uploaded by hand under Settings, because GitHub has no API for it.

## Interface design

- Tokens are in `frontend/src/styles.css`. Display type is Red Hat Display; body type is Inter.
- The user rejected a hero of floating coins, then a plain page as "very basic", then asked for vibrant, refreshing colours. The home page is a full enterprise landing page in blocks of colour: mint hero, tinted feature tiles, and the blue `--band` with flowing lines (`Streams`), which the user singled out as the part they like. They disliked yellow, so amber appears only for Medium risk. Red, orange and amber are reserved for risk.
- 2026-12-27: the user asked for a different concept than coins on Command Center too. `frontend/src/scene/` now draws an activity skyline: one tower per weekday and hour from `activity_by_hour` in `/fraud/dashboard`, height is transactions, colour is risk. The simulator uses the same scene with one tower per scored event. Do not bring coins back.
- The sidebar is cobalt in the light theme (`.rail`). On cobalt or mint use the `onBand` button variant; colour overrides through `className` lose to the base style.
- The scene is decorative and hidden from screen readers, so its numbers must always be written beside it. It loads separately, pauses off screen, stays still for reduced motion, and drops to a still picture on slow graphics.
- The home page is `frontend/src/features/home.tsx` and `home-sections.tsx`, at `/`. Its takeover story, access table and the two `public/home-*.webp` screenshots come from the seeded demo data; keep them truthful if scoring changes, and retake the screenshots if the app's colours change.
- Light is the default theme (the user asked for it on 2026-12-25). Dark is one click away in the header.
- Everything around it stays quiet. Severity is never shown by colour alone.
- Browser tests freeze if the laptop sleeps during a run; rerun them before believing a timeout.
- If styles look stale after installing a font or package, restart `npm run dev`.
