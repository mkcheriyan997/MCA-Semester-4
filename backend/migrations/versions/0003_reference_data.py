"""F2: reference data - roles, permissions, role-permission matrix and record classes.

Roles/permissions are versioned reference data (D_Data_Model "Role / Permission":
Versioned). Only capabilities implemented in F2 are granted; EC official/member roles
derive their permissions from ACTIVE APPOINTMENTS at request time (FR-APP-06-R1), never
from standing grants. No role carries ethical decision authority in F2.

Record classes are copied from Retention_Policy_SA-4b (RET-01..RET-14). Only RET-01 has a
statutory minimum (CERT-In rolling 180 days, in force); its 365-day value is PROPOSED.
No automatic disposal is enabled for any class.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# (key, scope, confidential, description)
PERMISSIONS = [
    (
        "platform.institution.manage",
        "platform",
        False,
        "Create institutions; view institution/committee governance metadata (no study content)",
    ),
    (
        "platform.institution_admin.assign",
        "platform",
        False,
        "Onboard and assign institution_admin / head_of_institution for an institution",
    ),
    ("platform.account.manage", "platform", False, "Suspend, disable or reactivate user accounts platform-wide"),
    ("platform.security_log.read", "platform", False, "Read infrastructure SecurityLog (RET-01)"),
    ("platform.diagnostics.read", "platform", False, "Read detailed component diagnostics"),
    ("institution.user.read", "institution", False, "List institution members and their roles"),
    ("institution.user.invite", "institution", False, "Invite users into the institution"),
    ("institution.membership.manage", "institution", False, "Suspend / reactivate institution membership"),
    ("institution.role.assign", "institution", False, "Grant/revoke institution-administered roles"),
    ("institution.committee.manage", "institution", False, "Create ethics committee records"),
    ("institution.committee.read", "institution", False, "View ethics committee records"),
    ("institution.audit.read", "institution", False, "Read the institution GovernanceAuditTrail (RET-12)"),
    ("committee.member.read", "committee", False, "View committee appointment register"),
    (
        "committee.appointment.manage",
        "committee",
        False,
        "Record appointments and change their status (appointing authority)",
    ),
    ("committee.assignment.manage", "committee", False, "Assign reviewers / engage subject experts; record conflicts"),
    ("study.read_confidential", "study", True, "Open confidential EC study content"),
    ("study.review.submit", "study", True, "Submit a review (capability check only in F2)"),
    ("study.vote.cast", "study", True, "Voting eligibility (capability check only; no meeting/vote workflow in F2)"),
    ("study.owner.read", "study", False, "Researcher reads own study summary"),
    ("study.conflict.declare", "study", False, "Declare own conflict of interest / recusal"),
]

# (key, name, category, scope, granted_via, mfa, requires_appointment, staff, description)
ROLES = [
    (
        "platform_admin",
        "Platform administrator",
        "system_administration",
        "platform",
        "platform_admin",
        True,
        False,
        True,
        "Technical system administration. No access to study content, no review, vote or decision rights.",
    ),
    (
        "institution_admin",
        "Institution administrator",
        "institutional_administration",
        "institution",
        "platform_admin",
        True,
        False,
        True,
        "Institutional user/role administration. Cannot edit EC decisions, votes, minutes or reviews (FR-IAM-03).",
    ),
    (
        "head_of_institution",
        "Head of Institution",
        "institutional_authority",
        "institution",
        "platform_admin",
        True,
        False,
        True,
        "Appointing authority for EC members (records appointments). Incompatible with EC membership (FR-IAM-01).",
    ),
    (
        "institution_auditor",
        "Institution auditor",
        "audit",
        "institution",
        "institution_admin",
        True,
        False,
        True,
        "Read-only access to the institution governance audit trail.",
    ),
    (
        "ec_secretariat_staff",
        "EC secretariat staff",
        "ec_secretariat",
        "committee",
        "institution_admin",
        True,
        False,
        True,
        "Administrative support; no confidential study access until agreements are recorded (FR-IAM-02).",
    ),
    (
        "finance_officer",
        "Finance officer",
        "finance",
        "institution",
        "institution_admin",
        True,
        False,
        True,
        "Finance role placeholder. No access to review content (FR-FIN-04-R1, SEC-17); finance features are later work.",
    ),
    (
        "researcher",
        "Researcher",
        "researcher",
        "institution",
        "institution_admin",
        False,
        False,
        False,
        "Investigator account; reads own studies only. Study-team roles (PI/Co-I/c-PI) are later work.",
    ),
    (
        "external_expert",
        "External subject expert",
        "external_expert",
        "study",
        "study_engagement",
        True,
        False,
        True,
        "Time-boxed, study-scoped engagement; no vote; not counted in quorum (FR-APP-11-R1).",
    ),
    (
        "ec_chair",
        "EC Chairperson",
        "ec_official",
        "committee",
        "appointment",
        True,
        True,
        True,
        "Derived from an active Chair appointment.",
    ),
    (
        "ec_vice_chair",
        "EC Vice-Chairperson",
        "ec_official",
        "committee",
        "appointment",
        True,
        True,
        True,
        "Derived from an active Vice-Chair appointment.",
    ),
    (
        "ec_member_secretary",
        "EC Member Secretary",
        "ec_official",
        "committee",
        "appointment",
        True,
        True,
        True,
        "Derived from an active Member Secretary appointment.",
    ),
    (
        "ec_alternate_member_secretary",
        "EC Alternate Member Secretary",
        "ec_official",
        "committee",
        "appointment",
        True,
        True,
        True,
        "Acts only when activated (activation workflow is later work).",
    ),
    (
        "ec_member",
        "EC member",
        "ec_member",
        "committee",
        "appointment",
        True,
        True,
        True,
        "Derived from an active member appointment in a Table 4.1 category.",
    ),
    (
        "ec_alternate_member",
        "EC alternate member",
        "ec_member",
        "committee",
        "appointment",
        True,
        True,
        True,
        "Votes only when activated for a meeting (later work); no vote in F2.",
    ),
    (
        "ec_special_invitee",
        "Special invitee",
        "ec_invitee",
        "committee",
        "appointment",
        True,
        True,
        True,
        "No vote, not in quorum (FR-APP-23 restrictive default).",
    ),
]

MEMBER_STUDY = [
    "committee.member.read",
    "study.read_confidential",
    "study.review.submit",
    "study.vote.cast",
    "study.conflict.declare",
]
ROLE_PERMISSIONS = {
    "platform_admin": [
        "platform.institution.manage",
        "platform.institution_admin.assign",
        "platform.account.manage",
        "platform.security_log.read",
        "platform.diagnostics.read",
    ],
    "institution_admin": [
        "institution.user.read",
        "institution.user.invite",
        "institution.membership.manage",
        "institution.role.assign",
        "institution.committee.manage",
        "institution.committee.read",
        "institution.audit.read",
        "committee.member.read",
    ],
    "head_of_institution": [
        "committee.appointment.manage",
        "committee.member.read",
        "institution.committee.read",
        "institution.user.read",
    ],
    "institution_auditor": ["institution.audit.read", "institution.committee.read"],
    "ec_secretariat_staff": ["committee.member.read"],
    "finance_officer": [],
    "researcher": ["study.owner.read"],
    "external_expert": ["study.read_confidential", "study.conflict.declare"],
    "ec_chair": MEMBER_STUDY,
    "ec_vice_chair": MEMBER_STUDY,
    "ec_member_secretary": MEMBER_STUDY + ["committee.assignment.manage"],
    "ec_alternate_member_secretary": ["committee.member.read", "study.conflict.declare"],
    "ec_member": MEMBER_STUDY,
    "ec_alternate_member": ["committee.member.read", "study.conflict.declare"],
    "ec_special_invitee": ["study.read_confidential", "study.conflict.declare"],
}

RECORD_CLASSES = [
    (
        "RET-01",
        "Infrastructure security logs (ICT/system/network/application-server logs) — NOT research-governance history",
        "Statutory minimum (current law)",
        180,
        365,
        "In force (CERT-In); DPDP part FUTURE",
    ),
    (
        "RET-02",
        "Personal data, associated traffic data and processing logs needed for the DPDP Seventh-Schedule purposes",
        "Statutory minimum (future law)",
        None,
        None,
        "FUTURE ≈14-05-2027; scope unresolved",
    ),
    (
        "RET-03",
        "EC and study records (protocol, approvals, minutes, correspondence) — non-regulated research",
        "Research-record retention (guideline / institutional SOP)",
        None,
        None,
        "Current (guideline)",
    ),
    (
        "RET-04",
        "Regulated clinical-trial records (NDCT Rules)",
        "Research-record retention (statutory)",
        None,
        None,
        "Current (statute)",
    ),
    (
        "RET-05",
        "Device-investigation records held by persons conducting the investigation (sponsor, CRO, organisation, investigator) — MDR r.57 duty",
        "Research-record retention (statutory)",
        None,
        None,
        "Current (statute)",
    ),
    (
        "RET-06",
        "Proof of notice and consent (DataConsentRecord, PrivacyNotice versions)",
        "Purpose limitation + evidentiary need",
        None,
        None,
        "Current (SPDI) / FUTURE (DPDP)",
    ),
    (
        "RET-07",
        "Optional and consent-based personal data (e.g. newsletter, optional profile fields)",
        "Purpose limitation",
        None,
        None,
        "Current (SPDI) / FUTURE (DPDP)",
    ),
    (
        "RET-08",
        "AI audit records (privacy-preserving; see DSEC-13)",
        "Proposed engineering safeguard",
        None,
        None,
        "Proposed",
    ),
    (
        "RET-09",
        "Any record under legal hold (litigation, authority order, CERT-In/regulator request, misconduct inquiry)",
        "Legal hold",
        None,
        None,
        "Current",
    ),
    (
        "RET-10",
        "SPDI held by a body corporate (health information, medical records, passwords)",
        "Statutory maximum / purpose limitation (current law)",
        None,
        None,
        "In force until s.43A omitted",
    ),
    (
        "RET-11",
        "EC-held copies of device-investigation submissions, approvals and correspondence",
        "Research-record retention (institutional policy)",
        None,
        None,
        "Current (policy)",
    ),
    (
        "RET-12",
        "Research-governance audit history (who submitted, reviewed, voted, decided, sent which letter; status changes) — application-level, study-linked",
        "Research-record retention (evidentiary)",
        None,
        None,
        "Current (policy)",
    ),
    (
        "RET-13",
        "Decision evidence (minutes, votes, conflict declarations, quorum records, AI findings accepted/rejected with reviewer rationale)",
        "Research-record retention (evidentiary)",
        None,
        None,
        "Current (policy)",
    ),
    (
        "RET-14",
        "Clinical (patient) records held by dentist investigators — outside EthicLens",
        "Statutory minimum (professional regulation)",
        None,
        None,
        "Current (professional regulation)",
    ),
]


def upgrade() -> None:
    perms = sa.table(
        "permissions", sa.column("key"), sa.column("scope_type"), sa.column("confidential"), sa.column("description")
    )
    roles = sa.table(
        "roles",
        sa.column("key"),
        sa.column("name"),
        sa.column("category"),
        sa.column("scope_type"),
        sa.column("granted_via"),
        sa.column("requires_mfa"),
        sa.column("requires_appointment"),
        sa.column("is_staff"),
        sa.column("description"),
    )
    rp = sa.table("role_permissions", sa.column("role_key"), sa.column("permission_key"))
    rc = sa.table(
        "record_classes",
        sa.column("id"),
        sa.column("name"),
        sa.column("basis_type"),
        sa.column("statutory_minimum_days"),
        sa.column("configured_retention_days"),
        sa.column("policy_status"),
    )
    op.bulk_insert(perms, [dict(key=k, scope_type=s, confidential=c, description=d) for k, s, c, d in PERMISSIONS])
    op.bulk_insert(
        roles,
        [
            dict(
                key=k,
                name=n,
                category=c,
                scope_type=s,
                granted_via=g,
                requires_mfa=m,
                requires_appointment=a,
                is_staff=st,
                description=d,
            )
            for k, n, c, s, g, m, a, st, d in ROLES
        ],
    )
    op.bulk_insert(rp, [dict(role_key=r, permission_key=p) for r, ps in ROLE_PERMISSIONS.items() for p in ps])
    op.bulk_insert(
        rc,
        [
            dict(
                id=i,
                name=n,
                basis_type=b,
                statutory_minimum_days=smin,
                configured_retention_days=conf,
                policy_status=st,
            )
            for i, n, b, smin, conf, st in RECORD_CLASSES
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions")
    op.execute("DELETE FROM roles")
    op.execute("DELETE FROM permissions")
    op.execute("DELETE FROM record_classes")
