"""F2 authentication: login, sessions, CSRF, MFA, passwords, account lifecycle."""

from __future__ import annotations

from datetime import timedelta

import pyotp
import pytest
from sqlalchemy import select, text

from app.modules.identity.models import User

pytestmark = pytest.mark.integration

LOGIN_FAILED = "Sign-in failed. Check your email address and password, or try again later."


def test_login_success_sets_hardened_cookies(api_factory, world):
    a = api_factory()
    r = a.post(
        "/auth/login", {"email": world.users["researcher_a"].email, "password": world.users["researcher_a"].password}
    )
    assert r.status_code == 200
    assert r.json()["mfa"] == "not_required"
    cookies = r.headers.get_list("set-cookie")
    sess = next(c for c in cookies if c.startswith("ethiclens_session="))
    csrf = next(c for c in cookies if c.startswith("ethiclens_csrf="))
    assert "HttpOnly" in sess and "SameSite=strict" in sess and "Path=/" in sess
    assert "HttpOnly" not in csrf and "SameSite=strict" in csrf
    assert "token" not in r.text.lower() or "csrf" not in r.json()  # tokens never in the JSON body
    s = a.get("/auth/session").json()
    assert s["user"]["email"] == world.users["researcher_a"].email


def test_wrong_password_and_unknown_user_share_generic_error(api_factory, world):
    a = api_factory()
    r1 = a.post("/auth/login", {"email": world.users["member_a"].email, "password": "wrong-password-123"})
    r2 = a.post("/auth/login", {"email": "nobody@example.test", "password": "wrong-password-123"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["error"]["message"] == r2.json()["error"]["message"] == LOGIN_FAILED
    assert r1.json()["error"]["code"] == r2.json()["error"]["code"] == "invalid_credentials"


def test_per_account_rate_limit_then_lockout(app, api_factory, world, clock, db_settings):
    u = world.users["member2_a"]
    a = api_factory()
    codes = [a.post("/auth/login", {"email": u.email, "password": "bad-password-xx"}).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
    # Persistent lockout after lockout_threshold counted failures (rate-limit window cleared between).
    for _ in range(db_settings.lockout_threshold - 5):
        app.state.rate_limiter.reset(f"login:acct:{u.email}")
        a.post("/auth/login", {"email": u.email, "password": "bad-password-xx"})
    app.state.rate_limiter.reset(f"login:acct:{u.email}")
    r = a.post("/auth/login", {"email": u.email, "password": u.password})
    assert r.status_code == 401 and r.json()["error"]["message"] == LOGIN_FAILED  # locked: correct pw still fails
    clock.advance(minutes=db_settings.lockout_minutes + 1)
    app.state.rate_limiter.reset(f"login:acct:{u.email}")
    assert a.post("/auth/login", {"email": u.email, "password": u.password}).status_code == 200


def test_ip_rate_limit(api_factory, world, db_settings):
    a = api_factory()
    statuses = [
        a.post("/auth/login", {"email": f"x{i}@example.test", "password": "bad-password-xx"}).status_code
        for i in range(db_settings.login_ip_max + 1)
    ]
    assert statuses[-1] == 429


@pytest.mark.parametrize(
    "status,code",
    [
        ("suspended", "account_suspended"),
        ("disabled", "account_disabled"),
        ("pending_verification", "account_not_verified"),
    ],
)
def test_status_specific_error_only_after_correct_password(api_factory, world, owner_db, status, code):
    u = world.users["member2_a"]
    owner_db.execute(text("UPDATE users SET status=:s WHERE id=:i"), {"s": status, "i": u.id})
    owner_db.commit()
    a = api_factory()
    wrong = a.post("/auth/login", {"email": u.email, "password": "bad-password-xx"})
    assert wrong.status_code == 401 and wrong.json()["error"]["message"] == LOGIN_FAILED
    right = a.post("/auth/login", {"email": u.email, "password": u.password})
    assert right.status_code == 403 and right.json()["error"]["code"] == code


def test_logout_revokes_server_side_session(api_factory, world):
    a = api_factory()
    a.login(world.users["researcher_a"])
    stolen = a.c.cookies.get("ethiclens_session")
    assert a.post("/auth/logout").status_code == 200
    b = api_factory()
    b.c.cookies.set("ethiclens_session", stolen)
    r = b.get("/auth/session")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_invalid"


def test_idle_and_absolute_session_expiry(api_factory, world, clock, db_settings):
    a = api_factory()
    a.login(world.users["researcher_a"])
    clock.advance(minutes=db_settings.session_idle_minutes + 1)
    r = a.get("/auth/session")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_expired"
    b = api_factory()
    b.login(world.users["researcher_a"])
    for _ in range(db_settings.session_absolute_hours * 3):  # active every 20 minutes
        clock.advance(minutes=20)
        if b.get("/auth/session").status_code != 200:
            break
    assert b.get("/auth/session").json()["error"]["code"] in ("session_expired", "session_invalid")


def test_csrf_token_and_origin_required(api_factory, world):
    a = api_factory()
    a.login(world.users["researcher_a"])
    no_token = a.c.patch("/api/v1/me", json={"full_name": "X Y"}, headers={"Origin": "http://127.0.0.1:5173"})
    assert no_token.status_code == 403 and no_token.json()["error"]["code"] == "csrf_failed"
    bad_origin = a.c.patch(
        "/api/v1/me",
        json={"full_name": "X Y"},
        headers={"Origin": "https://evil.example", "X-CSRF-Token": a.c.cookies.get("ethiclens_csrf")},
    )
    assert bad_origin.status_code == 403
    login_cross_site = a.post(
        "/auth/login", {"email": "a@example.test", "password": "x"}, headers={"Origin": "https://evil.example"}
    )
    assert login_cross_site.status_code == 403
    assert a.patch("/me", {"full_name": "Synthetic Researcher Renamed"}).status_code == 200


def test_insecure_cookie_refused_for_non_loopback_host(app, world):
    from fastapi.testclient import TestClient

    c = TestClient(app, base_url="http://ethiclens.example.org")
    r = c.post(
        "/api/v1/auth/login",
        json={"email": world.users["researcher_a"].email, "password": world.users["researcher_a"].password},
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "insecure_transport"


# --- MFA -----------------------------------------------------------------------------------------
def test_staff_must_complete_mfa_before_access(api_factory, world):
    a = api_factory()
    r = a.login(world.users["admin_a"], mfa=False)
    assert r.json()["mfa"] == "required"
    inst = world.institutions["A"]
    blocked = a.get(f"/institutions/{inst}/members")
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "mfa_required"
    assert a.get("/auth/session").json()["institutions"][0]["permissions"] == []
    a.mfa(world.users["admin_a"])
    assert a.get(f"/institutions/{inst}/members").status_code == 200


def test_totp_replay_rejected(api_factory, world, clock):
    u = world.users["chair_a"]
    a = api_factory()
    a.login(u, mfa=False)
    code = a.totp(u)
    assert a.post("/auth/mfa/verify", {"code": code}).status_code == 200
    b = api_factory()
    b.login(u, mfa=False)
    replay = b.post("/auth/mfa/verify", {"code": code})  # same step, same code
    assert replay.status_code == 400 and replay.json()["error"]["code"] == "invalid_mfa_code"


def test_mfa_attempt_limit_revokes_session(api_factory, world, db_settings):
    a = api_factory()
    a.login(world.users["chair_a"], mfa=False)
    last = None
    for _ in range(db_settings.mfa_challenge_max_attempts):
        last = a.post("/auth/mfa/verify", {"code": "000000"})
    assert last.status_code == 401
    assert a.get("/auth/session").status_code == 401


def test_enrollment_flow_and_single_use_recovery_codes(api_factory, world, owner_db, clock, mailbox):
    u = world.users["ms_a"]
    owner_db.execute(text("DELETE FROM mfa_recovery_codes WHERE user_id=:i"), {"i": u.id})
    owner_db.execute(text("UPDATE mfa_enrollments SET status='disabled' WHERE user_id=:i"), {"i": u.id})
    owner_db.commit()
    a = api_factory()
    assert a.login(u, mfa=False).json()["mfa"] == "enrollment_required"
    assert a.get("/me").json()["error"]["code"] == "mfa_enrollment_required"
    start = a.post("/auth/mfa/enroll/start").json()
    assert start["qr_svg_data_uri"].startswith("data:image/svg+xml;base64,")
    clock.advance(seconds=31)
    confirm = a.post("/auth/mfa/enroll/confirm", {"code": pyotp.TOTP(start["secret"]).at(clock.now())})
    assert confirm.status_code == 200
    codes = confirm.json()["recovery_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10
    assert a.get("/me").status_code == 200
    # Stored only as hashes / ciphertext.
    rows = owner_db.execute(text("SELECT code_hash FROM mfa_recovery_codes WHERE user_id=:i"), {"i": u.id}).all()
    assert all(codes[0].encode() not in bytes(r[0]) for r in rows)
    ct = owner_db.execute(
        text("SELECT secret_ciphertext FROM mfa_enrollments WHERE user_id=:i AND status='active'"), {"i": u.id}
    ).scalar()
    assert start["secret"].encode() not in bytes(ct)
    # Recovery code works once.
    b = api_factory()
    b.login(u, mfa=False)
    assert b.post("/auth/mfa/verify", {"recovery_code": codes[0]}).json()["recovery_codes_remaining"] == 9
    c = api_factory()
    c.login(u, mfa=False)
    assert c.post("/auth/mfa/verify", {"recovery_code": codes[0]}).status_code == 400
    assert any("recovery code" in m["subject"] or "recovery code" in m["body"] for m in mailbox.messages)


def test_session_token_rotated_after_mfa(api_factory, world):
    a = api_factory()
    a.login(world.users["chair_a"], mfa=False)
    before = a.c.cookies.get("ethiclens_session")
    a.mfa(world.users["chair_a"])
    assert a.c.cookies.get("ethiclens_session") != before
    old = api_factory()
    old.c.cookies.set("ethiclens_session", before)
    assert old.get("/auth/session").status_code == 401


# --- passwords -----------------------------------------------------------------------------------
def test_password_change_revokes_other_sessions(api_factory, world, mailbox):
    u = world.users["researcher_a"]
    a, b = api_factory(), api_factory()
    a.login(u)
    b.login(u)
    weak = a.post("/auth/password/change", {"current_password": u.password, "new_password": "short"})
    assert weak.status_code == 422
    new = "Another-Synthetic-Pass-42"
    r = a.post("/auth/password/change", {"current_password": u.password, "new_password": new})
    assert r.status_code == 200 and r.json()["other_sessions_revoked"] >= 1
    assert a.get("/auth/session").status_code == 200
    assert b.get("/auth/session").status_code == 401
    assert "password was changed" in mailbox.last_to(u.email)["subject"]


def test_forgot_password_is_generic_and_reset_is_single_use(api_factory, world, mailbox, clock, db_settings):
    u = world.users["researcher_a"]
    a = api_factory()
    known = a.post("/auth/password/forgot", {"email": u.email})
    unknown = a.post("/auth/password/forgot", {"email": "ghost@example.test"})
    assert known.status_code == unknown.status_code == 202 and known.json() == unknown.json()
    token = mailbox.token_for(u.email)
    other = api_factory()
    other.login(u)
    new = "Reset-Synthetic-Pass-77"
    assert a.post("/auth/password/reset", {"token": token, "new_password": new}).status_code == 200
    assert a.post("/auth/password/reset", {"token": token, "new_password": new + "x"}).status_code == 400  # reuse
    assert other.get("/auth/session").status_code == 401  # all sessions revoked
    assert a.post("/auth/login", {"email": u.email, "password": new}).status_code == 200
    # Expiry
    a.post("/auth/password/forgot", {"email": u.email})
    t2 = mailbox.token_for(u.email)
    clock.advance(minutes=db_settings.password_reset_ttl_minutes + 1)
    assert a.post("/auth/password/reset", {"token": t2, "new_password": "Expired-Synthetic-1"}).status_code == 400


def test_registration_requires_email_verification(api_factory, mailbox):
    a = api_factory()
    email = "new.researcher@example.test"
    r = a.post("/auth/register", {"email": email, "full_name": "Synthetic Newcomer", "password": "Newcomer-Pass-123"})
    assert r.status_code == 202
    dup = a.post("/auth/register", {"email": email, "full_name": "Synthetic Newcomer", "password": "Newcomer-Pass-123"})
    assert dup.status_code == 202 and dup.json() == r.json()  # no enumeration
    assert (
        a.post("/auth/login", {"email": email, "password": "Newcomer-Pass-123"}).json()["error"]["code"]
        == "account_not_verified"
    )
    token = (
        next(m for m in mailbox.messages if m["to"] == email and "Verify" in m["subject"])["body"]
        .split("?token=")[1]
        .split()[0]
    )
    assert a.post("/auth/verify-email", {"token": token}).status_code == 200
    assert a.post("/auth/verify-email", {"token": token}).status_code == 400
    assert a.post("/auth/login", {"email": email, "password": "Newcomer-Pass-123"}).status_code == 200
    assert a.get("/auth/session").json()["institutions"] == []  # no institutional access by registering


def test_invitation_activation_and_expiry(as_user, api_factory, world, mailbox, clock, db_settings):
    admin = as_user("admin_a")
    inst = world.institutions["A"]
    r = admin.post(
        f"/institutions/{inst}/invitations",
        {"email": "invitee@example.test", "full_name": "Synthetic Invitee", "role_key": "researcher"},
    )
    assert r.status_code == 201, r.text
    token = mailbox.token_for("invitee@example.test")
    a = api_factory()
    assert a.post("/auth/login", {"email": "invitee@example.test", "password": "whatever-123"}).status_code == 401
    assert a.post("/auth/activate", {"token": token, "password": "Activated-Synthetic-9"}).status_code == 200
    assert a.post("/auth/activate", {"token": token, "password": "Activated-Synthetic-9"}).status_code == 400
    a.post("/auth/login", {"email": "invitee@example.test", "password": "Activated-Synthetic-9"})
    insts = a.get("/auth/session").json()["institutions"]
    assert insts[0]["id"] == str(inst) and "researcher" in insts[0]["roles"]
    # A second invite's token expires
    admin.post(f"/institutions/{inst}/invitations", {"email": "late@example.test", "full_name": "Synthetic Late"})
    t2 = mailbox.token_for("late@example.test")
    clock.advance(hours=db_settings.activation_token_ttl_hours + 1)
    assert a.post("/auth/activate", {"token": t2, "password": "Late-Synthetic-Pass-1"}).status_code == 400


def test_suspension_takes_effect_on_next_request_and_reactivation(as_user, world):
    victim = as_user("member2_a")
    assert victim.get("/me").status_code == 200
    pa = as_user("platform_admin")
    uid = world.users["member2_a"].id
    assert pa.post(f"/admin/users/{uid}/suspend", {"reason": "synthetic test"}).json()["status"] == "suspended"
    assert victim.get("/me").status_code == 401
    assert pa.post(f"/admin/users/{uid}/reactivate", {"reason": "synthetic test"}).json()["status"] == "active"
    assert as_user("member2_a").get("/me").status_code == 200


def test_secrets_never_stored_in_plaintext(api_factory, world, owner_db):
    u = world.users["researcher_a"]
    a = api_factory()
    a.login(u)
    session_token = a.c.cookies.get("ethiclens_session")
    pw_hash = owner_db.execute(select(User.password_hash).where(User.id == u.id)).scalar()
    assert pw_hash.startswith("$argon2id$") and u.password not in pw_hash
    dump = owner_db.execute(text("SELECT string_agg(t::text, '|') FROM (SELECT * FROM user_sessions) t")).scalar() or ""
    assert session_token not in dump
    logs = owner_db.execute(
        text("SELECT coalesce(string_agg(t::text, '|'), '') FROM (SELECT * FROM security_log) t")
    ).scalar()
    audit_rows = owner_db.execute(
        text("SELECT coalesce(string_agg(t::text, '|'), '') FROM (SELECT * FROM governance_audit_trail) t")
    ).scalar()
    for secret in (u.password, session_token, u.totp_secret or "-none-"):
        assert secret not in logs and secret not in audit_rows


def test_access_after_session_expiry_returns_401(api_factory, world, clock):
    a = api_factory()
    a.login(world.users["researcher_a"])
    clock.advance(hours=13)
    assert a.get("/me").status_code == 401
    assert a.get("/auth/session").status_code == 401


_ = timedelta
