"""Pure authorisation policy. All inputs are explicit facts; ``now`` comes from the
injectable clock. Deny by default: every path that does not positively match returns a
denial with a reason code (reason codes are for audit/self-explanation, not for
revealing other users' data)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.engines.authz.model import (
    ALLOW,
    CATEGORY_ROLE,
    COMMITTEE_WIDE_ROLES,
    AppointmentView,
    Decision,
    Grant,
    StudyFacts,
    Subject,
)

# FR-APP-06-R1: privileges expire at 23:59 institution time on the end date.
EXPIRY_LOCAL_TIME = time(23, 59)


def appointment_window(ap: AppointmentView) -> tuple[datetime, datetime | None]:
    tz = ZoneInfo(ap.timezone)
    start = datetime.combine(ap.start_date, time(0, 0), tzinfo=tz)
    end = datetime.combine(ap.end_date, EXPIRY_LOCAL_TIME, tzinfo=tz) if ap.end_date else None
    return start, end


def appointment_valid(ap: AppointmentView, now: datetime, all_appointments: list[AppointmentView] = ()) -> bool:
    if ap.status != "active":
        return False
    start, end = appointment_window(ap)
    if now < start:
        return False
    if end is None or now < end:
        return True
    # Renewal recorded BEFORE expiry that starts no later than the day after: continuous.
    for succ in all_appointments:
        if (
            succ.id != ap.id
            and succ.status == "active"
            and succ.committee_id == ap.committee_id
            and succ.category == ap.category
            and succ.created_at < end
            and ap.end_date is not None
            and succ.start_date <= ap.end_date + timedelta(days=1)
            and now < appointment_window(succ)[0]
        ):
            return True
    return False


def requires_mfa(subject: Subject, role_requires_mfa: Mapping[str, bool], now: datetime) -> bool:
    if subject.mfa_enrolled:
        return True
    return any(role_requires_mfa.get(g.role_key, True) for g in effective_grants(subject, now))


def effective_grants(subject: Subject, now: datetime) -> list[Grant]:
    grants: list[Grant] = []
    for ra in subject.role_assignments:
        if ra.status != "active" or now < ra.valid_from or (ra.valid_until and now >= ra.valid_until):
            continue
        if ra.institution_id is not None and ra.institution_id not in subject.active_institutions:
            continue
        grants.append(
            Grant(
                role_key=ra.role_key,
                source="assignment",
                institution_id=ra.institution_id,
                committee_id=ra.committee_id,
                study_id=ra.study_id,
                confidentiality_ok=ra.confidentiality_agreement_at is not None,
            )
        )
    for ap in subject.appointments:
        if ap.institution_id not in subject.active_institutions:
            continue
        if not appointment_valid(ap, now, subject.appointments):
            continue
        grants.append(
            Grant(
                role_key=CATEGORY_ROLE[ap.category],
                source="appointment",
                institution_id=ap.institution_id,
                committee_id=ap.committee_id,
                study_id=None,
                confidentiality_ok=ap.confidentiality_agreement_at is not None,
                appointment_id=ap.id,
            )
        )
    return grants


def _base_checks(subject: Subject, mfa_needed: bool) -> Decision | None:
    if subject.user_status != "active":
        return Decision(False, "account_inactive")
    if mfa_needed and not subject.session_mfa_verified:
        return Decision(False, "mfa_required")
    return None


def decide(
    subject: Subject,
    permission: str,
    *,
    now: datetime,
    role_permissions: Mapping[str, frozenset[str]],
    role_requires_mfa: Mapping[str, bool],
    permission_scope: Mapping[str, str],
    permission_confidential: Mapping[str, bool],
    institution_id: uuid.UUID | None = None,
    committee_id: uuid.UUID | None = None,
    study: StudyFacts | None = None,
) -> Decision:
    scope = permission_scope.get(permission)
    if scope is None:
        return Decision(False, "unknown_permission")
    denied = _base_checks(subject, requires_mfa(subject, role_requires_mfa, now))
    if denied is not None:  # NB: a Decision is falsy when denied - never test it with `if denied:`
        return denied
    grants = [g for g in effective_grants(subject, now) if permission in role_permissions.get(g.role_key, ())]
    if not grants:
        return Decision(False, "no_permission")

    if scope == "global":
        # Globally available content (e.g. published official guidelines): any effective grant
        # that carries the permission suffices. No institution scope, appointment, assignment or
        # study is required - study-level controls apply to study actions, not to guideline access.
        return Decision(True, ALLOW, grants[0].role_key)

    if scope == "platform":
        for g in grants:
            if g.institution_id is None:
                return Decision(True, ALLOW, g.role_key)
        return Decision(False, "no_permission")

    if scope == "institution":
        if institution_id is None or institution_id not in subject.active_institutions:
            return Decision(False, "outside_institution_scope")
        for g in grants:
            if g.institution_id == institution_id and g.committee_id is None and g.study_id is None:
                return Decision(True, ALLOW, g.role_key)
        return Decision(False, "no_permission")

    if scope == "committee":
        if committee_id is None or institution_id is None or institution_id not in subject.active_institutions:
            return Decision(False, "outside_institution_scope")
        for g in grants:
            if g.institution_id != institution_id:
                continue
            if g.committee_id is None and g.study_id is None:  # institution-wide grant
                return Decision(True, ALLOW, g.role_key)
            if g.committee_id == committee_id:
                return Decision(True, ALLOW, g.role_key)
        return Decision(False, "no_permission")

    # scope == "study"
    if study is None:
        return Decision(False, "study_required")
    if study.institution_id not in subject.active_institutions:
        return Decision(False, "outside_institution_scope")
    if study.recused and permission != "study.conflict.declare":
        return Decision(False, "recused")  # recusal overrides every role, including officials
    confidential = permission_confidential.get(permission, False)
    in_tenant = [g for g in grants if g.institution_id == study.institution_id]
    reason = "no_permission"
    for g in in_tenant:
        if permission == "study.owner.read":
            if study.owner_user_id == subject.user_id and g.committee_id is None and g.study_id is None:
                return Decision(True, ALLOW, g.role_key)
            reason = "not_owner"
            continue
        # study-scoped engagement (external expert)
        if g.study_id is not None:
            if g.study_id != study.id:
                continue
        elif g.source == "appointment":
            if g.committee_id != study.committee_id:
                reason = "different_committee"
                continue
        else:
            continue  # institution-wide roles never open study content
        if confidential and not g.confidentiality_ok:
            reason = "confidentiality_agreement_missing"
            continue
        if permission == "study.read_confidential":
            if g.study_id is not None or g.role_key in COMMITTEE_WIDE_ROLES:
                return Decision(True, ALLOW, g.role_key)
            if g.appointment_id in study.active_assignment_appointment_ids:
                return Decision(True, ALLOW, g.role_key)
            reason = "not_assigned"
            continue
        if permission == "study.review.submit":
            if g.appointment_id in study.active_assignment_appointment_ids:
                return Decision(True, ALLOW, g.role_key)
            reason = "not_assigned"
            continue
        # study.vote.cast (eligibility only), study.conflict.declare
        return Decision(True, ALLOW, g.role_key)
    return Decision(False, reason)


def institutions_permitting(
    subject: Subject,
    permission: str,
    *,
    now: datetime,
    role_permissions: Mapping[str, frozenset[str]],
    role_requires_mfa: Mapping[str, bool],
) -> frozenset[uuid.UUID]:
    """Institutions in which the subject currently holds an effective grant (assignment OR valid
    appointment) carrying ``permission``. Used to filter institution-specific content BEFORE
    ranking; empty when the base checks (account status, MFA) fail."""
    if _base_checks(subject, requires_mfa(subject, role_requires_mfa, now)) is not None:
        return frozenset()
    return frozenset(
        g.institution_id
        for g in effective_grants(subject, now)
        if g.institution_id is not None
        and g.institution_id in subject.active_institutions
        and permission in role_permissions.get(g.role_key, ())
    )


def appointment_expiry_instant(ap: AppointmentView) -> datetime | None:
    return appointment_window(ap)[1]


def local_date(now: datetime, tz: str) -> date:
    return now.astimezone(ZoneInfo(tz)).date()
