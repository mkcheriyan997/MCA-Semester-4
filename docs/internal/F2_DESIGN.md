# F2 design — database, authentication, authorization, audit

_2026-12-09. Development build; no compliance or production-readiness claim. Requirement IDs: see
`F2_SCOPE_REGISTER.md`._

## 1. Database

### Roles
| Role | Use | Attributes |
|---|---|---|
| `ethiclens` (owner) | Alembic migrations, CLI (`app.cli`), test fixtures | Superuser in the local dev container only. Production must use a non-superuser owner (F9) |
| `ethiclens_app` (runtime) | The API (`settings.database_url`) | LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT; password from `ETHICLENS_DB_APP_PASSWORD`; created/updated by migration 0004; **no DELETE on any table**; reference tables read-only |

### Migrations (additive; 0001 untouched)
| Rev | Content |
|---|---|
| 0001 | pgvector (F1) |
| 0002 | 19 tables: identity, governance, minimal synthetic fixtures, audit |
| 0003 | Reference data: 20 permissions, 15 roles, 50 role-permission rows, 14 record classes (RET-01..RET-14) |
| 0004 | Runtime role, grants, RLS policies, helper functions, audit triggers + hash chain |
| 0005 | FR-IAM-01 role-separation constraint triggers (HoI ⟂ EC appointment) + SECURITY DEFINER boolean checks |

Verified on disposable databases (`ethiclens_t_<hex>`, created/dropped per test): fresh upgrade, model
parity (`alembic check`), downgrade to 0001 (only `alembic_version` left, pgvector kept), re-upgrade, and
upgrade from the F1 baseline. Dev DB upgraded 0001→0005 (`evidence/F2/dev_db_*`).

### Entities (normalized)
- **Identity**: `users` (email normalised + unique, Argon2id hash, status `invited|pending_verification|active|suspended|disabled`, lockout counters), `roles`, `permissions`, `role_permissions`, `user_sessions` (HMAC token + CSRF hash, idle/absolute expiry, MFA verified time, revocation reason), `mfa_enrollments` (AES-GCM secret, last used step), `mfa_recovery_codes` (HMAC hash, used_at), `account_tokens` (purpose, HMAC hash, expiry, used_at).
- **Governance**: `institutions` (time zone), `ethics_committees`, `institution_memberships`, `role_assignments` (scope institution/committee/study, validity window, agreement date, grant/revoke who/when/why), `appointments` (category, affiliation, appointing authority, letter reference, ToR reference, term, status history, agreement date).
- **Fixtures (synthetic only, CHECK)**: `studies`, `review_assignments` (bound to the reviewer's appointment), `conflict_declarations`.
- **Audit**: `governance_audit_trail` (RET-12, hash chain), `security_log` (RET-01), `record_classes`.

Tenant integrity: child tables carry `institution_id` and composite foreign keys
`(institution_id, parent_id)` so a row cannot reference another institution's committee/member/study.
CHECK constraints: no self-grant, no self-appointment, no self-assignment, appointment term order,
non-blank letter reference, automatic disposal disabled.

### Row-level security
Transaction-local settings applied by an `after_begin` hook on every session transaction (`set_config(...,
true)`): `ethiclens.user_id`, `ethiclens.tenant_ids` (institutions with an **active** membership),
`ethiclens.platform` (`on` only for an MFA-verified platform admin). With no context, tenant tables return
no rows. The platform flag exposes governance **metadata** (institutions, committees, memberships,
institution-admin/HoI role assignments) — never appointments, studies, assignments or conflicts.
`users` is not RLS-scoped (needed for login and invitation de-duplication); API responses expose user
data only through tenant-scoped joins. Verified: runtime role cannot disable RLS (`row_security=off`
errors), cannot `SET ROLE`, cannot change policies or reference data; settings do not leak across pooled
connections (pool size 1 test).

## 2. Authentication
- Passwords: Argon2id (t=3, m=64 MiB, p=4; production minimum enforced by settings validator), ≥12
  characters, may not contain the email local part; rehash on login when parameters change; constant-ish
  time for unknown users (dummy verify).
- Login: one generic 401 message for wrong password / unknown account / locked account; status-specific
  403 (unverified, not activated, suspended, disabled) **only after a correct password**. Limits:
  30/5 min per IP, 5/15 min per account (in-process), persistent lockout after 10 counted failures for 15 min.
- Sessions: server-side; 32-byte random token in an HttpOnly, SameSite=Strict cookie (`__Host-` prefixed
  and Secure when `ETHICLENS_COOKIE_SECURE=true`); idle 30 min (sliding), absolute 12 h; rotated after MFA
  verification, MFA enrolment and password change; revoked on logout, password change/reset (others/all),
  suspension/disablement, MFA attempt exhaustion.
- **HTTP-cookie exception**: `COOKIE_SECURE=false` is accepted only when `ENVIRONMENT` is `development`/`test`
  **and** the request Host is loopback; production settings refuse `cookie_secure=false`.
- CSRF: per-session token (readable cookie, echoed as `X-CSRF-Token`, compared to its HMAC) + Origin/Referer
  allow-list for every state-changing request, including anonymous ones (login, reset…).
- Account tokens: single use (atomic UPDATE … RETURNING), only the newest per purpose valid; activation 72 h,
  email verification 24 h, reset 30 min. Delivered as `#/route?token=` (fragment: not sent to servers or
  logged); the SPA scrubs it from the address bar.
- MFA: TOTP for every staff role (and anyone enrolled); ±1 step drift; replay of the same/older step refused;
  5 attempts per session; 10 recovery codes shown once; regeneration requires the password.
- Bootstrap: `python -m app.cli bootstrap-admin --email … --name …` — explicit, refused when an active
  platform admin exists, creates an **invited** account (no password) and emails a single-use activation
  link via Mailpit. No default credentials anywhere.
- Mail: development settings refuse non-loopback SMTP hosts (Mailpit only).

## 3. Authorization (ENG-08)
`decide(subject, permission, scope…)` in `app/engines/authz/policy.py` is pure (facts in, decision out; clock
injected). Order: unknown permission → account active → MFA → effective grants holding the permission →
scope match. Effective grants come from (a) active role assignments inside their validity window whose
institution has an active membership, (b) **appointments**: category → derived EC role, valid from 00:00 on
the start date until 23:59 institution time on the end date, renewal recorded before expiry keeps
continuity. Study scope adds: tenant, recusal (overrides everything except declaring a conflict), owner
rule (`study.owner.read`), committee match, confidentiality agreement for confidential permissions,
assignment bound to the same appointment (chair and member secretary are committee-wide), study-scoped
expert engagement. `study.vote.cast` is eligibility only (no voting in F2).

Escalation rules (API): a role is grantable only through its `granted_via` channel — platform roles
(`institution_admin`, `head_of_institution`) by platform admins, institution roles by institution admins,
EC roles **only** by recording an appointment (HoI), study engagements by the Member Secretary;
`platform_admin` only through the bootstrap CLI. No self-grant / self-revoke / self-appointment /
self-suspension / self-assignment. Denials are audited (governance + security log) in an independent
transaction. Foreign rows hidden by RLS answer 404 exactly like non-existent ids.

## 4. Audit and retention
- `governance_audit_trail`: who (user + roles at the time), what, outcome (success/denied/failure),
  institution/committee, object, sanitised details, correlation id; server time; `chain_seq` + SHA-256 chain
  (`governance_audit_verify()` returns the first broken entry). Statement-level triggers reject
  UPDATE/DELETE/TRUNCATE even for the owner; inserts use no RETURNING (runtime role may append entries it
  cannot read).
- `security_log`: authentication/session/CSRF/rate-limit/denial events, IP (validated) and user agent.
- `audit.sanitize()` redacts keys containing password/secret/token/recovery/csrf/cookie/otp/totp/authorization
  and bounds sizes; tests assert passwords, session/CSRF tokens and TOTP secrets never appear in logs, audit or
  security tables.
- Retention: `evaluate_disposal()` evaluates a record class only; nothing is deleted; automatic disposal is
  disabled by a CHECK constraint until qualified review.

## 5. Known limitations (carried to later checkpoints)
1. Rate limiting is per process (in memory); multi-instance deployment needs a shared store (F9).
2. The audit hash chain detects tampering only by someone who can bypass triggers (superuser); an external
   anchor (periodic signed export) is not implemented.
3. Dev owner role is a superuser; production owner/runtime separation must be reviewed (F9).
4. `users` table is global (not RLS-scoped) by design; covered by API-level scoping.
5. Lockfiles pin versions but not hashes.
6. Appointment lifecycle is partial (no letter upload, training, SOP maximum term, reminders, grace period).
