"""Governance entities.

Baseline entities (SA-4b D_Data_Model): Institution, EthicsCommittee, Member/Appointment,
Role/Permission (scoped assignment), ConflictDeclaration, ReviewAssignment.
``InstitutionMembership`` is an engineering entity for institution-scoped accounts.
``Study`` here is a MINIMAL FIXTURE (id, tenant, committee, owner, title) used only to
verify study-scoped authorisation; the full Study/Submission domain is later work.

Cross-institution references are impossible at the schema level: every scoped row
carries ``institution_id`` and references its parents through composite foreign keys
``(institution_id, <parent_id>)``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, created_at, updated_at, uuid_pk

APPOINTMENT_CATEGORIES = (
    "chair",
    "vice_chair",
    "member_secretary",
    "alternate_member_secretary",
    "basic_medical_scientist",
    "clinician",
    "legal_expert",
    "social_scientist",
    "lay_person",
    "alternate_member",
    "special_invitee",
)


def _uid(*fk, nullable: bool = False, index: bool = False) -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), *fk, nullable=nullable, index=index)


class Institution(Base):
    __tablename__ = "institutions"
    __table_args__ = (
        CheckConstraint("status IN ('active','suspended')", name="status"),
        CheckConstraint("code ~ '^[A-Z0-9][A-Z0-9-]{1,31}$'", name="code_format"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, server_default="Asia/Kolkata")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class EthicsCommittee(Base):
    __tablename__ = "ethics_committees"
    __table_args__ = (
        UniqueConstraint("institution_id", "code"),
        UniqueConstraint("institution_id", "id", name="uq_ethics_committees_tenant_id"),
        CheckConstraint("status IN ('active','dissolved')", name="status"),
        CheckConstraint("committee_type IN ('institutional_ec','single_ec')", name="type"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = _uid(ForeignKey("institutions.id", ondelete="RESTRICT"), index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    committee_type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="institutional_ec")
    registration_no: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class InstitutionMembership(Base):
    __tablename__ = "institution_memberships"
    __table_args__ = (
        UniqueConstraint("institution_id", "user_id"),
        CheckConstraint("status IN ('active','suspended','ended')", name="status"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = _uid(ForeignKey("institutions.id", ondelete="RESTRICT"))
    user_id: Mapped[uuid.UUID] = _uid(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    created_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id"), nullable=True)
    status_changed_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id"), nullable=True)
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class Study(Base):
    """MINIMAL FIXTURE for study-scoped authorisation tests/demo. Synthetic only."""

    __tablename__ = "studies"
    __table_args__ = (
        UniqueConstraint("institution_id", "reference_code"),
        UniqueConstraint("institution_id", "id", name="uq_studies_tenant_id"),
        CheckConstraint("is_synthetic", name="synthetic_only"),
        ForeignKeyConstraint(
            ["institution_id", "committee_id"],
            ["ethics_committees.institution_id", "ethics_committees.id"],
            name="fk_studies_committee_same_tenant",
        ),
        ForeignKeyConstraint(
            ["institution_id", "owner_user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_studies_owner_member_same_tenant",
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = _uid(ForeignKey("institutions.id", ondelete="RESTRICT"), index=True)
    committee_id: Mapped[uuid.UUID] = _uid()
    owner_user_id: Mapped[uuid.UUID] = _uid()
    reference_code: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = created_at()


class RoleAssignment(Base):
    """Scoped, time-bounded, historical (never deleted) role grant.

    EC official/member roles are NOT stored here: they derive from active appointments.
    """

    __tablename__ = "role_assignments"
    __table_args__ = (
        CheckConstraint("status IN ('active','revoked')", name="status"),
        CheckConstraint("committee_id IS NULL OR institution_id IS NOT NULL", name="committee_needs_tenant"),
        CheckConstraint("study_id IS NULL OR institution_id IS NOT NULL", name="study_needs_tenant"),
        CheckConstraint("valid_until IS NULL OR valid_until > valid_from", name="validity"),
        CheckConstraint("granted_by IS NULL OR granted_by <> user_id", name="no_self_grant"),
        ForeignKeyConstraint(
            ["institution_id", "user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_role_assignments_member_same_tenant",
        ),
        ForeignKeyConstraint(
            ["institution_id", "committee_id"],
            ["ethics_committees.institution_id", "ethics_committees.id"],
            name="fk_role_assignments_committee_same_tenant",
        ),
        ForeignKeyConstraint(
            ["institution_id", "study_id"],
            ["studies.institution_id", "studies.id"],
            name="fk_role_assignments_study_same_tenant",
        ),
        Index(
            "uq_role_assignments_active_scope",
            "user_id",
            "role_key",
            text("coalesce(institution_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            text("coalesce(committee_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            text("coalesce(study_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = _uid(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    role_key: Mapped[str] = mapped_column(ForeignKey("roles.key", ondelete="RESTRICT"), nullable=False)
    institution_id: Mapped[uuid.UUID | None] = _uid(ForeignKey("institutions.id"), nullable=True, index=True)
    committee_id: Mapped[uuid.UUID | None] = _uid(nullable=True)
    study_id: Mapped[uuid.UUID | None] = _uid(nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confidentiality_agreement_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    granted_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id"), nullable=True)
    granted_at: Mapped[datetime] = created_at()
    revoked_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id"), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revocation_reason: Mapped[str | None] = mapped_column(String(300))


class Appointment(Base):
    """Member / Appointment (FR-APP-01-R1 foundation). History is preserved: status
    changes never delete the record (FR-APP-20)."""

    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_appointments_tenant_id"),
        CheckConstraint(f"category IN {APPOINTMENT_CATEGORIES}", name="category"),
        CheckConstraint("status IN ('active','suspended','revoked','ended')", name="status"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="term"),
        CheckConstraint("length(trim(letter_reference)) > 0", name="letter_required"),
        CheckConstraint("length(trim(appointing_authority)) > 0", name="authority_required"),
        CheckConstraint("recorded_by IS NULL OR recorded_by <> user_id", name="no_self_appointment"),
        ForeignKeyConstraint(
            ["institution_id", "committee_id"],
            ["ethics_committees.institution_id", "ethics_committees.id"],
            name="fk_appointments_committee_same_tenant",
        ),
        ForeignKeyConstraint(
            ["institution_id", "user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_appointments_member_same_tenant",
        ),
        Index("ix_appointments_committee_user", "committee_id", "user_id"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = _uid(ForeignKey("institutions.id", ondelete="RESTRICT"), index=True)
    committee_id: Mapped[uuid.UUID] = _uid()
    user_id: Mapped[uuid.UUID] = _uid(ForeignKey("users.id", ondelete="RESTRICT"))
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    affiliated: Mapped[bool] = mapped_column(Boolean, nullable=False)
    appointing_authority: Mapped[str] = mapped_column(String(200), nullable=False)
    letter_reference: Mapped[str] = mapped_column(String(120), nullable=False)
    tor_reference: Mapped[str | None] = mapped_column(String(120))
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date)  # NULL = "until further order"
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    confidentiality_agreement_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recorded_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id"), nullable=True)
    status_changed_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id"), nullable=True)
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class ReviewAssignment(Base):
    """ReviewAssignment foundation (assignment-based access only; no workflow)."""

    __tablename__ = "review_assignments"
    __table_args__ = (
        CheckConstraint(
            "assignment_role IN ('primary_reviewer','secondary_reviewer','subject_expert')", name="role"
        ),
        CheckConstraint("status IN ('active','withdrawn')", name="status"),
        CheckConstraint("assigned_by IS NULL OR assigned_by <> user_id", name="no_self_assignment"),
        ForeignKeyConstraint(
            ["institution_id", "study_id"], ["studies.institution_id", "studies.id"],
            name="fk_review_assignments_study_same_tenant",
        ),
        ForeignKeyConstraint(
            ["institution_id", "user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_review_assignments_member_same_tenant",
        ),
        ForeignKeyConstraint(
            ["institution_id", "appointment_id"], ["appointments.institution_id", "appointments.id"],
            name="fk_review_assignments_appointment_same_tenant",
        ),
        Index(
            "uq_review_assignments_active",
            "study_id",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = _uid(ForeignKey("institutions.id", ondelete="RESTRICT"), index=True)
    study_id: Mapped[uuid.UUID] = _uid()
    user_id: Mapped[uuid.UUID] = _uid(ForeignKey("users.id", ondelete="RESTRICT"))
    appointment_id: Mapped[uuid.UUID | None] = _uid(nullable=True)
    assignment_role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    assigned_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id"), nullable=True)
    assigned_at: Mapped[datetime] = created_at()
    withdrawn_by: Mapped[uuid.UUID | None] = _uid(ForeignKey("users.id"), nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConflictDeclaration(Base):
    """ConflictDeclaration foundation: an active recusal blocks all study access for the
    declarant regardless of role (ENG-08, SEC-20, SEC-24)."""

    __tablename__ = "conflict_declarations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["institution_id", "study_id"], ["studies.institution_id", "studies.id"],
            name="fk_conflict_declarations_study_same_tenant",
        ),
        ForeignKeyConstraint(
            ["institution_id", "user_id"],
            ["institution_memberships.institution_id", "institution_memberships.user_id"],
            name="fk_conflict_declarations_member_same_tenant",
        ),
        Index("ix_conflict_declarations_study_user", "study_id", "user_id"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    institution_id: Mapped[uuid.UUID] = _uid(ForeignKey("institutions.id", ondelete="RESTRICT"), index=True)
    study_id: Mapped[uuid.UUID] = _uid()
    user_id: Mapped[uuid.UUID] = _uid(ForeignKey("users.id", ondelete="RESTRICT"))
    nature: Mapped[str] = mapped_column(String(500), nullable=False)
    recused: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    declared_by: Mapped[uuid.UUID] = _uid(ForeignKey("users.id"))
    declared_at: Mapped[datetime] = created_at()
