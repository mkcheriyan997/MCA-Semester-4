"""Governance endpoints: institutions, committees, members, scoped roles, appointments,
synthetic study access, review assignments, conflicts, audit and security-log reads.

Every endpoint: authenticated + MFA-satisfied principal, explicit permission check
(deny by default, audited), RLS-scoped queries (other tenants' rows are invisible and
answer 404), and governance audit records for state changes.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    Principal,
    authorize,
    check,
    client_meta,
    clock_of,
    deny,
    require_principal,
    settings_of,
)
from app.core.errors import AppError
from app.core.security import normalize_email
from app.db.session import get_db
from app.engines.authz import policy
from app.engines.authz.loader import load_study_facts
from app.engines.authz.model import (
    CATEGORY_ROLE,
    INCOMPATIBLE_WITH_APPOINTMENT,
    REVIEWER_ROLES,
    SINGLE_HOLDER_CATEGORIES,
    AppointmentView,
)
from app.modules.audit import service as audit
from app.modules.audit.models import GovernanceAuditEntry, SecurityLogEntry
from app.modules.governance.models import (
    APPOINTMENT_CATEGORIES,
    Appointment,
    ConflictDeclaration,
    EthicsCommittee,
    Institution,
    InstitutionMembership,
    ReviewAssignment,
    RoleAssignment,
    Study,
)
from app.modules.identity import mail
from app.modules.identity import service as idsvc
from app.modules.identity.models import User

router = APIRouter(tags=["governance"])
NOT_FOUND = "Not found."


# --- helpers -----------------------------------------------------------------------------------
def _nf() -> AppError:
    return AppError(NOT_FOUND, code="not_found", status_code=404)


def _get(db: Session, model, obj_id):
    obj = db.get(model, obj_id)  # RLS-scoped: other tenants' rows are invisible
    if obj is None:
        raise _nf()
    return obj


def _audit(request: Request, db: Session, principal: Principal, **kw) -> None:
    audit.governance(db, actor=principal.actor(), correlation_id=client_meta(request).correlation_id, **kw)


def _iso(v):
    return v.isoformat() if isinstance(v, (datetime, date)) else v


def _user_brief(db: Session, user_id: uuid.UUID) -> dict:
    u = db.get(User, user_id)
    return (
        {"id": str(u.id), "full_name": u.full_name, "email": u.email, "status": u.status} if u else {"id": str(user_id)}
    )


def _commit(db: Session, conflict_message: str = "The change conflicts with existing records.") -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(conflict_message, code="conflict", status_code=409) from exc


def _active_member(db: Session, institution_id: uuid.UUID, user_id: uuid.UUID) -> InstitutionMembership | None:
    return db.execute(
        select(InstitutionMembership).where(
            InstitutionMembership.institution_id == institution_id,
            InstitutionMembership.user_id == user_id,
            InstitutionMembership.status == "active",
        )
    ).scalar_one_or_none()


def _appointment_view(ap: Appointment, tz: str) -> AppointmentView:
    return AppointmentView(
        id=ap.id,
        institution_id=ap.institution_id,
        committee_id=ap.committee_id,
        category=ap.category,
        status=ap.status,
        start_date=ap.start_date,
        end_date=ap.end_date,
        timezone=tz,
        confidentiality_agreement_at=ap.confidentiality_agreement_at,
        created_at=ap.created_at,
    )


def _valid_appointments(
    db: Session, user_id: uuid.UUID, committee: EthicsCommittee, now: datetime
) -> list[Appointment]:
    inst = db.get(Institution, committee.institution_id)
    rows = (
        db.execute(
            select(Appointment).where(
                Appointment.user_id == user_id, Appointment.committee_id == committee.id, Appointment.status == "active"
            )
        )
        .scalars()
        .all()
    )
    views = [_appointment_view(a, inst.timezone) for a in rows]
    return [a for a, v in zip(rows, views, strict=True) if policy.appointment_valid(v, now, views)]


# --- schemas --------------------------------------------------------------------------------------
class InstitutionIn(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{1,31}$")
    name: str = Field(min_length=3, max_length=200)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    is_synthetic: bool = True


class InviteIn(BaseModel):
    email: str = Field(max_length=254)
    full_name: str = Field(min_length=2, max_length=200)
    role_key: str | None = Field(default=None, max_length=64)
    committee_id: uuid.UUID | None = None


class CommitteeIn(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{1,31}$")
    name: str = Field(min_length=3, max_length=200)
    committee_type: str = Field(default="institutional_ec", pattern="^(institutional_ec|single_ec)$")
    registration_no: str | None = Field(default=None, max_length=64)


class RoleGrantIn(BaseModel):
    user_id: uuid.UUID
    role_key: str = Field(max_length=64)
    committee_id: uuid.UUID | None = None
    valid_until: datetime | None = None


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class AppointmentIn(BaseModel):
    user_id: uuid.UUID
    category: str
    affiliated: bool
    appointing_authority: str = Field(min_length=3, max_length=200)
    letter_reference: str = Field(min_length=3, max_length=120)
    tor_reference: str | None = Field(default=None, max_length=120)
    start_date: date
    end_date: date | None = None
    confidentiality_agreement_on: date | None = None


class AgreementIn(BaseModel):
    signed_on: date


class AssignmentIn(BaseModel):
    user_id: uuid.UUID
    assignment_role: str = Field(pattern="^(primary_reviewer|secondary_reviewer|subject_expert)$")


class ExpertIn(BaseModel):
    user_id: uuid.UUID
    valid_until: datetime
    confidentiality_agreement_on: date


class ConflictIn(BaseModel):
    nature: str = Field(min_length=3, max_length=500)
    user_id: uuid.UUID | None = None


def _inst_out(i: Institution) -> dict:
    return {
        "id": str(i.id),
        "code": i.code,
        "name": i.name,
        "timezone": i.timezone,
        "status": i.status,
        "is_synthetic": i.is_synthetic,
    }


def _committee_out(c: EthicsCommittee) -> dict:
    return {
        "id": str(c.id),
        "institution_id": str(c.institution_id),
        "code": c.code,
        "name": c.name,
        "committee_type": c.committee_type,
        "registration_no": c.registration_no,
        "status": c.status,
        "is_synthetic": c.is_synthetic,
    }


def _ra_out(db: Session, r: RoleAssignment, now: datetime) -> dict:
    current = r.status == "active" and r.valid_from <= now and (r.valid_until is None or now < r.valid_until)
    return {
        "id": str(r.id),
        "user": _user_brief(db, r.user_id),
        "role_key": r.role_key,
        "institution_id": str(r.institution_id) if r.institution_id else None,
        "committee_id": str(r.committee_id) if r.committee_id else None,
        "study_id": str(r.study_id) if r.study_id else None,
        "status": r.status,
        "currently_effective": current,
        "valid_from": _iso(r.valid_from),
        "valid_until": _iso(r.valid_until),
        "granted_at": _iso(r.granted_at),
        "granted_by": str(r.granted_by) if r.granted_by else None,
        "revoked_at": _iso(r.revoked_at),
        "revocation_reason": r.revocation_reason,
    }


def _ap_out(db: Session, a: Appointment, tz: str, now: datetime) -> dict:
    v = _appointment_view(a, tz)
    _, expiry = policy.appointment_window(v)
    return {
        "id": str(a.id),
        "committee_id": str(a.committee_id),
        "user": _user_brief(db, a.user_id),
        "category": a.category,
        "derived_role": CATEGORY_ROLE[a.category],
        "affiliated": a.affiliated,
        "appointing_authority": a.appointing_authority,
        "letter_reference": a.letter_reference,
        "tor_reference": a.tor_reference,
        "start_date": _iso(a.start_date),
        "end_date": _iso(a.end_date),
        "expires_at": _iso(expiry),
        "status": a.status,
        "currently_valid": policy.appointment_valid(v, now),
        "confidentiality_agreement_at": _iso(a.confidentiality_agreement_at),
        "status_reason": a.status_reason,
        "status_changed_at": _iso(a.status_changed_at),
    }


# --- invitations (shared by institution admins and platform onboarding) -------------------------------
def _invite(request: Request, db: Session, principal: Principal, inst: Institution, email_raw: str, full_name: str):
    s, now = settings_of(request), clock_of(request).now()
    try:
        email = normalize_email(email_raw)
    except ValueError as exc:
        raise AppError("Enter a valid email address.", code="invalid_email", status_code=422) from exc
    user = db.execute(select(User).where(User.email_normalized == email)).scalar_one_or_none()
    if user is not None and user.id == principal.user.id:
        raise deny(
            request,
            principal,
            action="membership.invite",
            reason="self_invitation",
            institution_id=inst.id,
            object_type="user",
            object_id=user.id,
        )
    token = None
    if user is None:
        user = User(
            id=uuid.uuid4(),
            email=email_raw.strip(),
            email_normalized=email,
            full_name=full_name.strip(),
            status="invited",
            status_changed_at=now,
            is_synthetic=inst.is_synthetic,
        )
        db.add(user)
        db.flush()
        token = idsvc.issue_account_token(
            db, s, user, "activation", now, timedelta(hours=s.activation_token_ttl_hours), created_by=principal.user.id
        )
    existing = db.execute(
        select(InstitutionMembership).where(
            InstitutionMembership.institution_id == inst.id, InstitutionMembership.user_id == user.id
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            "This person already has a membership record in the institution.", code="already_member", status_code=409
        )
    m = InstitutionMembership(institution_id=inst.id, user_id=user.id, status="active", created_by=principal.user.id)
    db.add(m)
    db.flush()
    _audit(
        request,
        db,
        principal,
        action="membership.created",
        outcome="success",
        institution_id=inst.id,
        object_type="user",
        object_id=user.id,
        details={"new_account": token is not None},
    )
    return user, m, token


def _grant(
    request: Request,
    db: Session,
    principal: Principal,
    inst_id: uuid.UUID,
    user_id: uuid.UUID,
    role_key: str,
    committee_id: uuid.UUID | None = None,
    study_id: uuid.UUID | None = None,
    valid_until: datetime | None = None,
    agreement_at: datetime | None = None,
) -> RoleAssignment:
    """Role-escalation guard: who may grant which role is decided by the role's granted_via."""
    cat = principal.catalog
    via = cat.role_granted_via.get(role_key)
    common = dict(
        institution_id=inst_id,
        committee_id=committee_id,
        object_type="user",
        object_id=user_id,
        details={"role_key": role_key},
    )
    if via is None:
        raise AppError("Unknown role.", code="unknown_role", status_code=422)
    if user_id == principal.user.id:
        raise deny(request, principal, action="role.grant", reason="self_grant", **common)
    if role_key == "platform_admin":
        raise deny(request, principal, action="role.grant", reason="platform_admin_not_grantable_via_api", **common)
    if cat.role_scope.get(role_key) == "platform":
        # platform-scoped roles (e.g. platform_knowledge_steward) are granted only by the operator CLI
        raise deny(
            request, principal, action="role.grant", reason="platform_scoped_role_not_grantable_via_api", **common
        )
    if via == "appointment":
        raise deny(
            request,
            principal,
            action="role.grant",
            reason="appointment_roles_require_appointment_record",
            message="EC roles derive from appointment records, not direct grants.",
            status_code=422,
            code="use_appointments",
            **common,
        )
    if via == "platform_admin":
        d = check(request, principal, "platform.institution_admin.assign")
    elif via == "institution_admin":
        d = check(request, principal, "institution.role.assign", institution_id=inst_id)
    else:  # study_engagement
        d = policy.Decision(True, "allowed")  # caller already authorised committee.assignment.manage
    if not d.allowed:
        raise deny(request, principal, action="role.grant", reason=f"escalation_blocked:{d.reason}", **common)
    if cat.role_scope[role_key] == "committee" and committee_id is None:
        raise AppError("This role must be scoped to a committee.", code="committee_required", status_code=422)
    if cat.role_scope[role_key] != "committee" and committee_id is not None:
        raise AppError("This role cannot be scoped to a committee.", code="invalid_scope", status_code=422)
    if committee_id is not None:
        _get(db, EthicsCommittee, committee_id)
    if _active_member(db, inst_id, user_id) is None:
        raise AppError("The person is not an active member of this institution.", code="not_member", status_code=422)
    if role_key in INCOMPATIBLE_WITH_APPOINTMENT:
        # SECURITY DEFINER boolean: correct even when RLS hides appointments from this caller.
        has_ap = db.execute(text("SELECT hoi_would_conflict(:u, :i)"), {"u": user_id, "i": inst_id}).scalar()
        if has_ap:
            raise deny(
                request,
                principal,
                action="role.grant",
                reason="incompatible_roles_FR-IAM-01",
                message="Head of Institution cannot hold an EC appointment (FR-IAM-01).",
                status_code=409,
                code="incompatible_roles",
                **common,
            )
    ra = RoleAssignment(
        user_id=user_id,
        role_key=role_key,
        institution_id=inst_id,
        committee_id=committee_id,
        study_id=study_id,
        valid_from=clock_of(request).now(),
        valid_until=valid_until,
        confidentiality_agreement_at=agreement_at,
        granted_by=principal.user.id,
    )
    db.add(ra)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            "An identical active role assignment already exists.", code="duplicate", status_code=409
        ) from exc
    _audit(
        request,
        db,
        principal,
        action="role.granted",
        outcome="success",
        institution_id=inst_id,
        committee_id=committee_id,
        object_type="role_assignment",
        object_id=ra.id,
        details={
            "role_key": role_key,
            "user_id": str(user_id),
            "study_id": str(study_id) if study_id else None,
            "valid_until": _iso(valid_until),
        },
    )
    return ra


# --- institutions ----------------------------------------------------------------------------------------
@router.get("/institutions")
def list_institutions(principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    rows = db.execute(select(Institution).order_by(Institution.name)).scalars()
    return [_inst_out(i) for i in rows]


@router.post("/institutions", status_code=201)
def create_institution(
    body: InstitutionIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    authorize(request, principal, "platform.institution.manage", object_type="institution")
    inst = Institution(
        id=uuid.uuid4(), code=body.code, name=body.name, timezone=body.timezone, is_synthetic=body.is_synthetic
    )
    db.add(inst)
    db.flush()
    _audit(
        request,
        db,
        principal,
        action="institution.created",
        outcome="success",
        institution_id=inst.id,
        object_type="institution",
        object_id=inst.id,
        details={"code": inst.code},
    )
    _commit(db, "An institution with this code already exists.")
    return _inst_out(inst)


@router.post("/institutions/{institution_id}/admins", status_code=201)
def onboard_institution_admin(
    institution_id: uuid.UUID,
    body: InviteIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    """Platform onboarding of institution_admin / head_of_institution (platform-granted roles)."""
    authorize(
        request, principal, "platform.institution_admin.assign", object_type="institution", object_id=institution_id
    )
    if body.role_key not in ("institution_admin", "head_of_institution"):
        raise AppError(
            "Only institution_admin or head_of_institution can be onboarded here.", code="invalid_role", status_code=422
        )
    inst = _get(db, Institution, institution_id)
    user, m, token = _invite(request, db, principal, inst, body.email, body.full_name)
    ra = _grant(request, db, principal, inst.id, user.id, body.role_key)
    _commit(db)
    if token:
        mail.send_activation(settings_of(request), user.email, user.full_name, token, inst.name)
    else:
        mail.send_added_to_institution(settings_of(request), user.email, user.full_name, inst.name)
    return {"membership_id": str(m.id), "role_assignment_id": str(ra.id), "status": "invited"}


# --- committees -----------------------------------------------------------------------------------------------
@router.get("/institutions/{institution_id}/committees")
def list_committees(
    institution_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    wide = (
        check(request, principal, "institution.committee.read", institution_id=institution_id).allowed
        or check(request, principal, "platform.institution.manage").allowed
    )
    rows = (
        db.execute(
            select(EthicsCommittee)
            .where(EthicsCommittee.institution_id == institution_id)
            .order_by(EthicsCommittee.name)
        )
        .scalars()
        .all()
    )
    if not wide:
        mine = {g.committee_id for g in principal.grants if g.institution_id == institution_id and g.committee_id}
        rows = [c for c in rows if c.id in mine]
        if not rows:
            raise deny(
                request,
                principal,
                action="authz:institution.committee.read",
                reason="no_permission",
                institution_id=institution_id,
            )
    return [_committee_out(c) for c in rows]


@router.post("/institutions/{institution_id}/committees", status_code=201)
def create_committee(
    institution_id: uuid.UUID,
    body: CommitteeIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    authorize(
        request, principal, "institution.committee.manage", institution_id=institution_id, object_type="committee"
    )
    inst = _get(db, Institution, institution_id)
    c = EthicsCommittee(
        id=uuid.uuid4(),
        institution_id=inst.id,
        code=body.code,
        name=body.name,
        committee_type=body.committee_type,
        registration_no=body.registration_no,
        is_synthetic=inst.is_synthetic,
    )
    db.add(c)
    db.flush()
    _audit(
        request,
        db,
        principal,
        action="committee.created",
        outcome="success",
        institution_id=inst.id,
        committee_id=c.id,
        object_type="committee",
        object_id=c.id,
        details={"code": c.code},
    )
    _commit(db, "A committee with this code already exists.")
    return _committee_out(c)


# --- members & invitations ------------------------------------------------------------------------------------
@router.get("/institutions/{institution_id}/members")
def list_members(
    institution_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    authorize(
        request,
        principal,
        "institution.user.read",
        institution_id=institution_id,
        object_type="institution",
        object_id=institution_id,
    )
    now = clock_of(request).now()
    out = []
    members = db.execute(
        select(InstitutionMembership).where(InstitutionMembership.institution_id == institution_id)
    ).scalars()
    for m in members:
        roles = (
            db.execute(
                select(RoleAssignment.role_key).where(
                    RoleAssignment.user_id == m.user_id,
                    RoleAssignment.institution_id == institution_id,
                    RoleAssignment.status == "active",
                )
            )
            .scalars()
            .all()
        )
        aps = (
            db.execute(
                select(Appointment.category).where(
                    Appointment.user_id == m.user_id,
                    Appointment.institution_id == institution_id,
                    Appointment.status == "active",
                )
            )
            .scalars()
            .all()
        )
        out.append(
            {
                "membership_id": str(m.id),
                "membership_status": m.status,
                "user": _user_brief(db, m.user_id),
                "roles": sorted(roles),
                "appointment_categories": sorted(aps),
            }
        )
    _ = now
    return sorted(out, key=lambda r: r["user"].get("full_name", ""))


@router.get("/institutions/{institution_id}/people")
def people_picker(
    institution_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    """Least-privilege directory (id + name of ACTIVE members only) for people who must pick
    a person for a duty they hold (appointments, assignments, expert engagement)."""
    perms = ("institution.user.read", "committee.appointment.manage", "committee.assignment.manage")
    allowed = any(
        g.institution_id == institution_id and set(perms) & set(principal.catalog.role_permissions.get(g.role_key, ()))
        for g in principal.grants
    )
    if not allowed:
        raise deny(request, principal, action="people.list", reason="no_permission", institution_id=institution_id)
    rows = db.execute(
        select(User.id, User.full_name)
        .join(InstitutionMembership, InstitutionMembership.user_id == User.id)
        .where(
            InstitutionMembership.institution_id == institution_id,
            InstitutionMembership.status == "active",
            User.status == "active",
        )
        .order_by(User.full_name)
    ).all()
    return [{"id": str(i), "full_name": n} for i, n in rows]


@router.post("/institutions/{institution_id}/invitations", status_code=201)
def invite_member(
    institution_id: uuid.UUID,
    body: InviteIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    authorize(
        request,
        principal,
        "institution.user.invite",
        institution_id=institution_id,
        object_type="institution",
        object_id=institution_id,
    )
    inst = _get(db, Institution, institution_id)
    if body.role_key and principal.catalog.role_granted_via.get(body.role_key) != "institution_admin":
        raise deny(
            request,
            principal,
            action="role.grant",
            reason="escalation_blocked:role_not_institution_grantable",
            institution_id=inst.id,
            details={"role_key": body.role_key},
        )
    user, m, token = _invite(request, db, principal, inst, body.email, body.full_name)
    ra = (
        _grant(request, db, principal, inst.id, user.id, body.role_key, committee_id=body.committee_id)
        if body.role_key
        else None
    )
    _commit(db)
    s = settings_of(request)
    if token:
        mail.send_activation(s, user.email, user.full_name, token, inst.name)
    else:
        mail.send_added_to_institution(s, user.email, user.full_name, inst.name)
    return {"membership_id": str(m.id), "role_assignment_id": str(ra.id) if ra else None, "status": "invited"}


def _set_membership(request, db, principal, institution_id, user_id, new_status, reason):
    authorize(
        request,
        principal,
        "institution.membership.manage",
        institution_id=institution_id,
        object_type="membership",
        object_id=user_id,
    )
    if user_id == principal.user.id:
        raise deny(
            request,
            principal,
            action="membership.status_change",
            reason="self_modification",
            institution_id=institution_id,
            object_type="user",
            object_id=user_id,
        )
    m = db.execute(
        select(InstitutionMembership).where(
            InstitutionMembership.institution_id == institution_id, InstitutionMembership.user_id == user_id
        )
    ).scalar_one_or_none()
    if m is None:
        raise _nf()
    before = m.status
    m.status, m.status_changed_by, m.status_changed_at = new_status, principal.user.id, clock_of(request).now()
    _audit(
        request,
        db,
        principal,
        action=f"membership.{'suspended' if new_status == 'suspended' else 'reactivated'}",
        outcome="success",
        institution_id=institution_id,
        object_type="user",
        object_id=user_id,
        details={"before": before, "after": new_status, "reason": reason},
    )
    _commit(db)
    return {"membership_status": m.status}


@router.post("/institutions/{institution_id}/members/{user_id}/suspend")
def suspend_membership(
    institution_id: uuid.UUID,
    user_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    return _set_membership(request, db, principal, institution_id, user_id, "suspended", body.reason)


@router.post("/institutions/{institution_id}/members/{user_id}/reactivate")
def reactivate_membership(
    institution_id: uuid.UUID,
    user_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    return _set_membership(request, db, principal, institution_id, user_id, "active", body.reason)


# --- role assignments -------------------------------------------------------------------------------------------
@router.get("/institutions/{institution_id}/role-assignments")
def list_role_assignments(
    institution_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    authorize(request, principal, "institution.user.read", institution_id=institution_id)
    now = clock_of(request).now()
    rows = db.execute(
        select(RoleAssignment)
        .where(RoleAssignment.institution_id == institution_id)
        .order_by(RoleAssignment.granted_at.desc())
    ).scalars()
    return [_ra_out(db, r, now) for r in rows]


@router.post("/institutions/{institution_id}/role-assignments", status_code=201)
def grant_role(
    institution_id: uuid.UUID,
    body: RoleGrantIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    _get(db, Institution, institution_id)
    if principal.catalog.role_granted_via.get(body.role_key) == "study_engagement":
        raise AppError(
            "Study engagements are created from the study (subject expert).",
            code="use_study_engagement",
            status_code=422,
        )
    ra = _grant(
        request,
        db,
        principal,
        institution_id,
        body.user_id,
        body.role_key,
        committee_id=body.committee_id,
        valid_until=body.valid_until,
    )
    _commit(db)
    return _ra_out(db, ra, clock_of(request).now())


@router.post("/role-assignments/{assignment_id}/revoke")
def revoke_role(
    assignment_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    ra = _get(db, RoleAssignment, assignment_id)
    common = dict(
        institution_id=ra.institution_id,
        object_type="role_assignment",
        object_id=ra.id,
        details={"role_key": ra.role_key},
    )
    if ra.user_id == principal.user.id:
        raise deny(request, principal, action="role.revoke", reason="self_modification", **common)
    via = principal.catalog.role_granted_via.get(ra.role_key)
    if via == "platform_admin":
        d = check(request, principal, "platform.institution_admin.assign")
    elif via == "institution_admin":
        d = check(request, principal, "institution.role.assign", institution_id=ra.institution_id)
    elif via == "study_engagement":
        study = db.get(Study, ra.study_id)
        d = (
            check(
                request,
                principal,
                "committee.assignment.manage",
                institution_id=ra.institution_id,
                committee_id=study.committee_id,
            )
            if study
            else policy.Decision(False, "not_found")
        )
    else:
        d = policy.Decision(False, "not_revocable_here")
    if not d.allowed:
        raise deny(request, principal, action="role.revoke", reason=d.reason, **common)
    if ra.status != "active":
        raise AppError("Role assignment is not active.", code="not_active", status_code=409)
    ra.status, ra.revoked_by, ra.revoked_at, ra.revocation_reason = (
        "revoked",
        principal.user.id,
        clock_of(request).now(),
        body.reason,
    )
    _audit(
        request,
        db,
        principal,
        action="role.revoked",
        outcome="success",
        **{**common, "details": {"role_key": ra.role_key, "user_id": str(ra.user_id), "reason": body.reason}},
    )
    _commit(db)
    return _ra_out(db, ra, clock_of(request).now())


# --- platform account administration ---------------------------------------------------------------------------
@router.get("/admin/users")
def admin_users(
    request: Request,
    q: str = Query(default="", max_length=100),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    authorize(request, principal, "platform.account.manage")
    stmt = select(User).order_by(User.created_at.desc()).limit(200)
    if q:
        stmt = stmt.where(User.email_normalized.contains(q.lower()) | User.full_name.ilike(f"%{q}%"))
    return [
        {
            "id": str(u.id),
            "email": u.email,
            "full_name": u.full_name,
            "status": u.status,
            "is_synthetic": u.is_synthetic,
        }
        for u in db.execute(stmt).scalars()
    ]


@router.post("/admin/users/{user_id}/{action}")
def admin_account_action(
    user_id: uuid.UUID,
    action: str,
    body: ReasonIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    targets = {"suspend": "suspended", "disable": "disabled", "reactivate": "active"}
    if action not in targets:
        raise _nf()
    authorize(request, principal, "platform.account.manage", object_type="user", object_id=user_id)
    if user_id == principal.user.id:
        raise deny(
            request,
            principal,
            action=f"account.{action}",
            reason="self_modification",
            object_type="user",
            object_id=user_id,
        )
    user = _get(db, User, user_id)
    now = clock_of(request).now()
    before = user.status
    if action == "reactivate" and before not in ("suspended", "disabled"):
        raise AppError(
            "Only suspended or disabled accounts can be reactivated.", code="invalid_transition", status_code=409
        )
    if action != "reactivate" and before not in ("active", "suspended", "pending_verification", "invited"):
        raise AppError("Invalid status transition.", code="invalid_transition", status_code=409)
    user.status, user.status_changed_at = targets[action], now
    revoked = idsvc.revoke_sessions(db, user.id, now, f"account_{targets[action]}") if action != "reactivate" else 0
    _audit(
        request,
        db,
        principal,
        action=f"account.{targets[action]}",
        outcome="success",
        object_type="user",
        object_id=user.id,
        details={"before": before, "after": user.status, "reason": body.reason, "sessions_revoked": revoked},
    )
    audit.security(
        db,
        event_type=f"account.{targets[action]}",
        outcome="success",
        user_id=user.id,
        correlation_id=client_meta(request).correlation_id,
        details={"sessions_revoked": revoked},
    )
    _commit(db)
    return {"id": str(user.id), "status": user.status, "sessions_revoked": revoked}


# --- appointments --------------------------------------------------------------------------------------------
@router.get("/committees/{committee_id}/appointments")
def list_appointments(
    committee_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    c = _get(db, EthicsCommittee, committee_id)
    authorize(
        request,
        principal,
        "committee.member.read",
        institution_id=c.institution_id,
        committee_id=c.id,
        object_type="committee",
        object_id=c.id,
    )
    tz = db.get(Institution, c.institution_id).timezone
    now = clock_of(request).now()
    rows = db.execute(
        select(Appointment).where(Appointment.committee_id == c.id).order_by(Appointment.created_at.desc())
    ).scalars()
    return {"committee": _committee_out(c), "timezone": tz, "appointments": [_ap_out(db, a, tz, now) for a in rows]}


@router.post("/committees/{committee_id}/appointments", status_code=201)
def record_appointment(
    committee_id: uuid.UUID,
    body: AppointmentIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    c = _get(db, EthicsCommittee, committee_id)
    authorize(
        request,
        principal,
        "committee.appointment.manage",
        institution_id=c.institution_id,
        committee_id=c.id,
        object_type="committee",
        object_id=c.id,
    )
    common = dict(
        institution_id=c.institution_id,
        committee_id=c.id,
        object_type="user",
        object_id=body.user_id,
        details={"category": body.category},
    )
    if body.user_id == principal.user.id:
        raise deny(request, principal, action="appointment.record", reason="self_appointment", **common)
    if body.category not in APPOINTMENT_CATEGORIES:
        raise AppError("Unknown appointment category.", code="invalid_category", status_code=422)
    if body.end_date and body.end_date < body.start_date:
        raise AppError("End date must not be before start date.", code="invalid_term", status_code=422)
    if c.status != "active":
        raise AppError("Committee is not active.", code="committee_inactive", status_code=409)
    if _active_member(db, c.institution_id, body.user_id) is None:
        raise AppError("The person is not an active member of this institution.", code="not_member", status_code=422)
    if db.execute(
        text("SELECT appointment_would_conflict(:u, :i)"), {"u": body.user_id, "i": c.institution_id}
    ).scalar():
        raise deny(
            request,
            principal,
            action="appointment.record",
            reason="incompatible_roles_FR-IAM-01",
            message="Head of Institution cannot be appointed to the EC (FR-IAM-01).",
            status_code=409,
            code="incompatible_roles",
            **common,
        )
    if body.category in SINGLE_HOLDER_CATEGORIES:
        clash = (
            db.execute(
                select(Appointment).where(
                    Appointment.committee_id == c.id,
                    Appointment.category == body.category,
                    Appointment.status.in_(("active", "suspended")),
                )
            )
            .scalars()
            .all()
        )
        for other in clash:
            if (other.end_date is None or other.end_date >= body.start_date) and (
                body.end_date is None or body.end_date >= other.start_date
            ):
                raise AppError(
                    f"An overlapping {body.category} appointment already exists.", code="overlap", status_code=409
                )
    agreement = (
        datetime.combine(body.confidentiality_agreement_on, datetime.min.time()).replace(
            tzinfo=clock_of(request).now().tzinfo
        )
        if body.confidentiality_agreement_on
        else None
    )
    a = Appointment(
        id=uuid.uuid4(),
        institution_id=c.institution_id,
        committee_id=c.id,
        user_id=body.user_id,
        category=body.category,
        affiliated=body.affiliated,
        appointing_authority=body.appointing_authority,
        letter_reference=body.letter_reference,
        tor_reference=body.tor_reference,
        start_date=body.start_date,
        end_date=body.end_date,
        confidentiality_agreement_at=agreement,
        recorded_by=principal.user.id,
    )
    db.add(a)
    db.flush()
    _audit(
        request,
        db,
        principal,
        action="appointment.recorded",
        outcome="success",
        institution_id=c.institution_id,
        committee_id=c.id,
        object_type="appointment",
        object_id=a.id,
        details={
            "user_id": str(a.user_id),
            "category": a.category,
            "start_date": _iso(a.start_date),
            "end_date": _iso(a.end_date),
            "letter_reference": a.letter_reference,
        },
    )
    _commit(db)
    tz = db.get(Institution, c.institution_id).timezone
    return _ap_out(db, a, tz, clock_of(request).now())


_AP_TRANSITIONS = {
    "suspend": ({"active"}, "suspended"),
    "reinstate": ({"suspended"}, "active"),
    "revoke": ({"active", "suspended"}, "revoked"),
}


@router.post("/appointments/{appointment_id}/{action}")
def change_appointment(
    appointment_id: uuid.UUID,
    action: str,
    body: ReasonIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    if action not in _AP_TRANSITIONS:
        raise _nf()
    a = _get(db, Appointment, appointment_id)
    authorize(
        request,
        principal,
        "committee.appointment.manage",
        institution_id=a.institution_id,
        committee_id=a.committee_id,
        object_type="appointment",
        object_id=a.id,
    )
    if a.user_id == principal.user.id:
        raise deny(
            request,
            principal,
            action=f"appointment.{action}",
            reason="self_modification",
            institution_id=a.institution_id,
            committee_id=a.committee_id,
            object_type="appointment",
            object_id=a.id,
        )
    allowed_from, target = _AP_TRANSITIONS[action]
    if a.status not in allowed_from:
        raise AppError(
            f"Cannot {action} an appointment that is {a.status}.", code="invalid_transition", status_code=409
        )
    before = a.status
    a.status, a.status_changed_by, a.status_changed_at, a.status_reason = (
        target,
        principal.user.id,
        clock_of(request).now(),
        body.reason,
    )
    _audit(
        request,
        db,
        principal,
        action="appointment.status_changed",
        outcome="success",
        institution_id=a.institution_id,
        committee_id=a.committee_id,
        object_type="appointment",
        object_id=a.id,
        details={"before": before, "after": target, "reason": body.reason, "user_id": str(a.user_id)},
    )
    _commit(db)
    return _ap_out(db, a, db.get(Institution, a.institution_id).timezone, clock_of(request).now())


@router.post("/appointments/{appointment_id}/confidentiality-agreement")
def record_agreement(
    appointment_id: uuid.UUID,
    body: AgreementIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    a = _get(db, Appointment, appointment_id)
    scope = dict(institution_id=a.institution_id, committee_id=a.committee_id)
    if not (
        check(request, principal, "committee.appointment.manage", **scope).allowed
        or check(request, principal, "committee.assignment.manage", **scope).allowed
    ):
        raise deny(
            request,
            principal,
            action="appointment.agreement",
            reason="no_permission",
            object_type="appointment",
            object_id=a.id,
            **scope,
        )
    if a.user_id == principal.user.id:
        raise deny(
            request,
            principal,
            action="appointment.agreement",
            reason="self_modification",
            object_type="appointment",
            object_id=a.id,
            **scope,
        )
    a.confidentiality_agreement_at = datetime.combine(body.signed_on, datetime.min.time()).replace(
        tzinfo=clock_of(request).now().tzinfo
    )
    _audit(
        request,
        db,
        principal,
        action="appointment.confidentiality_agreement_recorded",
        outcome="success",
        object_type="appointment",
        object_id=a.id,
        details={"signed_on": _iso(body.signed_on)},
        **scope,
    )
    _commit(db)
    return _ap_out(db, a, db.get(Institution, a.institution_id).timezone, clock_of(request).now())


# --- studies (minimal synthetic fixture) ------------------------------------------------------------------
STUDY_ACTIONS = [
    "study.owner.read",
    "study.read_confidential",
    "study.review.submit",
    "study.vote.cast",
    "study.conflict.declare",
]


def _study(request: Request, db: Session, principal: Principal, study_id: uuid.UUID):
    loaded = load_study_facts(db, study_id, principal.user.id)
    if loaded is None:
        # RLS hides other tenants' studies: same answer as a non-existent id (no IDOR oracle).
        audit.write_independently(
            request.app.state.session_factory,
            principal.ctx,
            audit.security,
            event_type="authz.not_found",
            outcome="denied",
            user_id=principal.user.id,
            correlation_id=client_meta(request).correlation_id,
            details={"object_type": "study", "object_id": str(study_id)},
        )
        raise _nf()
    return loaded


@router.get("/me/studies")
def my_studies(request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    out = []
    for st in db.execute(select(Study).order_by(Study.reference_code)).scalars():
        _, facts = load_study_facts(db, st.id, principal.user.id)
        acc = {a: check(request, principal, a, study=facts).allowed for a in STUDY_ACTIONS}
        if acc["study.read_confidential"] or acc["study.owner.read"] or facts.recused:
            out.append(
                {
                    "id": str(st.id),
                    "reference_code": st.reference_code,
                    "title": st.title,
                    "committee_id": str(st.committee_id),
                    "recused": facts.recused,
                    "assigned": facts.has_active_assignment,
                    "access": acc,
                }
            )
    return out


@router.get("/studies/{study_id}")
def get_study(
    study_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    st, facts = _study(request, db, principal, study_id)
    confidential = check(request, principal, "study.read_confidential", study=facts)
    if not confidential.allowed and not check(request, principal, "study.owner.read", study=facts).allowed:
        raise deny(
            request,
            principal,
            action="authz:study.read_confidential",
            reason=confidential.reason,
            institution_id=st.institution_id,
            committee_id=st.committee_id,
            object_type="study",
            object_id=st.id,
        )
    _audit(
        request,
        db,
        principal,
        action="study.accessed",
        outcome="success",
        institution_id=st.institution_id,
        committee_id=st.committee_id,
        object_type="study",
        object_id=st.id,
        details={"level": "confidential" if confidential.allowed else "owner_summary"},
    )
    db.commit()
    body = {
        "id": str(st.id),
        "reference_code": st.reference_code,
        "title": st.title,
        "is_synthetic": st.is_synthetic,
        "committee_id": str(st.committee_id),
        "access_level": "confidential" if confidential.allowed else "owner_summary",
    }
    if confidential.allowed:
        body["confidential_section"] = "SYNTHETIC PLACEHOLDER - confidential EC review content would appear here (F6)."
    return body


@router.get("/studies/{study_id}/access")
def study_access(
    study_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    """Explains the CURRENT user's own permissions for the study (no data about others)."""
    st, facts = _study(request, db, principal, study_id)
    return {
        "study_id": str(st.id),
        "recused": facts.recused,
        "assigned": facts.has_active_assignment,
        "decisions": {
            a: {"allowed": (d := check(request, principal, a, study=facts)).allowed, "reason": d.reason}
            for a in STUDY_ACTIONS
        },
    }


def _require_assignment_manager(request, db, principal, st, facts, action):
    authorize(
        request,
        principal,
        "committee.assignment.manage",
        institution_id=st.institution_id,
        committee_id=st.committee_id,
        object_type="study",
        object_id=st.id,
    )
    if facts.recused:  # a conflicted Member Secretary may not manage that study
        raise deny(
            request,
            principal,
            action=action,
            reason="actor_recused",
            institution_id=st.institution_id,
            committee_id=st.committee_id,
            object_type="study",
            object_id=st.id,
        )


@router.get("/studies/{study_id}/assignments")
def list_assignments(
    study_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    st, facts = _study(request, db, principal, study_id)
    _require_assignment_manager(request, db, principal, st, facts, "assignment.list")
    rows = db.execute(
        select(ReviewAssignment).where(ReviewAssignment.study_id == st.id).order_by(ReviewAssignment.assigned_at.desc())
    ).scalars()
    conflicts = db.execute(select(ConflictDeclaration).where(ConflictDeclaration.study_id == st.id)).scalars()
    return {
        "assignments": [
            {
                "id": str(r.id),
                "user": _user_brief(db, r.user_id),
                "assignment_role": r.assignment_role,
                "status": r.status,
                "assigned_at": _iso(r.assigned_at),
            }
            for r in rows
        ],
        "conflicts": [
            {
                "id": str(c.id),
                "user": _user_brief(db, c.user_id),
                "recused": c.recused,
                "declared_at": _iso(c.declared_at),
            }
            for c in conflicts
        ],
    }


@router.post("/studies/{study_id}/assignments", status_code=201)
def assign_reviewer(
    study_id: uuid.UUID,
    body: AssignmentIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    st, facts = _study(request, db, principal, study_id)
    _require_assignment_manager(request, db, principal, st, facts, "assignment.create")
    common = dict(
        institution_id=st.institution_id,
        committee_id=st.committee_id,
        object_type="study",
        object_id=st.id,
        details={"reviewer": str(body.user_id), "assignment_role": body.assignment_role},
    )
    if body.user_id == principal.user.id:
        raise deny(request, principal, action="assignment.create", reason="self_assignment", **common)
    target_conflict = db.execute(
        select(ConflictDeclaration.id).where(
            ConflictDeclaration.study_id == st.id,
            ConflictDeclaration.user_id == body.user_id,
            ConflictDeclaration.recused.is_(True),
        )
    ).first()
    if target_conflict:
        raise deny(
            request,
            principal,
            action="assignment.create",
            reason="reviewer_recused",
            message="This person has declared a conflict of interest for the study.",
            status_code=409,
            code="reviewer_conflicted",
            **common,
        )
    committee = db.get(EthicsCommittee, st.committee_id)
    now = clock_of(request).now()
    appointment_id = None
    if body.assignment_role in ("primary_reviewer", "secondary_reviewer"):
        valid = [
            a
            for a in _valid_appointments(db, body.user_id, committee, now)
            if CATEGORY_ROLE[a.category] in REVIEWER_ROLES
        ]
        if not valid:
            raise AppError(
                "Reviewer needs a currently valid member appointment in this committee.",
                code="no_valid_appointment",
                status_code=422,
            )
        appointment_id = valid[0].id
    else:
        invitee = [a for a in _valid_appointments(db, body.user_id, committee, now) if a.category == "special_invitee"]
        engaged = (
            db.execute(
                select(RoleAssignment).where(
                    RoleAssignment.user_id == body.user_id,
                    RoleAssignment.study_id == st.id,
                    RoleAssignment.role_key == "external_expert",
                    RoleAssignment.status == "active",
                )
            )
            .scalars()
            .all()
        )
        engaged = [r for r in engaged if r.valid_until is None or now < r.valid_until]
        if not invitee and not engaged:
            raise AppError(
                "Subject experts need an active study engagement or special-invitee appointment.",
                code="no_engagement",
                status_code=422,
            )
        appointment_id = invitee[0].id if invitee else None
    r = ReviewAssignment(
        institution_id=st.institution_id,
        study_id=st.id,
        user_id=body.user_id,
        appointment_id=appointment_id,
        assignment_role=body.assignment_role,
        assigned_by=principal.user.id,
    )
    db.add(r)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError("This person is already assigned to the study.", code="duplicate", status_code=409) from exc
    _audit(
        request,
        db,
        principal,
        action="assignment.created",
        outcome="success",
        **{**common, "object_type": "review_assignment", "object_id": r.id},
    )
    _commit(db)
    return {"id": str(r.id), "status": r.status}


@router.post("/studies/{study_id}/assignments/{assignment_id}/withdraw")
def withdraw_assignment(
    study_id: uuid.UUID,
    assignment_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    st, facts = _study(request, db, principal, study_id)
    _require_assignment_manager(request, db, principal, st, facts, "assignment.withdraw")
    r = _get(db, ReviewAssignment, assignment_id)
    if r.study_id != st.id or r.status != "active":
        raise _nf()
    r.status, r.withdrawn_by, r.withdrawn_at = "withdrawn", principal.user.id, clock_of(request).now()
    _audit(
        request,
        db,
        principal,
        action="assignment.withdrawn",
        outcome="success",
        institution_id=st.institution_id,
        committee_id=st.committee_id,
        object_type="review_assignment",
        object_id=r.id,
        details={"reason": body.reason},
    )
    _commit(db)
    return {"id": str(r.id), "status": r.status}


@router.post("/studies/{study_id}/experts", status_code=201)
def engage_expert(
    study_id: uuid.UUID,
    body: ExpertIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    st, facts = _study(request, db, principal, study_id)
    _require_assignment_manager(request, db, principal, st, facts, "expert.engage")
    now = clock_of(request).now()
    if not (now < body.valid_until <= now + timedelta(days=180)):
        raise AppError(
            "Engagement must end in the future and within 180 days.", code="invalid_validity", status_code=422
        )
    agreement = datetime.combine(body.confidentiality_agreement_on, datetime.min.time()).replace(tzinfo=now.tzinfo)
    ra = _grant(
        request,
        db,
        principal,
        st.institution_id,
        body.user_id,
        "external_expert",
        study_id=st.id,
        valid_until=body.valid_until,
        agreement_at=agreement,
    )
    _commit(db)
    return _ra_out(db, ra, now)


@router.post("/studies/{study_id}/conflicts", status_code=201)
def declare_conflict(
    study_id: uuid.UUID,
    body: ConflictIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    st, facts = _study(request, db, principal, study_id)
    target = body.user_id or principal.user.id
    common = dict(institution_id=st.institution_id, committee_id=st.committee_id, object_type="study", object_id=st.id)
    if target == principal.user.id:
        authorize(request, principal, "study.conflict.declare", study=facts, object_type="study", object_id=st.id)
    else:
        _require_assignment_manager(request, db, principal, st, facts, "conflict.record")
        if _active_member(db, st.institution_id, target) is None:
            raise AppError(
                "The person is not an active member of this institution.", code="not_member", status_code=422
            )
    c = ConflictDeclaration(
        institution_id=st.institution_id,
        study_id=st.id,
        user_id=target,
        nature=body.nature,
        recused=True,
        declared_by=principal.user.id,
    )
    db.add(c)
    withdrawn = 0
    for r in db.execute(
        select(ReviewAssignment).where(
            ReviewAssignment.study_id == st.id, ReviewAssignment.user_id == target, ReviewAssignment.status == "active"
        )
    ).scalars():
        r.status, r.withdrawn_by, r.withdrawn_at = "withdrawn", principal.user.id, clock_of(request).now()
        withdrawn += 1
    db.flush()
    _audit(
        request,
        db,
        principal,
        action="conflict.declared",
        outcome="success",
        **{**common, "object_type": "conflict_declaration", "object_id": c.id},
        details={
            "user_id": str(target),
            "recused": True,
            "self_declared": target == principal.user.id,
            "assignments_withdrawn": withdrawn,
        },
    )
    _commit(db)
    return {"id": str(c.id), "recused": True, "assignments_withdrawn": withdrawn}


# --- audit & security log ---------------------------------------------------------------------------------
def _audit_out(e: GovernanceAuditEntry) -> dict:
    return {
        "seq": e.chain_seq,
        "occurred_at": _iso(e.occurred_at),
        "actor_user_id": str(e.actor_user_id) if e.actor_user_id else None,
        "actor_roles": e.actor_roles,
        "action": e.action,
        "outcome": e.outcome,
        "institution_id": str(e.institution_id) if e.institution_id else None,
        "committee_id": str(e.committee_id) if e.committee_id else None,
        "object_type": e.object_type,
        "object_id": e.object_id,
        "details": e.details,
        "correlation_id": e.correlation_id,
        "record_class": e.record_class,
    }


@router.get("/institutions/{institution_id}/audit")
def institution_audit(
    institution_id: uuid.UUID,
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    authorize(
        request,
        principal,
        "institution.audit.read",
        institution_id=institution_id,
        object_type="audit",
        object_id=institution_id,
    )
    rows = db.execute(
        select(GovernanceAuditEntry)
        .where(GovernanceAuditEntry.institution_id == institution_id)
        .order_by(GovernanceAuditEntry.chain_seq.desc())
        .limit(limit)
    ).scalars()
    return [_audit_out(e) for e in rows]


@router.get("/admin/security-log")
def security_log(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    authorize(request, principal, "platform.security_log.read", object_type="security_log")
    rows = db.execute(select(SecurityLogEntry).order_by(SecurityLogEntry.id.desc()).limit(limit)).scalars()
    return [
        {
            "id": e.id,
            "occurred_at": _iso(e.occurred_at),
            "event_type": e.event_type,
            "outcome": e.outcome,
            "user_id": str(e.user_id) if e.user_id else None,
            "client_ip": str(e.client_ip) if e.client_ip else None,
            "correlation_id": e.correlation_id,
            "details": e.details,
            "record_class": e.record_class,
        }
        for e in rows
    ]


@router.get("/admin/audit/integrity")
def audit_integrity(request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    authorize(request, principal, "platform.security_log.read", object_type="audit_chain")
    broken = db.execute(text("SELECT governance_audit_verify()")).scalar()
    total = db.execute(text("SELECT count(*) FROM governance_audit_trail WHERE institution_id IS NULL")).scalar()
    return {"chain_intact": broken is None, "first_broken_seq": broken, "platform_visible_entries": total}


@router.get("/admin/record-classes")
def record_classes(request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    authorize(request, principal, "platform.security_log.read", object_type="record_classes")
    from app.modules.audit.models import RecordClass

    return [
        {
            "id": r.id,
            "name": r.name,
            "basis_type": r.basis_type,
            "statutory_minimum_days": r.statutory_minimum_days,
            "configured_retention_days": r.configured_retention_days,
            "policy_status": r.policy_status,
            "automatic_disposal_enabled": r.automatic_disposal_enabled,
        }
        for r in db.execute(select(RecordClass).order_by(RecordClass.id)).scalars()
    ]
