# Security review

Reviewed 2026-12-25 against commit `15e5e16`. The review was done by the same author as the code (an AI coding assistant), by reading the source and running attacks against a local instance. It is not an independent penetration test. Get one before handling real customer data.

## Summary

| ID | Finding | Severity | Status |
|---|---|---|---|
| F-01 | Uploads were read to disk before sign-in was checked, with no size limit | Medium | Fixed |
| F-02 | The incident timeline showed evidence file names to roles that may not see evidence | Medium | Fixed |
| F-03 | A signed-out session kept working for up to 10 minutes | Medium | Fixed |
| F-04 | The current password could be guessed without limit when changing it | Medium | Fixed |
| F-05 | A refused or high-risk payment taught the system to trust the attacker's device | Medium | Fixed |
| F-06 | Parallel sign-in guesses got past the lockout | Medium | Fixed |
| F-07 | A wildcard CORS origin was accepted together with credentials | Low | Fixed |
| F-08 | Admins could create accounts for addresses they do not own, and learn which have accounts | Medium | Fixed |
| F-09 | The account import checked its row limit only after building every row | Medium | Fixed |
| D-01 | Pillow 13.0.0 can crash in a function FraudShield does not use | Low | Pending: no fixed release exists |

No Critical or High findings. F-08 and F-09 were found by an automated review of commit `5848e49`; their tests are in `backend/tests/security/test_account_access.py`. The other fixes have regression tests in `backend/tests/security/test_hardening.py`. Twelve of its thirteen tests failed on the code from before the fixes; the other covers upload validation that already worked and had to keep working.

## Findings

### F-01 Unauthenticated, unlimited uploads

- **Severity:** Medium
- **Affected file:** `backend/app/api/v1/cases.py:200`, `backend/app/main.py:44`
- **Description:** The upload form was a route parameter, so the framework stored the whole body in temporary files before the permission check ran. The 25 MB limit was applied only afterwards.
- **Evidence:** An anonymous request was refused with 401, but only after its entire body had been read.
- **Impact:** Anyone who could reach the API could fill its temporary disk.
- **Fix:** `BodyLimitMiddleware` stops reading at the limit, whether or not the client declares a length: 2 MB for ordinary requests, and the upload limit plus 64 KB for evidence. The handler reads the form only after authorization.
- **Test result:** Passed: anonymous upload refused unread, oversized upload stopped at the limit, large JSON refused, field validation unchanged.
- **Status:** Fixed

### F-02 Evidence names in the timeline

- **Severity:** Medium
- **Affected file:** `backend/app/services/incidents.py:263`
- **Description:** The timeline is built from the audit log and included `evidence.*` entries for every reader.
- **Evidence:** A Viewer, who has no `evidence:read` permission, received file names through `GET /incidents/{id}/timeline`.
- **Impact:** File names can identify customers or reveal the state of an investigation.
- **Fix:** Evidence entries are left out unless the caller holds `evidence:read`.
- **Test result:** Passed.
- **Status:** Fixed

### F-03 Access tokens outlived their session

- **Severity:** Medium
- **Affected file:** `backend/app/services/auth.py:157`, `backend/app/api/deps.py:83`
- **Description:** Revoking a session stopped token refresh, but not the access token already issued.
- **Evidence:** After a session was revoked, its access token still returned 200.
- **Impact:** Someone signing out a stolen session remained exposed until the token expired.
- **Fix:** Tokens carry a session id. Sign-out, revocation, password change and refresh-token reuse all block that id in Redis for the token's lifetime.
- **Test result:** Passed for revocation and password change.
- **Status:** Fixed

### F-04 Unlimited current-password guesses

- **Severity:** Medium
- **Affected file:** `backend/app/services/auth.py:217`
- **Description:** Change-password checked the current password without a lockout or an audit entry.
- **Evidence:** Repeated wrong guesses were all evaluated.
- **Impact:** A stolen ten-minute token could be turned into the permanent password.
- **Fix:** Five wrong attempts lock the action for 15 minutes, and each is audited. The counter is separate from sign-in, so a stolen token cannot lock the owner out.
- **Test result:** Passed.
- **Status:** Fixed

### F-05 Learning trust from the attack

- **Severity:** Medium
- **Affected file:** `backend/app/services/ingestion.py:174`
- **Description:** Any payment recorded its device as known for that account, even one that failed or scored as high risk.
- **Evidence:** A device used only in a failed payment no longer triggered the new-device rule a day later.
- **Impact:** An attacker could reduce later scores by probing first.
- **Fix:** Devices are learned only from completed payments that scored LOW or MEDIUM.
- **Test result:** Passed for failed and for high-risk payments.
- **Status:** Fixed

### F-06 Parallel guesses outran the lockout

- **Severity:** Medium
- **Affected file:** `backend/app/core/rate_limit.py:23`
- **Description:** Failures were counted after the password check, so simultaneous guesses all saw an unlocked account. Counters and their expiry were also set in two separate steps.
- **Evidence:** 15 of 15 parallel guesses were evaluated against a limit of 5.
- **Impact:** Faster password guessing. A crash between the two steps could also leave a counter that never expired.
- **Fix:** Attempts are counted before the password is checked, and the counter and its expiry are set in one transaction. Password hashing runs in a worker thread so it cannot stall other requests.
- **Test result:** Passed.
- **Status:** Fixed

### F-07 Wildcard CORS

- **Severity:** Low
- **Affected file:** `backend/app/core/config.py:73`
- **Description:** `FS_CORS_ORIGINS=["*"]` was accepted although credentials are allowed. No origin is allowed by default.
- **Evidence:** The setting loaded without an error.
- **Impact:** One configuration mistake would let any website read signed-in responses.
- **Fix:** The API refuses to start with a wildcard origin.
- **Test result:** Passed.
- **Status:** Fixed

### F-08 Accounts created for other people's addresses

- **Severity:** Medium
- **Affected file:** `backend/app/api/v1/admin.py`
- **Description:** An admin created users directly and chose their first password. That was reasonable while an operator vetted every organization, but registration lets a stranger become an admin.
- **Evidence:** By reading: `POST /users` created the account at once and answered 409 for an address already in use.
- **Impact:** Someone could claim an address before its owner did, or test which addresses have accounts.
- **Fix:** Admins send invitations instead. The account is created when the invited person opens the emailed link and chooses a password. The admin sees the same answer for every address outside their organization. Invitations expire after 3 days, can be cancelled, stop working if the inviter loses admin rights, and are limited per organization and per address.
- **Test result:** Passed.
- **Status:** Fixed

### F-09 Import limit applied too late

- **Severity:** Medium
- **Affected file:** `backend/app/services/organizations.py`
- **Description:** The whole CSV became a list of rows before the 10,000-row limit was checked, and the number of columns was not limited. Each row holds an entry for every column.
- **Evidence:** By reading. It was not exploited.
- **Impact:** An admin's 1.5 MB file with a very wide header and many short rows could use up the server's memory.
- **Fix:** At most 50 columns, checked before any row is read; reading stops one row past the limit; parsing runs in a worker thread.
- **Test result:** Passed: a 100,000-column file is refused with no rows read, and a 200,000-row file stops at row 10,001.
- **Status:** Fixed

### D-01 Pillow ImageMath crash

- **Severity:** Low here
- **Affected file:** `backend/uv.lock` (installed because ReportLab needs it)
- **Description:** GHSA-rr9w-vmjp-9cg9 (CVE-2026-137940): a particular division in ImageMath crashes the process.
- **Evidence:** Reported by `pip-audit`.
- **Impact:** None found. FraudShield never calls ImageMath and never opens uploaded images.
- **Recommended fix:** Upgrade when a fixed release appears, then remove the `--ignore-vuln` flag from `.github/workflows/ci.yml`.
- **Test result:** `pip-audit` reports nothing else. `npm audit` reports 0 vulnerabilities.
- **Status:** Pending

## Added after the review

Password reset, two-factor sign-in, organization registration and API keys were added later on 2026-12-25. Tests are in `backend/tests/security/test_account_access.py` and, for API keys, `test_api_keys.py`.

| Risk | Control |
|---|---|
| Learning who has an account | The same answer for every address; the work happens after the response |
| Stealing or reusing a link | Random 256-bit token, single use, 30 minutes for resets and 24 hours for registration. Only its hash is stored. It travels after the `#`, which browsers do not send to servers |
| Poisoned links | Addresses in emails come from configuration, never from the request |
| Flooding a mailbox | Three messages an hour per address, and a limit per network address |
| Registering someone else's address | Nothing is created, and no password is chosen, until the emailed link is opened |
| A reset used to skip the second factor | Two-factor sign-in stays on. All sessions end, and the owner is told by email |
| Guessing or replaying a code | Five attempts, then a 15-minute lock across all sign-in attempts. Each code works once |
| A stolen session changing two-factor settings | The password is required to turn it on; the password and a code to turn it off |
| Members ignoring the two-factor rule | Checked on every request, including sessions already open. Until they set it up, only their profile, the setup itself and sign-out work |
| A leaked API key | It can only send events: a test tries it on every other route. Only its hash is stored, log messages mask it, and it can expire or be revoked at once |
| Naming another organization in an API key | The key contains its organization's id, but nothing is trusted until the hash of the whole key matches in that organization |
| A leaked database | The shared secret is encrypted with a key kept outside the database and tied to the user. Recovery codes are stored as hashes |

## All 30 audit categories

"Checked" means the control was found in the code and, where a test is named, exercised by it.

| # | Category | Result | Basis |
|---|---|---|---|
| 1 | Broken access control | Fixed F-02; otherwise checked | Permission on every route; `test_permission_matrix`, `test_every_route_needs_a_token` |
| 2 | IDOR / BOLA | Checked | `test_idor_every_object_of_another_tenant_is_404` |
| 3 | Exposed API keys | Checked | No third-party keys exist. FraudShield's own keys are stored as hashes and shown once. `.env` files are git-ignored |
| 4 | Price manipulation | Not applicable | Nothing is sold |
| 5 | Negative quantity | Checked | Payment amounts must be above zero (`backend/app/schemas/events.py:15`) |
| 6 | Fake payment | Not applicable | FraudShield records payments and never executes them |
| 7 | Coupon and reward abuse | Not applicable | No such feature |
| 8 | Privilege escalation | Checked | The role is re-read from the database on each request; `test_role_in_the_token_is_not_trusted` |
| 9 | Authentication and OTP bypass | Fixed F-04, F-06 | Two-factor codes are never stored, and customers' OTP codes have no field to go in |
| 10 | Prompt injection | Not applicable | No language model is used |
| 11 | Cross-site scripting | Checked | React escapes output; there is no raw HTML; the content security policy allows scripts from the site itself only, and all 14 app pages ran under it without violations |
| 12 | Malicious file upload | Fixed F-01; otherwise checked | Type allow-list matched to content, random storage names, private folder. No malware scan |
| 13 | Environment variable exposure | Checked | The web build uses no secrets; API errors hide details |
| 14 | SQL injection | Checked | Bound parameters throughout; sort columns come from an allow-list |
| 15 | JWT vulnerabilities | Fixed F-03 | Algorithm, issuer, audience and expiry are enforced; forged tokens are tested |
| 16 | Rate limits and denial of service | Fixed F-01, F-06 | No load test was run. Volumetric attacks need protection in front of the server |
| 17 | RLS bypass | Checked | `test_every_table_with_an_organization_has_forced_rls`, `test_runtime_role_has_no_way_around_rls`, `test_raw_sql_sees_only_the_current_tenant` |
| 18 | Predictable tokens | Checked | Tokens come from `secrets`; `random` appears only in the simulator and demo seed |
| 19 | CSRF | Checked | Bearer header for the API; strict same-site cookie plus CSRF header for refresh |
| 20 | CORS | Fixed F-07 | Off unless exact origins are configured |
| 21 | SSRF | Not applicable | The server fetches no URLs |
| 22 | Session management | Fixed F-03 | Refresh tokens rotate, and reuse ends the session |
| 23 | OAuth / SSO | Not applicable | Not implemented |
| 24 | Prototype pollution | Checked by reading | No deep merge of user input; `npm audit` clean |
| 25 | ReDoS | Checked by reading | Patterns are simple and inputs are length-limited |
| 26 | WebSocket hijacking | Not applicable | Live updates use an authenticated HTTP stream |
| 27 | Template injection | Not applicable | No template engine; report text is escaped |
| 28 | Dependencies | D-01 pending | `pip-audit`, `npm audit`; both also run in CI |
| 29 | Mass assignment | Checked | Request models reject unknown fields (`backend/app/schemas/common.py:16`) |
| 30 | Misconfiguration | Checked | Unsafe production settings are refused at start. Container settings were reviewed, and the stack starts with them in CI; nobody has tried to break out of a container |

## Known limits

- Two-factor sign-in is optional unless an organization requires it. When it is required, someone who steals the password of a person who has not set it up yet can set it up first. There is no single sign-on.
- Authenticator codes can be phished by a fake site that passes them on at once. Passkeys would prevent this.
- Someone who knows a password can lock its owner out of the second step for 15 minutes.
- With registration open, nobody verifies that a person belongs to the organization they name.
- Whoever controls a person's mailbox can reset their password, unless two-factor sign-in is on.
- Whoever holds an API key can send false events for that organization until the key is revoked. Events do not record which key sent them, and keys are not restricted by network address.
- Anyone who knows an email address can lock that account for 15 minutes with five wrong passwords.
- An address that already has an account cannot join a second organization by invitation. Its owner is told by email; the inviting admin is not.
- Uploaded files are not scanned for malware. Treat downloads as untrusted.
- A successful sign-in that scores as low risk makes a device familiar after a day, even if an attacker made it.
- Rules look back from each event's own time. An event that arrives late does not change the score of events already assessed.
- `users` and `refresh_tokens` belong to no single organization, so they are protected by application code and table grants, not row-level security.
- Removing the newest audit entries cannot be detected from the table alone. Record `head_hash` from `GET /audit-logs/verify-chain` in another system regularly.
- An open simulator stream is authorized when it starts, not again while it runs.
- The database owner and the server's administrator can read and change everything.

## Pre-deployment checklist

| Item | State |
|---|---|
| All API endpoints have appropriate authorization | Done |
| Resource ownership is validated | Done |
| No confidential API keys are exposed | Done |
| Prices and payments are verified server-side | Not applicable |
| Authentication and OTP systems are secured | Done; an organization can require two-factor sign-in |
| User inputs are validated on the backend | Done |
| Database queries are protected against injection | Done |
| File uploads are securely handled | Done; no malware scan |
| JWT and session security is implemented | Done |
| Rate limiting and resource protection are enabled | Done; not load tested |
| Database access policies are verified | Done |
| AI tools have restricted permissions | Not applicable |
| Dependencies are scanned for vulnerabilities | Done; D-01 open |
| Production configurations are hardened | Written; not run in containers |
| Security regression tests have passed | Done: all 261 backend tests passed on 2026-12-25 |

Before going live, also: commission an independent test, run the container stack once in staging, rehearse a restore from backup, and send logs to a system that alerts on them.

## Reporting a vulnerability

Report it privately to the maintainer, not in a public issue. Include the steps to reproduce it and leave out real customer data.
