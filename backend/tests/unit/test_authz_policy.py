"""Pure ENG-08 policy tests with an injectable FixedClock (no database)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.clock import FixedClock
from app.engines.authz import policy
from app.engines.authz.model import AppointmentView, RoleAssignmentView, StudyFacts, Subject

IST = ZoneInfo("Asia/Kolkata")
INST, OTHER_INST, EC = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
ROLE_PERMS = {
    "ec_member": frozenset(
        {
            "study.read_confidential",
            "study.review.submit",
            "study.vote.cast",
            "study.conflict.declare",
            "committee.member.read",
        }
    ),
    "ec_chair": frozenset(
        {
            "study.read_confidential",
            "study.review.submit",
            "study.vote.cast",
            "study.conflict.declare",
            "committee.member.read",
        }
    ),
    "institution_admin": frozenset({"institution.user.read", "institution.role.assign"}),
    "researcher": frozenset({"study.owner.read"}),
}
MFA = {"ec_member": True, "ec_chair": True, "institution_admin": True, "researcher": False}
SCOPE = {
    "study.read_confidential": "study",
    "study.review.submit": "study",
    "study.vote.cast": "study",
    "study.conflict.declare": "study",
    "study.owner.read": "study",
    "committee.member.read": "committee",
    "institution.user.read": "institution",
    "institution.role.assign": "institution",
}
CONF = {k: k in ("study.read_confidential", "study.review.submit", "study.vote.cast") for k in SCOPE}


def ap(category="clinician", start=date(2026, 1, 1), end=None, status="active", agreement=True, created=None):
    return AppointmentView(
        id=uuid.uuid4(),
        institution_id=INST,
        committee_id=EC,
        category=category,
        status=status,
        start_date=start,
        end_date=end,
        timezone="Asia/Kolkata",
        confidentiality_agreement_at=datetime(2026, 1, 1, tzinfo=IST) if agreement else None,
        created_at=created or datetime(2026, 1, 1, tzinfo=IST),
    )


def subject(appointments=(), ras=(), mfa=True, status="active", institutions=(INST,), enrolled=True):
    return Subject(
        user_id=uuid.uuid4(),
        user_status=status,
        mfa_enrolled=enrolled,
        session_mfa_verified=mfa,
        active_institutions=set(institutions),
        role_assignments=list(ras),
        appointments=list(appointments),
    )


def study(subj, *, recused=False, assigned=True, owner=None, inst=INST):
    """Assignments are bound to the reviewer's appointment (as recorded by the loader)."""
    ids = frozenset(a.id for a in subj.appointments) if assigned else frozenset()
    return StudyFacts(
        id=uuid.uuid4(),
        institution_id=inst,
        committee_id=EC,
        owner_user_id=owner or uuid.uuid4(),
        recused=recused,
        active_assignment_appointment_ids=ids,
        has_active_assignment=assigned,
    )


def decide(subj, perm, now, **kw):
    return policy.decide(
        subj,
        perm,
        now=now,
        role_permissions=ROLE_PERMS,
        role_requires_mfa=MFA,
        permission_scope=SCOPE,
        permission_confidential=CONF,
        **kw,
    )


NOW = datetime(2026, 6, 15, 12, 0, tzinfo=IST)


def test_assigned_member_allowed():
    s = subject([ap()])
    assert decide(s, "study.read_confidential", NOW, study=study(s)).allowed


@pytest.mark.parametrize(
    "kwargs,reason",
    [
        ({"assigned": False}, "not_assigned"),
        ({"recused": True}, "recused"),
        ({"inst": OTHER_INST}, "outside_institution_scope"),
    ],
)
def test_member_denials(kwargs, reason):
    s = subject([ap()])
    d = decide(s, "study.read_confidential", NOW, study=study(s, **kwargs))
    assert not d.allowed and d.reason == reason


def test_chair_is_committee_wide_but_recusal_wins():
    s = subject([ap("chair")])
    assert decide(s, "study.read_confidential", NOW, study=study(s, assigned=False)).allowed
    assert decide(s, "study.read_confidential", NOW, study=study(s, assigned=False, recused=True)).reason == "recused"


def test_recused_member_may_still_declare_conflict():
    s = subject([ap()])
    assert decide(s, "study.conflict.declare", NOW, study=study(s, recused=True)).allowed


def test_missing_agreement_blocks_confidential_only():
    s = subject([ap(agreement=False)])
    d = decide(s, "study.read_confidential", NOW, study=study(s))
    assert d.reason == "confidentiality_agreement_missing"
    assert decide(s, "committee.member.read", NOW, institution_id=INST, committee_id=EC).allowed


def test_mfa_required_for_staff():
    s = subject([ap()], mfa=False)
    assert decide(s, "study.read_confidential", NOW, study=study(s)).reason == "mfa_required"


@pytest.mark.parametrize("status", ["suspended", "disabled", "invited", "pending_verification"])
def test_inactive_account_denied(status):
    s = subject([ap()], status=status)
    assert decide(s, "study.read_confidential", NOW, study=study(s)).reason == "account_inactive"


def test_unknown_permission_denied_by_default():
    s = subject([ap()])
    assert decide(s, "study.approve", NOW, study=study(s)).reason == "unknown_permission"


def test_admin_has_no_study_rights():
    s = subject(
        ras=[
            RoleAssignmentView(
                uuid.uuid4(),
                "institution_admin",
                INST,
                None,
                None,
                "active",
                datetime(2026, 1, 1, tzinfo=IST),
                None,
                None,
            )
        ]
    )
    for perm in ("study.read_confidential", "study.vote.cast", "study.review.submit"):
        assert not decide(s, perm, NOW, study=study(s)).allowed
    assert decide(s, "institution.user.read", NOW, institution_id=INST).allowed
    assert not decide(s, "institution.user.read", NOW, institution_id=OTHER_INST).allowed


def test_researcher_owner_only():
    ra = RoleAssignmentView(
        uuid.uuid4(), "researcher", INST, None, None, "active", datetime(2026, 1, 1, tzinfo=IST), None, None
    )
    s = subject(ras=[ra], mfa=False, enrolled=False)  # researchers need no MFA unless enrolled
    assert decide(s, "study.owner.read", NOW, study=study(s, owner=s.user_id, assigned=False)).allowed
    assert decide(s, "study.owner.read", NOW, study=study(s, assigned=False)).reason == "not_owner"


# --- appointment validity boundaries (FR-APP-06-R1) -------------------------------------------------
END = date(2026, 6, 30)


@pytest.mark.parametrize(
    "at,valid",
    [
        (datetime.combine(END, time(23, 58, 59), tzinfo=IST), True),
        (datetime.combine(END, time(23, 59), tzinfo=IST), False),  # end + 1 min of the last valid minute
        (datetime.combine(END + timedelta(days=1), time(0, 0), tzinfo=IST), False),
        (datetime(2025, 12, 31, 23, 59, tzinfo=IST), False),  # before start
        (datetime(2026, 1, 1, 0, 0, tzinfo=IST), True),
    ],
)
def test_expiry_boundary_in_institution_time(at, valid):
    clock = FixedClock(at)
    assert policy.appointment_valid(ap(end=END), clock.now()) is valid


def test_expiry_boundary_is_timezone_correct_from_utc_clock():
    expiry_utc = datetime.combine(END, time(23, 59), tzinfo=IST).astimezone(ZoneInfo("UTC"))
    clock = FixedClock(expiry_utc - timedelta(seconds=1))
    assert policy.appointment_valid(ap(end=END), clock.now())
    clock.advance(seconds=1)
    assert not policy.appointment_valid(ap(end=END), clock.now())


def test_renewal_continuity_only_when_recorded_before_expiry():
    old = ap(end=END)
    expiry = datetime.combine(END, time(23, 59), tzinfo=IST)
    timely = ap(start=END + timedelta(days=1), created=expiry - timedelta(days=3))
    late = ap(start=END + timedelta(days=1), created=expiry + timedelta(hours=1))
    at = expiry + timedelta(seconds=30)
    assert policy.appointment_valid(old, at, [old, timely])
    assert not policy.appointment_valid(old, at, [old, late])


@pytest.mark.parametrize("status", ["suspended", "revoked", "ended"])
def test_non_active_appointment_grants_nothing(status):
    s = subject([ap(status=status)])
    assert not decide(s, "study.read_confidential", NOW, study=study(s)).allowed


def test_role_assignment_validity_window():
    ra = RoleAssignmentView(
        uuid.uuid4(),
        "institution_admin",
        INST,
        None,
        None,
        "active",
        NOW - timedelta(days=1),
        NOW + timedelta(hours=1),
        None,
    )
    s = subject(ras=[ra])
    assert decide(s, "institution.user.read", NOW, institution_id=INST).allowed
    assert not decide(s, "institution.user.read", NOW + timedelta(hours=1), institution_id=INST).allowed


def test_membership_loss_removes_institution_grants():
    ra = RoleAssignmentView(
        uuid.uuid4(), "institution_admin", INST, None, None, "active", NOW - timedelta(days=1), None, None
    )
    s = subject(ras=[ra], institutions=())
    assert not decide(s, "institution.user.read", NOW, institution_id=INST).allowed


def test_assignment_bound_to_expired_appointment_does_not_carry_over():
    """A new appointment does not inherit an assignment made under a previous one."""
    old_ap = ap(end=date(2026, 3, 31))
    new_ap = ap(start=date(2026, 4, 1), created=datetime(2026, 4, 1, tzinfo=IST))
    s = subject([old_ap, new_ap])
    facts = StudyFacts(uuid.uuid4(), INST, EC, uuid.uuid4(), False, frozenset({old_ap.id}), True)
    assert decide(s, "study.review.submit", NOW, study=facts).reason == "not_assigned"
