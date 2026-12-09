"""Load authorisation facts from the database (RLS-scoped). Facts are read fresh on every
request, so revocations, suspensions and expiries take effect on the next request."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.authz.model import AppointmentView, RoleAssignmentView, StudyFacts, Subject
from app.modules.governance.models import (
    Appointment,
    ConflictDeclaration,
    Institution,
    InstitutionMembership,
    ReviewAssignment,
    RoleAssignment,
    Study,
)
from app.modules.identity.models import MfaEnrollment, Permission, Role, RolePermission, User


@dataclass(frozen=True)
class Catalog:
    role_permissions: dict[str, frozenset[str]]
    role_requires_mfa: dict[str, bool]
    role_granted_via: dict[str, str]
    role_scope: dict[str, str]
    role_names: dict[str, str]
    permission_scope: dict[str, str]
    permission_confidential: dict[str, bool]


def load_catalog(db: Session) -> Catalog:
    roles = db.execute(select(Role)).scalars().all()
    perms = db.execute(select(Permission)).scalars().all()
    rp: dict[str, set[str]] = {r.key: set() for r in roles}
    for row in db.execute(select(RolePermission)).scalars():
        rp[row.role_key].add(row.permission_key)
    return Catalog(
        role_permissions={k: frozenset(v) for k, v in rp.items()},
        role_requires_mfa={r.key: r.requires_mfa for r in roles},
        role_granted_via={r.key: r.granted_via for r in roles},
        role_scope={r.key: r.scope_type for r in roles},
        role_names={r.key: r.name for r in roles},
        permission_scope={p.key: p.scope_type for p in perms},
        permission_confidential={p.key: p.confidential for p in perms},
    )


def active_membership_institutions(db: Session, user_id: uuid.UUID) -> set[uuid.UUID]:
    """Requires ethiclens.user_id in context (own membership rows are visible)."""
    rows = db.execute(
        select(InstitutionMembership.institution_id).where(
            InstitutionMembership.user_id == user_id, InstitutionMembership.status == "active"
        )
    ).scalars()
    return set(rows)


def load_subject(db: Session, user: User, *, session_mfa_verified: bool, candidate_tenants: set[uuid.UUID]) -> Subject:
    """Requires context with user_id and tenant_ids=candidate_tenants already applied."""
    active_inst = set(
        db.execute(
            select(Institution.id).where(Institution.id.in_(candidate_tenants), Institution.status == "active")
        ).scalars()
    ) if candidate_tenants else set()
    ras = db.execute(select(RoleAssignment).where(RoleAssignment.user_id == user.id, RoleAssignment.status == "active"))
    aps = db.execute(
        select(Appointment, Institution.timezone)
        .join(Institution, Institution.id == Appointment.institution_id)
        .where(Appointment.user_id == user.id, Appointment.status == "active")
    )
    enrolled = db.execute(
        select(MfaEnrollment.id).where(MfaEnrollment.user_id == user.id, MfaEnrollment.status == "active")
    ).first() is not None
    return Subject(
        user_id=user.id,
        user_status=user.status,
        mfa_enrolled=enrolled,
        session_mfa_verified=session_mfa_verified,
        active_institutions=active_inst,
        role_assignments=[
            RoleAssignmentView(
                id=r.id, role_key=r.role_key, institution_id=r.institution_id, committee_id=r.committee_id,
                study_id=r.study_id, status=r.status, valid_from=r.valid_from, valid_until=r.valid_until,
                confidentiality_agreement_at=r.confidentiality_agreement_at,
            )
            for r in ras.scalars()
        ],
        appointments=[
            AppointmentView(
                id=a.id, institution_id=a.institution_id, committee_id=a.committee_id, category=a.category,
                status=a.status, start_date=a.start_date, end_date=a.end_date, timezone=tz,
                confidentiality_agreement_at=a.confidentiality_agreement_at, created_at=a.created_at,
            )
            for a, tz in aps.all()
        ],
    )


def load_study_facts(db: Session, study_id: uuid.UUID, user_id: uuid.UUID) -> tuple[Study, StudyFacts] | None:
    study = db.get(Study, study_id)  # RLS: invisible outside the caller's institutions
    if study is None:
        return None
    recused = db.execute(
        select(ConflictDeclaration.id).where(
            ConflictDeclaration.study_id == study_id,
            ConflictDeclaration.user_id == user_id,
            ConflictDeclaration.recused.is_(True),
        )
    ).first() is not None
    assigned = db.execute(
        select(ReviewAssignment.appointment_id).where(
            ReviewAssignment.study_id == study_id,
            ReviewAssignment.user_id == user_id,
            ReviewAssignment.status == "active",
        )
    ).scalars().all()
    facts = StudyFacts(
        id=study.id,
        institution_id=study.institution_id,
        committee_id=study.committee_id,
        owner_user_id=study.owner_user_id,
        recused=recused,
        active_assignment_appointment_ids=frozenset(a for a in assigned if a is not None),
        has_active_assignment=bool(assigned),
    )
    return study, facts
