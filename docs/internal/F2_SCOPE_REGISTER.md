# F2 scope register — database foundation, authentication and authorization

_Created 2026-12-09 (Claude Code, Opus 5.5). Source of IDs: SA-4b Delta workbook/CSVs in
`~/EthicLens-References` (read-only). No IDs were invented; S0–S3 allocations are quoted, not changed._

**Reading this register.** "Implemented" means an engineering control exists in this development build
with automated tests. It does **not** mean the underlying requirement is satisfied, validated, or that
EthicLens complies with any law or guideline. Every rule below stays inactive for institutional use until
the activation dependency is met (qualified review; institutional decision where noted).

Basis classes (kept distinct, as the sources do):
- **PR** — proposed requirement (SA-4b marks the control `[PROPOSED]`).
- **ES** — engineering safeguard / security baseline (not a legal claim).
- **CS** — current statutory obligation named in the sources (e.g. IT Act / CERT-In rows).
- **FO** — future obligation (e.g. DPDP rules with future commencement).
- **IP** — institutional policy / SOP decision required.

Status: **I** implemented for F2 scope · **P** partial (named parts deferred) · **D** deferred.

## Security controls (D_Security, Security_Privacy, D_Engines)

| ID | What the source asks (abridged) | Class | F2 status | What exists / what is deferred | Evidence | Activation dependency |
|---|---|---|---|---|---|---|
| DSEC-01 | MFA for all staff roles; RBAC + assignment + recusal (ENG-08); least privilege | ES/PR | **I** (foundation) | TOTP MFA required for all `is_staff` roles (researcher exempt unless enrolled); deny-by-default policy engine; RLS tenant isolation; no DELETE grants | `test_f2_authz.py`, `test_authz_policy.py`, `test_staff_must_complete_mfa_before_access` | Review of role→permission catalogue (migration 0003) against the institutional permission matrix (FR-IAM-03 "Batch 4D") |
| ENG-08 | Permission & recusal engine: RBAC + assignment + COI recusal; recused members cannot see confidential AI/consolidated outputs | ES | **P** | Pure engine `app/engines/authz/policy.py` (permission, scope, appointment validity, assignment, recusal, agreement). AI/consolidated outputs do not exist yet → that part deferred to F5/F6 and must call the same engine | `test_study_access_matrix`, `test_recusal_overrides_committee_wide_role` | As DSEC-01 |
| SEC-01 | Confidentiality of EC documents; recused members excluded from item documents and votes | PR | **P** | Study-level confidential access requires appointment/engagement + assignment (or chair/member secretary) + no recusal. Votes not implemented (F6/F8); `study.vote.cast` is eligibility-only | `test_study_access_matrix` | Qualified review |
| SEC-02 | Designated persons retrieve records; access logged | PR | **P** | Every confidential/owner study access and every denial is written to the governance audit trail; records repository deferred | `test_denials_are_audited`, `study.accessed` entries | Qualified review |
| SEC-05 | Confidentiality agreement before access | PR | **P** | Gate on agreement date recorded on the appointment / expert engagement → 403 `confidentiality_agreement_missing`. Secretariat staff hold no confidential permission in F2; training prerequisite deferred | `test_confidentiality_agreement_required` | Agreement text and training rule (IP) |
| SEC-14 | 2FA for reviewers/admins (basis "Proposed") | PR | **I** | RFC 6238 TOTP, ±1 step, replay protection, 10 single-use recovery codes (HMAC-hashed), AES-256-GCM secret at rest, attempt limit | `test_totp_replay_rejected`, `test_enrollment_flow_and_single_use_recovery_codes` | — |
| SEC-17 | Segregation of finance data from review content | PR | **P** | `finance_officer` role exists with **no** permissions; no finance data in F2. Separate schema/roles deferred (F8) | role catalogue | F8 design |
| SEC-19 | Appointment-derived authorisation evaluated on each request | PR | **I** | EC roles are never stored as grants; derived from active appointments on every request; revocation/suspension effective on the next request | `test_appointment_revocation_effective_on_next_request`, `test_expiry_boundary_*` | — |
| SEC-20 | Recusal isolation (documents, AI findings) | PR | **P** | Recusal overrides every role (incl. chair) except conflict declaration; declaring withdraws active assignments. AI findings deferred | `test_recusal_*`, `test_member_secretary_assignment_rules` | — |
| SEC-23 | Protect research data/EC records (RBAC, encryption, immutable audit, backups, DLP) | PR | **P** | RBAC + RLS + immutable hash-chained audit. Encryption at rest, backups/restore drill, DLP deferred (F9) | `test_f2_database.py` | F9 deployment decisions |
| SEC-24 | Recusal isolation incl. AI outputs, discussion, votes, notifications | PR | **D** | Hook exists (recusal in engine); the protected objects do not exist yet | — | F5/F6 |
| SEC-28 | Output encoding of user-supplied values in every view | PR | **P** | React text rendering only; plain-text emails; hostile-name e2e and Vitest checks. Letters/PDF/exports not yet built | `renders hostile text as literal text`, e2e invite test | — |
| SEC-29 | No unsafe DOM sinks; CSP enforced | PR | **P** | ESLint bans `dangerouslySetInnerHTML`, `innerHTML/outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, web storage; strict CSP meta in production build; API sends `default-src 'none'` CSP. Reverse-proxy CSP header deferred (F9) | `eslint.config.js`, `vite.config.ts`, `lifecycle.txt` headers | F9 proxy config |
| DSEC-03 | Separate governance audit trail (RET-12) and infrastructure security logs (RET-01) | ES/CS | **I** (separation) / **P** (retention) | Two tables, two writers, two record classes; append-only (statement-level triggers, no DELETE grant); governance chain `governance_audit_verify()` | `test_governance_and_security_logs_are_separate`, `test_audit_stores_are_append_only_even_for_owner`, `test_hash_chain_detects_tampering` | Retention periods: OI-SA4-05, OI-SA2b-01 |
| DSEC-11 | Record-class retention RET-01..RET-14 | CS/FO/IP | **P** | `record_classes` seeded from Retention_Policy; `evaluate_disposal()` interface only; `automatic_disposal_enabled` forced false by CHECK; **nothing is ever deleted** | `test_retention_interface_never_deletes` | Qualified legal review; OI-SA4-05, OI-SA2b-01 |
| DSEC-12 | Time synchronisation; time zone recorded | CS | **P** | All audit/security timestamps set by the database (`now()`, timestamptz UTC); institution time zone stored and used for appointment expiry. Host NTP/NIC traceability is a deployment matter (F9) | DB triggers in 0004 | F9 |

## Functional requirements (allocation quoted from the allocation CSV; unchanged)

| ID | Alloc. | Requirement (abridged) | Class | F2 status | What exists / deferred | Evidence |
|---|---|---|---|---|---|---|
| FR-IAM-01 | S1 | Role-separation: incompatible pairs (e.g. HoI as EC member/Chair) rejected | PR (source-derived) | **P** | HoI ⟂ EC appointment enforced in API **and** by DB constraint trigger (migration 0005). Appellate-vs-reviewer pair deferred (no appeals) | `test_head_of_institution_cannot_hold_ec_appointment` |
| FR-IAM-02 | S1 | No confidential content before confidentiality agreement (and training) | PR (source-derived) | **P** | Agreement gate (403). Training prerequisite deferred | `test_confidentiality_agreement_required` |
| FR-IAM-03 | S1 | Least-privilege matrix; admins cannot edit decisions/votes/minutes/reviews; all access logged | PR (source-derived) | **P** | Admins (platform/institution) hold no study, review or vote permission; platform scope sees governance metadata only (RLS). Decisions/minutes do not exist yet. Full matrix (Batch 4D) not imported | `test_admin_has_no_voting_or_review_rights`, `test_platform_admin_sees_metadata_not_confidential_records` |
| FR-APP-01-R1 | S1 | Membership only from a formally authorised appointment record | PR | **P** | Appointment requires appointing authority + letter reference (non-blank, DB check), term, recorder; HoI-only (`committee.appointment.manage`), no self-appointment, single-holder offices. Letter upload, SOP maximum-term warning deferred | `test_admin_cannot_manage_appointments_and_hoi_cannot_self_appoint`, `test_single_holder_category_overlap_refused` |
| FR-APP-06-R1 | S2 | Privileges derive from appointment; expire 23:59 institution time; grace (default 0) | PR | **P** (foundation built early because SEC-19/DSEC-01 depend on it; allocation remains S2) | Expiry 23:59 local on end date; end+1 min denies assignment/review/vote eligibility/document access; renewal recorded before expiry is continuous. Configurable grace, quorum effects deferred | `test_appointment_expires_at_2359_institution_time`, `test_renewal_recorded_before_expiry_is_continuous`, unit boundary tests |
| FR-APP-11-R1 | S2 | Subject-expert engagement record with confidentiality; access ends at item closure | PR | **P** | Study-scoped `external_expert` engagement: Member Secretary only, ≤180 days, agreement date required, never votes. Item-closure end deferred | `test_external_expert_is_study_scoped_and_time_boxed` |
| FR-APP-15 | S1 | Separate concepts: official membership category vs system role | PR | **I** | `appointments.category` (Table 4.1 categories) → derived role (`CATEGORY_ROLE`); direct role assignments are a different table | schema 0002, `test_no_self_promotion_or_escalation` (`use_appointments`) |
| FR-APP-20 | S0 | Historical record preservation attributed to the appointment valid at the time | PR (source-mandated) | **P** | Appointments/role assignments are never deleted (no DELETE grant); status transitions keep who/when/why; revoked cannot be reinstated; audit records actor roles at the time. Meeting/decision snapshots deferred | `test_appointment_revocation_effective_on_next_request` |
| FR-APP-23 | S2 | Special invitees: default no vote, not in quorum | PR + IP | **P** (restrictive default only) | `ec_special_invitee` has no vote permission; making it configurable waits for OI-B4A-02 | role catalogue |
| FR-SCR-03 | S1 | Reviewer assignment by Member Secretary with COI; assignment record per item | PR | **P** | Assignment record per study; MS only; no self-assignment; conflicted reviewer refused; reviewer needs a valid appointment. Expertise tags/workload/availability deferred | `test_member_secretary_assignment_rules` |
| FR-MTG-04 | S2 | Per-item COI declaration and recusal | PR | **P** | Declaration recuses immediately and withdraws assignments. Meeting discussion/vote/quorum exclusion deferred | `test_member_secretary_assignment_rules` |
| FR-REC-01 | S1 | Central repository with immutable audit trail, encryption, backups | PR | **P** | Immutable audit trail only; repository/backups deferred | `test_f2_database.py` |
| FR-SEC-01 | S0 | Context-aware output encoding (SEC-28/29) | PR (security) | **P** | See SEC-28/SEC-29 | as above |
| FR-SEC-02 | S0 | Time sync and log management; RET-01 ≥180 days statutory, 1 year configured (proposed) | CS + PR | **P** | Security log RET-01 (statutory 180, configured 365 marked PROPOSED); disposal before 180 days refused; nothing auto-deleted | `test_retention_interface_never_deletes` |
| FR-PRV-07 | S0 | Security safeguards and log retention (DPDP) | FO + PR | **P** | Access control, access logging, append-only logs, no secrets in logs/DB. Encryption at rest, processor clauses deferred | `test_logs_never_contain_credentials`, `test_secrets_never_stored_in_plaintext` |
| FR-COM-10 | S0 | No confidential documents as plain email attachments; expiring links | PR | **P** (not applicable yet) | F2 emails carry only single-use, expiring account links (URL fragment); no documents exist | `mail.py` |
| FR-FIN-04-R1 | S2 | Fees separate from ethical review | PR + IP | **D** | Placeholder role only | — |
| FR-RIP-01 | S0 | Research Integrity Officer register (no self-appointment) | IP | **D** | Not in F2; the appointment pattern is reusable | — |
| FR-PRV-04 | S0 | Data-principal rights requests | FO | **D** | Not in F2 | — |

## API catalogue (D_API_Catalogue) — path deviations recorded, not silently remapped

| ID | Catalogue | F2 implementation | Status |
|---|---|---|---|
| API-001 / API-002 | GET/POST `/users` (Admin) | `GET /institutions/{id}/members`, `POST /institutions/{id}/invitations` (tenant-scoped); platform `GET /admin/users` | P (different, tenant-scoped paths) |
| API-003 / API-004 | GET/POST `/committees` (Admin, MS) | `GET/POST /institutions/{id}/committees` (create: institution admin only) | P (MS create not granted — least privilege; review) |
| API-005 / API-006 | GET/POST `/committees/{id}/members` (MS, Chair) | `GET/POST /committees/{id}/appointments` (create: HoI per stakeholder table; not MS/Chair) | P (deviation flagged for review) |
| API-037 | GET `/audit` (Admin, auditors) | `GET /institutions/{id}/audit` | P |
| API-038 | POST `/audit` (query/export) | — | D |

## Open issues touched (answers NOT assumed)

| ID | Question | F2 behaviour (restrictive default, pending answer) |
|---|---|---|
| OI-B2-06 | Read access to own past reviews after appointment expiry? | No appointment-derived access after expiry |
| OI-B4A-02 | Decision rights of special invitees | No vote, eligibility false |
| OI-SA4-05 | Retention period for RET-11/RET-12/RET-13 | `policy_status` unresolved → disposal refused |
| OI-SA2b-01 | Which record classes need the DPDP one-year minimum | RET-01 configured 365 days (PROPOSED); nothing deleted |

## Engineering entities added without a source ID (engineering safeguards, ES)
Sessions, account tokens (activation / email verification / password reset), MFA enrolments and
recovery codes, rate limiting and lockout, CSRF/Origin checks, runtime DB role + RLS, composite
same-tenant foreign keys, audit hash chain, people picker (least-privilege directory). Minimal `studies`,
`review_assignments`, `conflict_declarations` tables are **synthetic fixtures** (CHECK `is_synthetic`) for
access-control tests only — not the F6 submission model.
