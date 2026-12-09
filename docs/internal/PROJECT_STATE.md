# Project state

_Last updated: 2026-12-09 (Claude Code, Opus 5.5)_

**Current checkpoint: F2 database foundation, authentication and authorization — COMPLETE (verified);
awaiting user review before F3.** F3 (knowledge base / retrieval) has NOT started.

## What exists
- **F1 foundation** (unchanged in substance): React/Vite/Tailwind frontend, FastAPI app factory, health,
  PostgreSQL 17 + pgvector 0.8.7, Mailpit, Ollama adapter behind `AIProvider`, scripts.
- **Database** (Alembic 0001–0005): identity, governance (institutions, committees, memberships, scoped role
  assignments, appointments), synthetic study/assignment/conflict fixtures, governance audit trail
  (hash-chained) + security log, record classes. Runtime role `ethiclens_app` with RLS. See `F2_DESIGN.md`.
- **Authentication**: Argon2id, server-side sessions (HttpOnly/SameSite=Strict, CSRF + Origin), lockout and
  rate limits, email verification, invitation activation, password change/reset, TOTP MFA with recovery
  codes, suspension/disablement, explicit passwordless bootstrap CLI.
- **Authorization**: pure ENG-08 engine (`app/engines/authz`) — permission + institution/committee scope +
  appointment validity (23:59 institution time) + assignment + recusal + confidentiality agreement; audited
  denials; no self-promotion; admins without confidential/review/vote rights.
- **UI**: sign-in/MFA/activation/verification/recovery pages; role-aware authenticated shell (overview,
  profile & security, studies, people, roles, committees & appointments, audit, platform institutions/
  accounts/security log/diagnostics); explicit unauthorized / expired / disabled / service-error states.
- **Health**: public `/health/live` and `/health/ready` minimal; `/admin/diagnostics` restricted.
- **Requirement mapping**: `F2_SCOPE_REGISTER.md` (implemented / partial / deferred, with evidence).

## Not done / deliberately out of scope for F2
Knowledge ingestion, embeddings, RAG (F3); extraction (F4); HEGEA (F5); submissions/review UI and
voting/meetings (F6+); institutional workflows (F8); deployment hardening, encryption at rest, backups,
shared rate limiter (F9). Appointment lifecycle is partial (see scope register).

## Blockers
None for F2. Qualified review is required before any rule is activated institutionally (see scope
register "Activation dependency").
