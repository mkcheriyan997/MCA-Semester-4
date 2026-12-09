"""F2: identity, governance and audit schema (tables, keys, constraints, indexes).

RLS, runtime role, grants and append-only triggers are in 0004; reference data in 0003.

Revision ID: 0002
Revises: 0001_enable_pgvector
Create Date: 2026-12-09 13:15:57.464742
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001_enable_pgvector"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "institutions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default="Asia/Kolkata", nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("code ~ '^[A-Z0-9][A-Z0-9-]{1,31}$'", name=op.f("ck_institutions_code_format")),
        sa.CheckConstraint("status IN ('active','suspended')", name=op.f("ck_institutions_status")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_institutions")),
        sa.UniqueConstraint("code", name=op.f("uq_institutions_code")),
    )
    op.create_table(
        "permissions",
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("scope_type", sa.String(length=16), nullable=False),
        sa.Column("confidential", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "scope_type IN ('platform','institution','committee','study')", name=op.f("ck_permissions_scope")
        ),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_permissions")),
    )
    op.create_table(
        "record_classes",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("basis_type", sa.String(length=120), nullable=False),
        sa.Column("statutory_minimum_days", sa.Integer(), nullable=True),
        sa.Column("configured_retention_days", sa.Integer(), nullable=True),
        sa.Column("policy_status", sa.String(length=120), nullable=False),
        sa.Column("automatic_disposal_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.CheckConstraint("NOT automatic_disposal_enabled", name=op.f("ck_record_classes_no_auto_disposal")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_record_classes")),
    )
    op.create_table(
        "roles",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("scope_type", sa.String(length=16), nullable=False),
        sa.Column("granted_via", sa.String(length=32), nullable=False),
        sa.Column("requires_mfa", sa.Boolean(), nullable=False),
        sa.Column("requires_appointment", sa.Boolean(), nullable=False),
        sa.Column("is_staff", sa.Boolean(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.CheckConstraint(
            "granted_via IN ('platform_admin','institution_admin','appointment','study_engagement')",
            name=op.f("ck_roles_granted_via"),
        ),
        sa.CheckConstraint("scope_type IN ('platform','institution','committee','study')", name=op.f("ck_roles_scope")),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_roles")),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("email_normalized", sa.String(length=254), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="invited", nullable=False),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_login_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status IN ('invited', 'pending_verification', 'active', 'suspended', 'disabled')",
            name=op.f("ck_users_status"),
        ),
        sa.CheckConstraint("email_normalized = lower(email_normalized)", name=op.f("ck_users_email_lower")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email_normalized", name=op.f("uq_users_email_normalized")),
    )
    op.create_table(
        "account_tokens",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.CheckConstraint(
            "purpose IN ('activation','email_verification','password_reset')", name=op.f("ck_account_tokens_purpose")
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_account_tokens_created_by_users")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_account_tokens_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_account_tokens_token_hash")),
    )
    op.create_index("ix_account_tokens_user_purpose", "account_tokens", ["user_id", "purpose"], unique=False)
    op.create_table(
        "ethics_committees",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("committee_type", sa.String(length=32), server_default="institutional_ec", nullable=False),
        sa.Column("registration_no", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "committee_type IN ('institutional_ec','single_ec')", name=op.f("ck_ethics_committees_type")
        ),
        sa.CheckConstraint("status IN ('active','dissolved')", name=op.f("ck_ethics_committees_status")),
        sa.ForeignKeyConstraint(
            ["institution_id"],
            ["institutions.id"],
            name=op.f("fk_ethics_committees_institution_id_institutions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ethics_committees")),
        sa.UniqueConstraint("institution_id", "code", name=op.f("uq_ethics_committees_institution_id_code")),
        sa.UniqueConstraint("institution_id", "id", name="uq_ethics_committees_tenant_id"),
    )
    op.create_index(op.f("ix_ethics_committees_institution_id"), "ethics_committees", ["institution_id"], unique=False)
    op.create_table(
        "governance_audit_trail",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column("actor_user_id", sa.UUID(), nullable=True),
        sa.Column("actor_roles", postgresql.ARRAY(sa.String(length=64)), server_default="{}", nullable=False),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=True),
        sa.Column("committee_id", sa.UUID(), nullable=True),
        sa.Column("object_type", sa.String(length=64), nullable=True),
        sa.Column("object_id", sa.String(length=64), nullable=True),
        sa.Column(
            "details", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column("record_class", sa.String(length=16), server_default="RET-12", nullable=False),
        sa.Column("chain_seq", sa.BigInteger(), nullable=True),
        sa.Column("prev_hash", sa.LargeBinary(length=32), nullable=True),
        sa.Column("entry_hash", sa.LargeBinary(length=32), nullable=True),
        sa.CheckConstraint("outcome IN ('success','denied','failure')", name=op.f("ck_governance_audit_trail_outcome")),
        sa.ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], name=op.f("fk_governance_audit_trail_actor_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["institution_id"], ["institutions.id"], name=op.f("fk_governance_audit_trail_institution_id_institutions")
        ),
        sa.ForeignKeyConstraint(
            ["record_class"], ["record_classes.id"], name=op.f("fk_governance_audit_trail_record_class_record_classes")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_governance_audit_trail")),
        sa.UniqueConstraint("chain_seq", name=op.f("uq_governance_audit_trail_chain_seq")),
    )
    op.create_index(
        "ix_governance_audit_trail_institution_time",
        "governance_audit_trail",
        ["institution_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_governance_audit_trail_object", "governance_audit_trail", ["object_type", "object_id"], unique=False
    )
    op.create_table(
        "institution_memberships",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("status_changed_by", sa.UUID(), nullable=True),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('active','suspended','ended')", name=op.f("ck_institution_memberships_status")),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_institution_memberships_created_by_users")),
        sa.ForeignKeyConstraint(
            ["institution_id"],
            ["institutions.id"],
            name=op.f("fk_institution_memberships_institution_id_institutions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["status_changed_by"], ["users.id"], name=op.f("fk_institution_memberships_status_changed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_institution_memberships_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_institution_memberships")),
        sa.UniqueConstraint(
            "institution_id", "user_id", name=op.f("uq_institution_memberships_institution_id_user_id")
        ),
    )
    op.create_index(op.f("ix_institution_memberships_user_id"), "institution_memberships", ["user_id"], unique=False)
    op.create_table(
        "mfa_enrollments",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("method", sa.String(length=16), server_default="totp", nullable=False),
        sa.Column("secret_ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("last_used_step", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("method = 'totp'", name=op.f("ck_mfa_enrollments_method")),
        sa.CheckConstraint("status IN ('pending','active','disabled')", name=op.f("ck_mfa_enrollments_status")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_mfa_enrollments_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mfa_enrollments")),
    )
    op.create_index(
        "uq_mfa_enrollments_live_per_user",
        "mfa_enrollments",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending','active')"),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_key", sa.String(length=64), nullable=False),
        sa.Column("permission_key", sa.String(length=80), nullable=False),
        sa.ForeignKeyConstraint(
            ["permission_key"],
            ["permissions.key"],
            name=op.f("fk_role_permissions_permission_key_permissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["role_key"], ["roles.key"], name=op.f("fk_role_permissions_role_key_roles"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("role_key", "permission_key", name=op.f("pk_role_permissions")),
    )
    op.create_table(
        "security_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("source_system", sa.String(length=64), server_default="ethiclens-api", nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("client_ip", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.String(length=200), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column(
            "details", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column("record_class", sa.String(length=16), server_default="RET-01", nullable=False),
        sa.CheckConstraint("outcome IN ('success','failure','denied')", name=op.f("ck_security_log_outcome")),
        sa.ForeignKeyConstraint(
            ["record_class"], ["record_classes.id"], name=op.f("fk_security_log_record_class_record_classes")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_security_log")),
    )
    op.create_index("ix_security_log_event", "security_log", ["event_type", "occurred_at"], unique=False)
    op.create_index("ix_security_log_time", "security_log", ["occurred_at"], unique=False)
    op.create_table(
        "user_sessions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("csrf_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("mfa_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mfa_failed_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_sessions_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_sessions_token_hash")),
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)
    op.create_table(
        "appointments",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=False),
        sa.Column("committee_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("affiliated", sa.Boolean(), nullable=False),
        sa.Column("appointing_authority", sa.String(length=200), nullable=False),
        sa.Column("letter_reference", sa.String(length=120), nullable=False),
        sa.Column("tor_reference", sa.String(length=120), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("confidentiality_agreement_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recorded_by", sa.UUID(), nullable=True),
        sa.Column("status_changed_by", sa.UUID(), nullable=True),
        sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status_reason", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "category IN ('chair', 'vice_chair', 'member_secretary', 'alternate_member_secretary', 'basic_medical_scientist', 'clinician', 'legal_expert', 'social_scientist', 'lay_person', 'alternate_member', 'special_invitee')",
            name=op.f("ck_appointments_category"),
        ),
        sa.CheckConstraint("status IN ('active','suspended','revoked','ended')", name=op.f("ck_appointments_status")),
        sa.CheckConstraint("end_date IS NULL OR end_date >= start_date", name=op.f("ck_appointments_term")),
        sa.CheckConstraint("length(trim(appointing_authority)) > 0", name=op.f("ck_appointments_authority_required")),
        sa.CheckConstraint("length(trim(letter_reference)) > 0", name=op.f("ck_appointments_letter_required")),
        sa.CheckConstraint(
            "recorded_by IS NULL OR recorded_by <> user_id", name=op.f("ck_appointments_no_self_appointment")
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "committee_id"],
            ["ethics_committees.institution_id", "ethics_committees.id"],
            name="fk_appointments_committee_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_appointments_member_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id"],
            ["institutions.id"],
            name=op.f("fk_appointments_institution_id_institutions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], name=op.f("fk_appointments_recorded_by_users")),
        sa.ForeignKeyConstraint(
            ["status_changed_by"], ["users.id"], name=op.f("fk_appointments_status_changed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_appointments_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_appointments")),
        sa.UniqueConstraint("institution_id", "id", name="uq_appointments_tenant_id"),
    )
    op.create_index("ix_appointments_committee_user", "appointments", ["committee_id", "user_id"], unique=False)
    op.create_index(op.f("ix_appointments_institution_id"), "appointments", ["institution_id"], unique=False)
    op.create_table(
        "mfa_recovery_codes",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("enrollment_id", sa.UUID(), nullable=False),
        sa.Column("code_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["enrollment_id"],
            ["mfa_enrollments.id"],
            name=op.f("fk_mfa_recovery_codes_enrollment_id_mfa_enrollments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_mfa_recovery_codes_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mfa_recovery_codes")),
        sa.UniqueConstraint("code_hash", name=op.f("uq_mfa_recovery_codes_code_hash")),
    )
    op.create_index(op.f("ix_mfa_recovery_codes_user_id"), "mfa_recovery_codes", ["user_id"], unique=False)
    op.create_table(
        "studies",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=False),
        sa.Column("committee_id", sa.UUID(), nullable=False),
        sa.Column("owner_user_id", sa.UUID(), nullable=False),
        sa.Column("reference_code", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("is_synthetic", name=op.f("ck_studies_synthetic_only")),
        sa.ForeignKeyConstraint(
            ["institution_id", "committee_id"],
            ["ethics_committees.institution_id", "ethics_committees.id"],
            name="fk_studies_committee_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "owner_user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_studies_owner_member_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id"],
            ["institutions.id"],
            name=op.f("fk_studies_institution_id_institutions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_studies")),
        sa.UniqueConstraint("institution_id", "id", name="uq_studies_tenant_id"),
        sa.UniqueConstraint("institution_id", "reference_code", name=op.f("uq_studies_institution_id_reference_code")),
    )
    op.create_index(op.f("ix_studies_institution_id"), "studies", ["institution_id"], unique=False)
    op.create_table(
        "conflict_declarations",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=False),
        sa.Column("study_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("nature", sa.String(length=500), nullable=False),
        sa.Column("recused", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("declared_by", sa.UUID(), nullable=False),
        sa.Column("declared_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["declared_by"], ["users.id"], name=op.f("fk_conflict_declarations_declared_by_users")),
        sa.ForeignKeyConstraint(
            ["institution_id", "study_id"],
            ["studies.institution_id", "studies.id"],
            name="fk_conflict_declarations_study_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_conflict_declarations_member_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id"],
            ["institutions.id"],
            name=op.f("fk_conflict_declarations_institution_id_institutions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_conflict_declarations_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conflict_declarations")),
    )
    op.create_index(
        op.f("ix_conflict_declarations_institution_id"), "conflict_declarations", ["institution_id"], unique=False
    )
    op.create_index(
        "ix_conflict_declarations_study_user", "conflict_declarations", ["study_id", "user_id"], unique=False
    )
    op.create_table(
        "review_assignments",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=False),
        sa.Column("study_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("appointment_id", sa.UUID(), nullable=True),
        sa.Column("assignment_role", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("assigned_by", sa.UUID(), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("withdrawn_by", sa.UUID(), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "assignment_role IN ('primary_reviewer','secondary_reviewer','subject_expert')",
            name=op.f("ck_review_assignments_role"),
        ),
        sa.CheckConstraint("status IN ('active','withdrawn')", name=op.f("ck_review_assignments_status")),
        sa.CheckConstraint(
            "assigned_by IS NULL OR assigned_by <> user_id", name=op.f("ck_review_assignments_no_self_assignment")
        ),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], name=op.f("fk_review_assignments_assigned_by_users")),
        sa.ForeignKeyConstraint(
            ["institution_id", "appointment_id"],
            ["appointments.institution_id", "appointments.id"],
            name="fk_review_assignments_appointment_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "study_id"],
            ["studies.institution_id", "studies.id"],
            name="fk_review_assignments_study_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_review_assignments_member_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id"],
            ["institutions.id"],
            name=op.f("fk_review_assignments_institution_id_institutions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_review_assignments_user_id_users"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["withdrawn_by"], ["users.id"], name=op.f("fk_review_assignments_withdrawn_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_assignments")),
    )
    op.create_index(
        op.f("ix_review_assignments_institution_id"), "review_assignments", ["institution_id"], unique=False
    )
    op.create_index(
        "uq_review_assignments_active",
        "review_assignments",
        ["study_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_table(
        "role_assignments",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("role_key", sa.String(length=64), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=True),
        sa.Column("committee_id", sa.UUID(), nullable=True),
        sa.Column("study_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confidentiality_agreement_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("granted_by", sa.UUID(), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("revoked_by", sa.UUID(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.String(length=300), nullable=True),
        sa.CheckConstraint("status IN ('active','revoked')", name=op.f("ck_role_assignments_status")),
        sa.CheckConstraint(
            "committee_id IS NULL OR institution_id IS NOT NULL",
            name=op.f("ck_role_assignments_committee_needs_tenant"),
        ),
        sa.CheckConstraint(
            "granted_by IS NULL OR granted_by <> user_id", name=op.f("ck_role_assignments_no_self_grant")
        ),
        sa.CheckConstraint(
            "study_id IS NULL OR institution_id IS NOT NULL", name=op.f("ck_role_assignments_study_needs_tenant")
        ),
        sa.CheckConstraint(
            "valid_until IS NULL OR valid_until > valid_from", name=op.f("ck_role_assignments_validity")
        ),
        sa.ForeignKeyConstraint(["granted_by"], ["users.id"], name=op.f("fk_role_assignments_granted_by_users")),
        sa.ForeignKeyConstraint(
            ["institution_id", "committee_id"],
            ["ethics_committees.institution_id", "ethics_committees.id"],
            name="fk_role_assignments_committee_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "study_id"],
            ["studies.institution_id", "studies.id"],
            name="fk_role_assignments_study_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id", "user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_role_assignments_member_same_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["institution_id"], ["institutions.id"], name=op.f("fk_role_assignments_institution_id_institutions")
        ),
        sa.ForeignKeyConstraint(["revoked_by"], ["users.id"], name=op.f("fk_role_assignments_revoked_by_users")),
        sa.ForeignKeyConstraint(
            ["role_key"], ["roles.key"], name=op.f("fk_role_assignments_role_key_roles"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_role_assignments_user_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_assignments")),
    )
    op.create_index(op.f("ix_role_assignments_institution_id"), "role_assignments", ["institution_id"], unique=False)
    op.create_index(op.f("ix_role_assignments_user_id"), "role_assignments", ["user_id"], unique=False)
    op.create_index(
        "uq_role_assignments_active_scope",
        "role_assignments",
        [
            "user_id",
            "role_key",
            sa.literal_column("coalesce(institution_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            sa.literal_column("coalesce(committee_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            sa.literal_column("coalesce(study_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
        ],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_role_assignments_active_scope", table_name="role_assignments", postgresql_where=sa.text("status = 'active'")
    )
    op.drop_index(op.f("ix_role_assignments_user_id"), table_name="role_assignments")
    op.drop_index(op.f("ix_role_assignments_institution_id"), table_name="role_assignments")
    op.drop_table("role_assignments")
    op.drop_index(
        "uq_review_assignments_active", table_name="review_assignments", postgresql_where=sa.text("status = 'active'")
    )
    op.drop_index(op.f("ix_review_assignments_institution_id"), table_name="review_assignments")
    op.drop_table("review_assignments")
    op.drop_index("ix_conflict_declarations_study_user", table_name="conflict_declarations")
    op.drop_index(op.f("ix_conflict_declarations_institution_id"), table_name="conflict_declarations")
    op.drop_table("conflict_declarations")
    op.drop_index(op.f("ix_studies_institution_id"), table_name="studies")
    op.drop_table("studies")
    op.drop_index(op.f("ix_mfa_recovery_codes_user_id"), table_name="mfa_recovery_codes")
    op.drop_table("mfa_recovery_codes")
    op.drop_index(op.f("ix_appointments_institution_id"), table_name="appointments")
    op.drop_index("ix_appointments_committee_user", table_name="appointments")
    op.drop_table("appointments")
    op.drop_index(op.f("ix_user_sessions_user_id"), table_name="user_sessions")
    op.drop_table("user_sessions")
    op.drop_index("ix_security_log_time", table_name="security_log")
    op.drop_index("ix_security_log_event", table_name="security_log")
    op.drop_table("security_log")
    op.drop_table("role_permissions")
    op.drop_index(
        "uq_mfa_enrollments_live_per_user",
        table_name="mfa_enrollments",
        postgresql_where=sa.text("status IN ('pending','active')"),
    )
    op.drop_table("mfa_enrollments")
    op.drop_index(op.f("ix_institution_memberships_user_id"), table_name="institution_memberships")
    op.drop_table("institution_memberships")
    op.drop_index("ix_governance_audit_trail_object", table_name="governance_audit_trail")
    op.drop_index("ix_governance_audit_trail_institution_time", table_name="governance_audit_trail")
    op.drop_table("governance_audit_trail")
    op.drop_index(op.f("ix_ethics_committees_institution_id"), table_name="ethics_committees")
    op.drop_table("ethics_committees")
    op.drop_index("ix_account_tokens_user_purpose", table_name="account_tokens")
    op.drop_table("account_tokens")
    op.drop_table("users")
    op.drop_table("roles")
    op.drop_table("record_classes")
    op.drop_table("permissions")
    op.drop_table("institutions")
