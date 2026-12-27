# Threat model

What FraudShield protects, from whom, and what stops them. Findings and open limits are in [security.md](security.md).

## What matters most

| Asset | Harm if lost |
|---|---|
| One bank's data, held beside another's | Loss of confidentiality between customers |
| Evidence files | Leaked personal data; evidence that no longer proves anything |
| Audit log | Misuse that cannot be traced |
| Detection rules and thresholds | Attackers can stay just below them |
| Accounts and sessions | Everything the account may do |

FraudShield cannot move money or freeze accounts, and it never stores one-time codes, so taking it over does not give direct access to funds.

## Trust boundaries

```mermaid
flowchart LR
  B[Browser] -->|HTTPS| W[Caddy]
  S[Bank system] -->|HTTPS, events| W
  W -->|internal network| A[API]
  A -->|restricted role, RLS| P[(PostgreSQL)]
  A --> R[(Redis)]
  A --> F[/Evidence and model files/]
  O[Operator] -->|owner role| P
```

1. **Internet to Caddy.** Everything arriving here is untrusted. Caddy replaces any forwarded address the client sends.
2. **Caddy to the API.** The API trusts Caddy for the client address, so its port must never be published.
3. **API to PostgreSQL.** The API connects as a role that cannot bypass row-level security. A coding mistake in a query still returns only the current organization's rows.
4. **Operator to PostgreSQL.** Migrations and organization creation use the owner role. The web process never receives its password.

## Attackers

- An outsider without an account
- A user of one bank trying to reach another bank's data
- An insider going beyond their role, or hiding what they did
- A thief holding a stolen password, token or device
- A fraudster shaping payments to avoid detection

## Threats and controls

| Threat | Control | What remains |
|---|---|---|
| **Pretending to be someone** | | |
| Password guessing | Argon2id, lockout after 5 attempts, limit per address, optional two-factor sign-in | People who leave two-factor off, unless their organization requires it |
| Taking over an account through password reset | Single-use emailed link; two-factor stays on; owner notified | A mailbox thief, where two-factor is off |
| Posing as a bank when registering | Registration is closed by default in production | No check of the name when it is open |
| Claiming or probing someone else's address by adding them as a user | Accounts exist only after the invited person opens an emailed link; the admin sees the same answer either way | Whoever controls the mailbox can accept |
| Stolen refresh token | HttpOnly strict cookie, rotation, reuse ends the session | Works until the owner or thief next refreshes |
| Stolen API key | Sends events only; hashed, revocable, optional expiry, last use shown | False events until someone notices and revokes it |
| Forged access token | Fixed algorithm, issuer, audience and expiry | A leaked signing secret defeats this; rotate it |
| **Changing data** | | |
| Writing into another bank | Organization taken from the verified token; RLS checks on write | None known |
| Altered evidence | SHA-256 recorded at upload and checked before every download | An administrator could change both file and record |
| Altered model file | Hash checked before loading | As above |
| Repeated or replayed events | Event ids are unique per organization | None known |
| **Denying an action** | | |
| Erased or edited audit entries | Hash chain; the API's role cannot update or delete entries | Removing the newest entries needs an outside anchor |
| **Seeing too much** | | |
| Guessing ids of other banks' records | RLS returns 404 | None known |
| Role going beyond its remit | Permission on each route, role re-read on each request | Admins see everything in their organization |
| Spreadsheet formulas in exports | Leading formula characters neutralised | None known |
| Details in errors or logs | Generic errors, secrets removed from log messages | Logs contain client addresses |
| **Interrupting service** | | |
| Large bodies, request floods | Limits on size and rate | Large distributed attacks need outside protection |
| Locking out a colleague | The lock ends after 15 minutes | Accepted |
| One API process | Restarts automatically | Brief outage; simulator runs in progress stop |
| **Gaining more rights** | | |
| Changing one's own role in the token | Ignored; the database decides | None known |
| Escaping the API process | Unprivileged user, read-only filesystem, no capabilities | The stack starts with these settings in CI; escape has not been attempted |

## Evading detection

| Approach | Response | What remains |
|---|---|---|
| Probing with failed payments to make a device familiar | Failed and high-risk payments teach nothing | A low-risk successful sign-in does |
| Splitting one large transfer | Velocity and burst rules use totals over time | Slow, small transfers over weeks |
| Sending events late | Each event is scored when it arrives | Earlier events are not scored again |
| Labelling good and bad cases wrongly to spoil a model | Models never change the rule score; every resolution is audited | Model output itself could still degrade |

## Assumptions

- The host, its administrators and its backups are trusted and encrypted.
- Systems sending events are authorized by the bank and hold credentials of their own.
- Staff devices are managed; a compromised browser can act as its user.

Review this document when adding sign-in methods, outbound connections, a language model, or any action that affects a real account.
