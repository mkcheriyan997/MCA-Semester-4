"""F2 authorization (DSEC-01 / ENG-08): deny-by-default, tenant isolation, appointment
validity, assignment, recusal, confidentiality agreement, escalation and role separation."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.integration
IST = ZoneInfo("Asia/Kolkata")


def _access(api, study_id):
    r = api.get(f"/studies/{study_id}/access")
    return r.json()["decisions"] if r.status_code == 200 else r.status_code


# --- study access matrix -------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "who,status,level",
    [
        ("member_a", 200, "confidential"),  # appointed, agreement, assigned
        ("chair_a", 200, "confidential"),  # committee-wide
        ("ms_a", 200, "confidential"),  # committee-wide
        ("researcher_a", 200, "owner_summary"),  # PI: own submission only, no confidential section
        ("member2_a", 403, None),  # appointed but not assigned
        ("conflicted_a", 403, None),  # recused
        ("admin_a", 403, None),  # administrators get no confidential access
        ("hoi_a", 403, None),  # HoI appoints, does not review
        ("auditor_a", 403, None),
        ("member_b", 404, None),  # other tenant: invisible (RLS) - same as non-existent
        ("admin_b", 404, None),
        ("platform_admin", 404, None),  # platform scope gives no study visibility
    ],
)
def test_study_access_matrix(as_user, world, who, status, level):
    api = as_user(who)
    r = api.get(f"/studies/{world.studies['A1']}")
    assert r.status_code == status, (who, r.text)
    if level:
        assert r.json()["access_level"] == level
        assert ("confidential_section" in r.json()) == (level == "confidential")


def test_unknown_study_and_foreign_study_are_indistinguishable(as_user, world):
    api = as_user("member_b")
    foreign = api.get(f"/studies/{world.studies['A1']}")
    missing = api.get("/studies/00000000-0000-4000-8000-000000000000")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["error"]["message"] == missing.json()["error"]["message"]


def test_recusal_overrides_committee_wide_role(as_user, world):
    chair = as_user("chair_a")
    sid = world.studies["A1"]
    assert chair.post(f"/studies/{sid}/conflicts", {"nature": "Synthetic: family relation to PI"}).status_code == 201
    d = _access(chair, sid)
    assert d["study.read_confidential"] == {"allowed": False, "reason": "recused"}
    assert d["study.vote.cast"]["allowed"] is False
    assert chair.get(f"/studies/{sid}").status_code == 403


def test_admin_has_no_voting_or_review_rights(as_user, world):
    d = _access(as_user("admin_a"), world.studies["A1"])
    assert not any(v["allowed"] for k, v in d.items() if k != "study.conflict.declare")


def test_denials_are_audited(as_user, world, owner_db):
    as_user("admin_a").get(f"/studies/{world.studies['A1']}")
    row = owner_db.execute(
        text(
            "SELECT outcome, details->>'reason' FROM governance_audit_trail WHERE actor_user_id=:u "
            "AND action='authz:study.read_confidential' ORDER BY chain_seq DESC LIMIT 1"
        ),
        {"u": world.users["admin_a"].id},
    ).one()
    assert row[0] == "denied" and row[1] == "no_permission"


# --- appointment validity -------------------------------------------------------------------------------
def _set_end_date(owner_db, appointment_id, end):
    owner_db.execute(text("UPDATE appointments SET end_date=:e WHERE id=:i"), {"e": end, "i": appointment_id})
    owner_db.commit()


def test_appointment_expires_at_2359_institution_time(as_user, world, owner_db, clock):
    today = clock.now().astimezone(IST).date()
    _set_end_date(owner_db, world.appointments["member_a"], today)
    clock.set(datetime.combine(today, time(23, 58), tzinfo=IST))
    api = as_user("member_a")  # (TOTP helper advances the clock 31 s -> 23:58:31)
    assert api.get(f"/studies/{world.studies['A1']}").status_code == 200
    clock.set(datetime.combine(today, time(23, 59), tzinfo=IST))  # end + 1 minute of the last valid minute
    d = _access(api, world.studies["A1"])
    assert d["study.read_confidential"]["allowed"] is False
    assert d["study.vote.cast"]["allowed"] is False
    assert d["study.review.submit"]["allowed"] is False


def test_renewal_recorded_before_expiry_is_continuous(as_user, world, owner_db, clock):
    today = clock.now().astimezone(IST).date()
    _set_end_date(owner_db, world.appointments["member_a"], today)
    hoi = as_user("hoi_a")
    r = hoi.post(
        f"/committees/{world.committees['A']}/appointments",
        {
            "user_id": str(world.users["member_a"].id),
            "category": "clinician",
            "affiliated": True,
            "appointing_authority": "Synthetic HoI",
            "letter_reference": "SYN/RENEWAL/1",
            "start_date": str(today + timedelta(days=1)),
            "confidentiality_agreement_on": str(today),
        },
    )
    assert r.status_code == 201, r.text
    clock.set(datetime.combine(today, time(23, 59), tzinfo=IST))
    api = as_user("member_a")  # now 23:59:31 - past the original expiry
    assert api.get(f"/studies/{world.studies['A1']}").status_code == 200


def test_appointment_revocation_effective_on_next_request(as_user, world):
    reviewer = as_user("member_a")
    sid = world.studies["A1"]
    assert reviewer.get(f"/studies/{sid}").status_code == 200
    hoi = as_user("hoi_a")
    r = hoi.post(f"/appointments/{world.appointments['member_a']}/revoke", {"reason": "Synthetic revocation"})
    assert r.status_code == 200 and r.json()["status"] == "revoked" and r.json()["currently_valid"] is False
    assert reviewer.get(f"/studies/{sid}").status_code == 403
    # History preserved: the revoked record is still listed.
    lst = hoi.get(f"/committees/{world.committees['A']}/appointments").json()["appointments"]
    assert any(a["id"] == str(world.appointments["member_a"]) and a["status"] == "revoked" for a in lst)
    # Revoked cannot be reinstated (new appointment record required).
    assert hoi.post(f"/appointments/{world.appointments['member_a']}/reinstate", {"reason": "x y z"}).status_code == 409


def test_suspended_appointment_then_reinstated(as_user, world):
    hoi, reviewer = as_user("hoi_a"), as_user("member_a")
    ap, sid = world.appointments["member_a"], world.studies["A1"]
    hoi.post(f"/appointments/{ap}/suspend", {"reason": "Synthetic suspension"})
    assert reviewer.get(f"/studies/{sid}").status_code == 403
    hoi.post(f"/appointments/{ap}/reinstate", {"reason": "Synthetic reinstatement"})
    assert reviewer.get(f"/studies/{sid}").status_code == 200


def test_confidentiality_agreement_required(as_user, world, owner_db):
    owner_db.execute(
        text("UPDATE appointments SET confidentiality_agreement_at=NULL WHERE id=:i"),
        {"i": world.appointments["member_a"]},
    )
    owner_db.commit()
    d = _access(as_user("member_a"), world.studies["A1"])
    assert d["study.read_confidential"] == {"allowed": False, "reason": "confidentiality_agreement_missing"}


def test_future_appointment_not_yet_valid(as_user, world, clock):
    hoi = as_user("hoi_a")
    today = clock.now().astimezone(IST).date()
    r = hoi.post(
        f"/committees/{world.committees['A']}/appointments",
        {
            "user_id": str(world.users["expert_a"].id),
            "category": "social_scientist",
            "affiliated": False,
            "appointing_authority": "Synthetic HoI",
            "letter_reference": "SYN/FUTURE/1",
            "start_date": str(today + timedelta(days=10)),
            "confidentiality_agreement_on": str(today),
        },
    )
    assert r.status_code == 201 and r.json()["currently_valid"] is False


# --- escalation & separation of duties ---------------------------------------------------------------
def test_no_self_promotion_or_escalation(as_user, world):
    admin = as_user("admin_a")
    inst = world.institutions["A"]
    me = str(world.users["admin_a"].id)
    other = str(world.users["member2_a"].id)

    def grant(user, role):
        return admin.post(f"/institutions/{inst}/role-assignments", {"user_id": user, "role_key": role})

    assert grant(me, "institution_auditor").status_code == 403  # self-grant
    assert grant(other, "platform_admin").status_code == 403
    assert grant(other, "head_of_institution").status_code == 403  # platform-granted only
    assert grant(other, "institution_admin").status_code == 403
    r = grant(other, "ec_member")
    assert r.status_code == 422 and r.json()["error"]["code"] == "use_appointments"
    assert grant(str(world.users["member_b"].id), "institution_auditor").status_code == 422  # not a member of A
    ok = grant(other, "institution_auditor")
    assert ok.status_code == 201
    assert admin.post(f"/role-assignments/{ok.json()['id']}/revoke", {"reason": "Synthetic"}).status_code == 200


def test_db_rejects_self_grant_even_with_direct_sql(owner_db, world):
    with pytest.raises(DBAPIError):
        owner_db.execute(
            text(
                "INSERT INTO role_assignments (user_id, role_key, institution_id, granted_by) "
                "VALUES (:u, 'institution_auditor', :i, :u)"
            ),
            {"u": world.users["member2_a"].id, "i": world.institutions["A"]},
        )
    owner_db.rollback()


def test_admin_cannot_manage_appointments_and_hoi_cannot_self_appoint(as_user, world, clock):
    today = str(clock.now().astimezone(IST).date())
    body = {
        "category": "lay_person",
        "affiliated": False,
        "appointing_authority": "Synthetic HoI",
        "letter_reference": "SYN/X/1",
        "start_date": today,
    }
    admin = as_user("admin_a")
    r = admin.post(
        f"/committees/{world.committees['A']}/appointments", {**body, "user_id": str(world.users["expert_a"].id)}
    )
    assert r.status_code == 403
    hoi = as_user("hoi_a")
    r = hoi.post(f"/committees/{world.committees['A']}/appointments", {**body, "user_id": str(world.users["hoi_a"].id)})
    assert r.status_code == 403


def test_head_of_institution_cannot_hold_ec_appointment(as_user, world, owner_db, clock):
    pa = as_user("platform_admin")
    # Platform onboarding of an appointed EC member as HoI is refused (FR-IAM-01)...
    r = pa.post(
        f"/institutions/{world.institutions['A']}/admins",
        {"email": world.users["chair_a"].email, "full_name": "X Y", "role_key": "head_of_institution"},
    )
    assert r.status_code in (409,), r.text
    # ...and appointing a HoI is refused, even via direct SQL (database trigger).
    hoi = as_user("hoi_b")
    today = str(clock.now().astimezone(IST).date())
    r = hoi.post(
        f"/committees/{world.committees['B']}/appointments",
        {
            "user_id": str(world.users["hoi_b"].id),
            "category": "clinician",
            "affiliated": True,
            "appointing_authority": "Synthetic",
            "letter_reference": "SYN/HOI/1",
            "start_date": today,
        },
    )
    assert r.status_code == 403  # self-appointment
    with pytest.raises(DBAPIError, match="FR-IAM-01"):
        owner_db.execute(
            text(
                "INSERT INTO appointments (institution_id, committee_id, user_id, category, affiliated, "
                "appointing_authority, letter_reference, start_date, recorded_by) VALUES "
                "(:i, :c, :u, 'clinician', true, 'Synthetic', 'SYN/HOI/2', current_date, :r)"
            ),
            {
                "i": world.institutions["B"],
                "c": world.committees["B"],
                "u": world.users["hoi_b"].id,
                "r": world.users["admin_b"].id,
            },
        )
    owner_db.rollback()


def test_single_holder_category_overlap_refused(as_user, world, clock):
    hoi = as_user("hoi_a")
    r = hoi.post(
        f"/committees/{world.committees['A']}/appointments",
        {
            "user_id": str(world.users["member2_a"].id),
            "category": "chair",
            "affiliated": True,
            "appointing_authority": "Synthetic",
            "letter_reference": "SYN/CHAIR/2",
            "start_date": str(clock.now().astimezone(IST).date()),
        },
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "overlap"


# --- tenant isolation (API) ----------------------------------------------------------------------------
def test_cross_institution_administration_denied(as_user, world):
    admin_a = as_user("admin_a")
    b = world.institutions["B"]
    assert admin_a.get(f"/institutions/{b}/members").status_code == 403
    assert (
        admin_a.post(f"/institutions/{b}/invitations", {"email": "x@example.test", "full_name": "Syn X"}).status_code
        == 403
    )
    assert admin_a.get(f"/committees/{world.committees['B']}/appointments").status_code == 404
    names = {i["code"] for i in admin_a.get("/institutions").json()}
    assert all(code.startswith("SYN-A-") for code in names)


def test_platform_admin_sees_metadata_not_confidential_records(as_user, world):
    pa = as_user("platform_admin")
    codes = {i["code"] for i in pa.get("/institutions").json()}
    assert f"SYN-A-{world.suffix}".upper() in codes and f"SYN-B-{world.suffix}".upper() in codes
    # Committee metadata is visible to the platform, appointment records are not.
    assert pa.get(f"/committees/{world.committees['A']}/appointments").status_code == 403
    assert pa.get(f"/institutions/{world.institutions['A']}/audit").status_code == 403
    assert pa.get("/admin/security-log").status_code == 200
    assert pa.get("/admin/diagnostics").status_code == 200


def test_membership_suspension_removes_tenant_access(as_user, world):
    reviewer = as_user("member_a")
    admin = as_user("admin_a")
    uid = world.users["member_a"].id
    assert (
        admin.post(
            f"/institutions/{world.institutions['A']}/members/{uid}/suspend", {"reason": "Synthetic"}
        ).status_code
        == 200
    )
    assert reviewer.get(f"/studies/{world.studies['A1']}").status_code == 404
    assert (
        admin.post(
            f"/institutions/{world.institutions['A']}/members/{uid}/reactivate", {"reason": "Synthetic"}
        ).status_code
        == 200
    )
    assert reviewer.get(f"/studies/{world.studies['A1']}").status_code == 200


def test_auditor_reads_audit_only_in_own_institution(as_user, world):
    aud = as_user("auditor_a")
    assert aud.get(f"/institutions/{world.institutions['A']}/audit").status_code == 200
    assert aud.get(f"/institutions/{world.institutions['B']}/audit").status_code == 403
    assert aud.get("/admin/security-log").status_code == 403


# --- assignments, recusal, experts ---------------------------------------------------------------------
def test_member_secretary_assignment_rules(as_user, world):
    ms = as_user("ms_a")
    sid = world.studies["A1"]
    m2 = world.users["member2_a"]
    assert (
        ms.post(
            f"/studies/{sid}/assignments",
            {"user_id": str(world.users["ms_a"].id), "assignment_role": "primary_reviewer"},
        ).status_code
        == 403
    )
    r = ms.post(
        f"/studies/{sid}/assignments",
        {"user_id": str(world.users["conflicted_a"].id), "assignment_role": "secondary_reviewer"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "reviewer_conflicted"
    assert (
        ms.post(
            f"/studies/{sid}/assignments",
            {"user_id": str(world.users["researcher_a"].id), "assignment_role": "secondary_reviewer"},
        ).status_code
        == 422
    )
    assert (
        ms.post(
            f"/studies/{sid}/assignments", {"user_id": str(m2.id), "assignment_role": "secondary_reviewer"}
        ).status_code
        == 201
    )
    reviewer = as_user("member2_a")
    assert reviewer.get(f"/studies/{sid}").status_code == 200
    # Declaring a conflict recuses and withdraws the assignment immediately.
    r = reviewer.post(f"/studies/{sid}/conflicts", {"nature": "Synthetic: consultancy for sponsor"})
    assert r.status_code == 201 and r.json()["assignments_withdrawn"] == 1
    assert reviewer.get(f"/studies/{sid}").status_code == 403
    # Only the assignment manager can list assignments
    assert reviewer.get(f"/studies/{sid}/assignments").status_code == 403
    assert ms.get(f"/studies/{sid}/assignments").status_code == 200


def test_external_expert_is_study_scoped_and_time_boxed(as_user, world, clock):
    ms = as_user("ms_a")
    sid = world.studies["A1"]
    expert = world.users["expert_a"]
    until = (clock.now() + timedelta(days=7)).isoformat()
    r = ms.post(
        f"/studies/{sid}/experts",
        {"user_id": str(expert.id), "valid_until": until, "confidentiality_agreement_on": str(clock.now().date())},
    )
    assert r.status_code == 201, r.text
    assert (
        ms.post(
            f"/studies/{sid}/assignments", {"user_id": str(expert.id), "assignment_role": "subject_expert"}
        ).status_code
        == 201
    )
    api = as_user("expert_a")
    assert api.get(f"/studies/{sid}").status_code == 200
    d = _access(api, sid)
    assert d["study.vote.cast"]["allowed"] is False  # experts never vote
    clock.advance(days=8)
    api2 = as_user("expert_a")
    assert api2.get(f"/studies/{sid}").status_code == 403


def test_people_picker_is_least_privilege(as_user, world):
    inst = world.institutions["A"]
    people = as_user("ms_a").get(f"/institutions/{inst}/people")
    assert people.status_code == 200
    assert set(people.json()[0]) == {"id", "full_name"}  # no emails or statuses
    assert as_user("member2_a").get(f"/institutions/{inst}/people").status_code == 403
    assert as_user("ms_a").get(f"/institutions/{world.institutions['B']}/people").status_code == 403
