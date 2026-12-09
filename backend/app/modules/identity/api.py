"""Authentication and account-lifecycle endpoints (/api/v1/auth, /api/v1/me).

Enumeration resistance: login failures share one message; forgot-password, register and
resend-verification always return the same 202 response. Status-specific messages
(unverified / suspended / disabled) are only shown after a CORRECT password.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    Principal,
    client_meta,
    clock_of,
    cookie_names,
    log_security_independently,
    require_principal,
    require_secure_cookie_context,
    require_session,
    require_trusted_origin,
    settings_of,
)
from app.core.errors import AppError
from app.core.security import normalize_email, password_problems
from app.db.session import TenantContext, get_db
from app.engines.authz import policy
from app.modules.audit import service as audit
from app.modules.governance.models import Institution, InstitutionMembership
from app.modules.identity import mail
from app.modules.identity import service as idsvc
from app.modules.identity.models import User, UserSession

log = logging.getLogger("ethiclens.auth")
router = APIRouter(tags=["auth"])

LOGIN_FAILED = "Sign-in failed. Check your email address and password, or try again later."
GENERIC_EMAIL_SENT = "If the address is eligible, a message has been sent. Check your inbox."
LINK_INVALID = "This link is invalid or has expired."


# --- schemas -------------------------------------------------------------------------
class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class EmailIn(BaseModel):
    email: str = Field(max_length=254)


class RegisterIn(BaseModel):
    email: str = Field(max_length=254)
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(max_length=256)


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class ActivateIn(TokenIn):
    password: str = Field(max_length=256)
    full_name: str | None = Field(default=None, min_length=2, max_length=200)


class ResetIn(TokenIn):
    new_password: str = Field(max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class MfaCodeIn(BaseModel):
    code: str | None = Field(default=None, max_length=12)
    recovery_code: str | None = Field(default=None, max_length=24)


class PasswordConfirmIn(BaseModel):
    password: str = Field(max_length=256)


class ProfileIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)


# --- helpers ---------------------------------------------------------------------------
def _passwords(request: Request):
    return request.app.state.passwords


def _set_cookies(request: Request, response: Response, token: str, csrf: str) -> None:
    s = settings_of(request)
    sess_name, csrf_name = cookie_names(s)
    max_age = s.session_absolute_hours * 3600
    response.set_cookie(
        sess_name, token, max_age=max_age, httponly=True, secure=s.cookie_secure, samesite="strict", path="/"
    )
    # Readable by the SPA (double-submit); useless without the HttpOnly session cookie.
    response.set_cookie(
        csrf_name, csrf, max_age=max_age, httponly=False, secure=s.cookie_secure, samesite="strict", path="/"
    )


def _clear_cookies(request: Request, response: Response) -> None:
    s = settings_of(request)
    for name in cookie_names(s):
        response.delete_cookie(name, path="/", secure=s.cookie_secure, samesite="strict")


def _check_password_policy(request: Request, password: str, email: str | None) -> None:
    problems = password_problems(password, email=email, min_length=settings_of(request).password_min_length)
    if problems:
        raise AppError("Password " + "; ".join(problems) + ".", code="weak_password", status_code=422)


def _sec(request: Request, db: Session, **kw) -> None:
    meta = client_meta(request)
    audit.security(db, client_ip=meta.ip, user_agent=meta.user_agent, correlation_id=meta.correlation_id, **kw)


def _rate_ok(request: Request, key: str, limit: int, window: int) -> bool:
    return request.app.state.rate_limiter.hit(key, limit, window)


def _send(request: Request, fn, *args) -> None:
    """Mail failures must not reveal account state or break generic responses."""
    try:
        fn(settings_of(request), *args)
    except Exception:  # noqa: BLE001
        log.warning("mail_delivery_failed", extra={"template": fn.__name__})


def _user_institutions(db: Session, user_id: uuid.UUID) -> list[str]:
    from app.db.session import set_tenant_context

    set_tenant_context(db, TenantContext(user_id=user_id))
    ids = (
        db.execute(select(InstitutionMembership.institution_id).where(InstitutionMembership.user_id == user_id))
        .scalars()
        .all()
    )
    if not ids:
        return []
    set_tenant_context(db, TenantContext(user_id=user_id, tenant_ids=tuple(ids)))
    return list(db.execute(select(Institution.name).where(Institution.id.in_(ids))).scalars())


def session_summary(request: Request, principal: Principal, db: Session) -> dict:
    """What the SPA needs for navigation. Server-side checks remain authoritative."""
    cat = principal.catalog
    insts = {}
    if principal.subject.active_institutions:
        rows = db.execute(
            select(Institution).where(Institution.id.in_(principal.subject.active_institutions))
        ).scalars()
        insts = {i.id: i for i in rows}
    per_inst: dict[str, dict] = {}
    platform_roles: set[str] = set()
    for g in principal.grants:
        if g.institution_id is None:
            platform_roles.add(g.role_key)
            continue
        entry = per_inst.setdefault(str(g.institution_id), {"roles": set(), "permissions": set(), "committees": set()})
        entry["roles"].add(g.role_key)
        entry["permissions"] |= set(cat.role_permissions.get(g.role_key, ()))
        if g.committee_id:
            entry["committees"].add(str(g.committee_id))
    platform_perms = sorted({p for r in platform_roles for p in cat.role_permissions.get(r, ())})
    return {
        "user": {
            "id": str(principal.user.id),
            "email": principal.user.email,
            "full_name": principal.user.full_name,
            "is_synthetic": principal.user.is_synthetic,
        },
        "mfa": {"state": principal.mfa_state, "enrolled": principal.subject.mfa_enrolled},
        "session": {
            "idle_expires_at": principal.session.idle_expires_at.isoformat(),
            "absolute_expires_at": principal.session.absolute_expires_at.isoformat(),
        },
        "platform": {"roles": sorted(platform_roles), "permissions": platform_perms if principal.mfa_satisfied else []},
        "institutions": [
            {
                "id": iid,
                "code": insts[uuid.UUID(iid)].code if uuid.UUID(iid) in insts else None,
                "name": insts[uuid.UUID(iid)].name if uuid.UUID(iid) in insts else None,
                "is_synthetic": insts[uuid.UUID(iid)].is_synthetic if uuid.UUID(iid) in insts else None,
                "roles": sorted(v["roles"]),
                "role_names": [cat.role_names.get(r, r) for r in sorted(v["roles"])],
                "permissions": sorted(v["permissions"]) if principal.mfa_satisfied else [],
                "committees": sorted(v["committees"]),
            }
            for iid, v in per_inst.items()
        ]
        + [
            {
                "id": str(i),
                "code": insts[i].code,
                "name": insts[i].name,
                "is_synthetic": insts[i].is_synthetic,
                "roles": [],
                "role_names": [],
                "permissions": [],
                "committees": [],
            }
            for i in principal.subject.active_institutions
            if str(i) not in per_inst and i in insts
        ],
    }


# --- registration / verification / activation ----------------------------------------------
@router.post("/auth/register", status_code=202, dependencies=[Depends(require_trusted_origin)])
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    s, now = settings_of(request), clock_of(request).now()
    if not getattr(s, "self_registration_enabled", True):
        raise AppError("Self-registration is disabled.", code="registration_disabled", status_code=403)
    try:
        email = normalize_email(body.email)
    except ValueError as exc:
        raise AppError("Enter a valid email address.", code="invalid_email", status_code=422) from exc
    _check_password_policy(request, body.password, email)
    ip = client_meta(request).ip
    if not (
        _rate_ok(request, f"reg:ip:{ip}", 10, 3600)
        and _rate_ok(request, f"reg:em:{email}", s.email_request_max, s.email_request_window_s)
    ):
        _sec(request, db, event_type="auth.register.rate_limited", outcome="denied")
        db.commit()
        return {"message": GENERIC_EMAIL_SENT}
    existing = db.execute(select(User).where(User.email_normalized == email)).scalar_one_or_none()
    if existing:
        _send(request, mail.send_already_registered, existing.email)
        _sec(request, db, event_type="auth.register.duplicate", outcome="denied", user_id=existing.id)
        db.commit()
        return {"message": GENERIC_EMAIL_SENT}
    user = User(
        id=uuid.uuid4(),
        email=body.email.strip(),
        email_normalized=email,
        full_name=body.full_name.strip(),
        password_hash=_passwords(request).hash(body.password),
        status="pending_verification",
        password_changed_at=now,
        status_changed_at=now,
    )
    db.add(user)
    db.flush()
    raw = idsvc.issue_account_token(
        db, s, user, "email_verification", now, timedelta(hours=s.email_verification_ttl_hours)
    )
    _sec(request, db, event_type="auth.register", outcome="success", user_id=user.id)
    db.commit()
    _send(request, mail.send_verification, user.email, user.full_name, raw)
    return {"message": GENERIC_EMAIL_SENT}


@router.post("/auth/verify-email", dependencies=[Depends(require_trusted_origin)])
def verify_email(body: TokenIn, request: Request, db: Session = Depends(get_db)):
    s, now = settings_of(request), clock_of(request).now()
    user = idsvc.consume_account_token(db, s, body.token, "email_verification", now)
    if user is None or user.status not in ("pending_verification", "active"):
        db.rollback()
        log_security_independently(request, TenantContext(), event_type="auth.verify_email", outcome="failure")
        raise AppError(LINK_INVALID, code="invalid_token", status_code=400)
    user.email_verified_at = now
    if user.status == "pending_verification":
        user.status, user.status_changed_at = "active", now
    _sec(request, db, event_type="auth.verify_email", outcome="success", user_id=user.id)
    audit.governance(
        db,
        action="account.email_verified",
        outcome="success",
        actor=audit.AuditActor(user.id),
        object_type="user",
        object_id=user.id,
        correlation_id=client_meta(request).correlation_id,
    )
    db.commit()
    return {"message": "Email address verified. You can now sign in."}


@router.post("/auth/verify-email/resend", status_code=202, dependencies=[Depends(require_trusted_origin)])
def resend_verification(body: EmailIn, request: Request, db: Session = Depends(get_db)):
    s, now = settings_of(request), clock_of(request).now()
    try:
        email = normalize_email(body.email)
    except ValueError:
        return {"message": GENERIC_EMAIL_SENT}
    if not _rate_ok(request, f"resend:{email}", s.email_request_max, s.email_request_window_s):
        return {"message": GENERIC_EMAIL_SENT}
    user = db.execute(select(User).where(User.email_normalized == email)).scalar_one_or_none()
    if user and user.status == "pending_verification":
        raw = idsvc.issue_account_token(
            db, s, user, "email_verification", now, timedelta(hours=s.email_verification_ttl_hours)
        )
        db.commit()
        _send(request, mail.send_verification, user.email, user.full_name, raw)
    return {"message": GENERIC_EMAIL_SENT}


@router.post("/auth/activate", dependencies=[Depends(require_trusted_origin)])
def activate(body: ActivateIn, request: Request, db: Session = Depends(get_db)):
    """Invitation activation: proves control of the address, sets the first password."""
    s, now = settings_of(request), clock_of(request).now()
    user = idsvc.consume_account_token(db, s, body.token, "activation", now)
    if user is None or user.status != "invited":
        db.rollback()
        log_security_independently(request, TenantContext(), event_type="auth.activate", outcome="failure")
        raise AppError(LINK_INVALID, code="invalid_token", status_code=400)
    _check_password_policy(request, body.password, user.email_normalized)
    user.password_hash = _passwords(request).hash(body.password)
    user.password_changed_at = now
    if body.full_name:
        user.full_name = body.full_name.strip()
    user.status, user.status_changed_at, user.email_verified_at = "active", now, now
    _sec(request, db, event_type="auth.activate", outcome="success", user_id=user.id)
    ctx = TenantContext(user_id=user.id)
    from app.db.session import set_tenant_context

    set_tenant_context(db, ctx)
    inst_ids = (
        db.execute(select(InstitutionMembership.institution_id).where(InstitutionMembership.user_id == user.id))
        .scalars()
        .all()
    )
    for iid in inst_ids or [None]:
        audit.governance(
            db,
            action="account.activated",
            outcome="success",
            actor=audit.AuditActor(user.id),
            institution_id=iid,
            object_type="user",
            object_id=user.id,
            correlation_id=client_meta(request).correlation_id,
        )
    db.commit()
    return {"message": "Account activated. You can now sign in."}


# --- login / logout ------------------------------------------------------------------------
@router.post("/auth/login", dependencies=[Depends(require_trusted_origin), Depends(require_secure_cookie_context)])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s, now = settings_of(request), clock_of(request).now()
    meta = client_meta(request)
    try:
        email = normalize_email(body.email)
    except ValueError:
        email = (body.email or "").strip().lower()[:254]
    if not _rate_ok(request, f"login:ip:{meta.ip}", s.login_ip_max, s.login_ip_window_s) or not _rate_ok(
        request, f"login:acct:{email}", s.login_account_max, s.login_account_window_s
    ):
        _sec(request, db, event_type="auth.login.rate_limited", outcome="denied")
        db.commit()
        raise AppError(
            "Too many sign-in attempts. Wait a few minutes and try again.", code="rate_limited", status_code=429
        )

    user = db.execute(select(User).where(User.email_normalized == email)).scalar_one_or_none()
    locked = bool(user and user.locked_until and user.locked_until > now)
    ok = _passwords(request).verify(user.password_hash if user else None, body.password)  # constant-ish time
    if not user or not ok or locked:
        if user and not locked:
            user.failed_login_count += 1
            if user.failed_login_count >= s.lockout_threshold:
                user.locked_until, user.failed_login_count = now + timedelta(minutes=s.lockout_minutes), 0
                _sec(request, db, event_type="auth.lockout", outcome="denied", user_id=user.id)
        _sec(
            request,
            db,
            event_type="auth.login",
            outcome="failure",
            user_id=user.id if user else None,
            details={"reason": "locked" if locked else "invalid_credentials"},
        )
        db.commit()
        raise AppError(LOGIN_FAILED, code="invalid_credentials", status_code=401)

    status_errors = {
        "pending_verification": ("account_not_verified", "Verify your email address before signing in."),
        "invited": ("account_not_activated", "Activate your account from the invitation email first."),
        "suspended": ("account_suspended", "This account is suspended. Contact your institution administrator."),
        "disabled": ("account_disabled", "This account has been disabled."),
    }
    if user.status in status_errors:
        code, msg = status_errors[user.status]
        _sec(request, db, event_type="auth.login", outcome="denied", user_id=user.id, details={"reason": code})
        db.commit()
        raise AppError(msg, code=code, status_code=403)

    user.failed_login_count, user.locked_until, user.last_login_at = 0, None, now
    if _passwords(request).needs_rehash(user.password_hash):
        user.password_hash = _passwords(request).hash(body.password)
    issued = idsvc.issue_session(db, s, user, now, meta.user_agent)
    _sec(request, db, event_type="auth.login", outcome="success", user_id=user.id)
    db.commit()
    request.app.state.rate_limiter.reset(f"login:acct:{email}")
    _set_cookies(request, response, issued.token, issued.csrf)
    # Determine MFA requirement for the response
    from app.api.deps import catalog_of
    from app.db.session import set_tenant_context
    from app.engines.authz.loader import active_membership_institutions, load_subject

    set_tenant_context(db, TenantContext(user_id=user.id))
    tenants = active_membership_institutions(db, user.id)
    set_tenant_context(db, TenantContext(user_id=user.id, tenant_ids=tuple(tenants)))
    subject = load_subject(db, user, session_mfa_verified=False, candidate_tenants=tenants)
    needs = policy.requires_mfa(subject, catalog_of(request, db).role_requires_mfa, now)
    mfa_state = "not_required" if not needs else ("required" if subject.mfa_enrolled else "enrollment_required")
    return {"mfa": mfa_state, "user": {"id": str(user.id), "full_name": user.full_name, "email": user.email}}


@router.post("/auth/logout", dependencies=[Depends(require_trusted_origin)])
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    s, now = settings_of(request), clock_of(request).now()
    from app.core.security import token_hash

    raw = request.cookies.get(cookie_names(s)[0])
    if raw:
        sess = db.execute(select(UserSession).where(UserSession.token_hash == token_hash(s, raw))).scalar_one_or_none()
        if sess and sess.revoked_at is None:
            sess.revoked_at, sess.revoked_reason = now, "logout"
            _sec(request, db, event_type="auth.logout", outcome="success", user_id=sess.user_id)
            db.commit()
    _clear_cookies(request, response)
    return {"message": "Signed out."}


@router.get("/auth/session")
def current_session(request: Request, principal: Principal = Depends(require_session), db: Session = Depends(get_db)):
    return session_summary(request, principal, db)


# --- MFA -------------------------------------------------------------------------------------
@router.post("/auth/mfa/verify")
def mfa_verify(
    body: MfaCodeIn,
    request: Request,
    response: Response,
    principal: Principal = Depends(require_session),
    db: Session = Depends(get_db),
):
    s, now = settings_of(request), clock_of(request).now()
    sess = db.get(UserSession, principal.session.id)
    if principal.mfa_state != "required":
        raise AppError("No multi-factor challenge is pending.", code="mfa_not_pending", status_code=409)
    enr = idsvc.active_or_pending(db, principal.user.id, "active")
    method = "recovery_code" if body.recovery_code else "totp"
    ok = False
    if body.recovery_code:
        ok = idsvc.consume_recovery_code(db, s, principal.user.id, body.recovery_code, now)
    elif body.code and enr is not None:
        ok = idsvc.verify_totp(s, enr, body.code, now)
    if not ok:
        sess.mfa_failed_attempts += 1
        if sess.mfa_failed_attempts >= s.mfa_challenge_max_attempts:
            sess.revoked_at, sess.revoked_reason = now, "mfa_attempts_exceeded"
        _sec(
            request,
            db,
            event_type="auth.mfa.verify",
            outcome="failure",
            user_id=principal.user.id,
            details={"method": method, "attempts": sess.mfa_failed_attempts},
        )
        db.commit()
        if sess.revoked_at:
            _clear_cookies(request, response)
            raise AppError("Too many incorrect codes. Sign in again.", code="session_invalid", status_code=401)
        raise AppError("The code is incorrect or has already been used.", code="invalid_mfa_code", status_code=400)
    sess.mfa_verified_at, sess.mfa_failed_attempts = now, 0
    token, csrf = idsvc.rotate_session(s, sess)
    _sec(
        request,
        db,
        event_type="auth.mfa.verify",
        outcome="success",
        user_id=principal.user.id,
        details={"method": method},
    )
    remaining = idsvc.remaining_recovery_codes(db, principal.user.id) if method == "recovery_code" else None
    db.commit()
    _set_cookies(request, response, token, csrf)
    if method == "recovery_code":
        _send(
            request,
            mail.send_security_notice,
            principal.user.email,
            principal.user.full_name,
            "a recovery code was used to sign in",
        )
    return {"message": "Verified.", "recovery_codes_remaining": remaining}


@router.post("/auth/mfa/enroll/start")
def mfa_enroll_start(request: Request, principal: Principal = Depends(require_session), db: Session = Depends(get_db)):
    s, now = settings_of(request), clock_of(request).now()
    if idsvc.active_or_pending(db, principal.user.id, "active") is not None:
        raise AppError("Multi-factor authentication is already active.", code="mfa_already_enrolled", status_code=409)
    _, secret = idsvc.start_enrollment(db, s, principal.user, now)
    _sec(request, db, event_type="auth.mfa.enroll_start", outcome="success", user_id=principal.user.id)
    db.commit()
    uri = idsvc.otpauth_uri(secret, principal.user.email)
    # Shown once to the user so they can add it to an authenticator app; never logged.
    return {"secret": secret, "otpauth_uri": uri, "qr_svg_data_uri": idsvc.qr_data_uri(uri)}


@router.post("/auth/mfa/enroll/confirm")
def mfa_enroll_confirm(
    body: MfaCodeIn,
    request: Request,
    response: Response,
    principal: Principal = Depends(require_session),
    db: Session = Depends(get_db),
):
    s, now = settings_of(request), clock_of(request).now()
    enr = idsvc.active_or_pending(db, principal.user.id, "pending")
    if enr is None or not body.code or not idsvc.verify_totp(s, enr, body.code, now):
        _sec(request, db, event_type="auth.mfa.enroll_confirm", outcome="failure", user_id=principal.user.id)
        db.commit()
        raise AppError(
            "The code is incorrect. Check your authenticator app and try again.",
            code="invalid_mfa_code",
            status_code=400,
        )
    enr.status, enr.confirmed_at = "active", now
    codes = idsvc.issue_recovery_codes(db, s, enr, now)
    sess = db.get(UserSession, principal.session.id)
    sess.mfa_verified_at = now
    token, csrf = idsvc.rotate_session(s, sess)
    idsvc.revoke_sessions(db, principal.user.id, now, "mfa_enrolled", keep=sess.id)
    _sec(request, db, event_type="auth.mfa.enrolled", outcome="success", user_id=principal.user.id)
    db.commit()
    _set_cookies(request, response, token, csrf)
    _send(
        request,
        mail.send_security_notice,
        principal.user.email,
        principal.user.full_name,
        "multi-factor authentication was enabled",
    )
    return {"recovery_codes": codes}


@router.post("/auth/mfa/recovery-codes")
def regenerate_recovery_codes(
    body: PasswordConfirmIn,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    s, now = settings_of(request), clock_of(request).now()
    user = db.get(User, principal.user.id)
    if not _passwords(request).verify(user.password_hash, body.password):
        _sec(request, db, event_type="auth.mfa.recovery_regenerate", outcome="failure", user_id=user.id)
        db.commit()
        raise AppError("Password is incorrect.", code="invalid_credentials", status_code=400)
    enr = idsvc.active_or_pending(db, user.id, "active")
    if enr is None:
        raise AppError("Multi-factor authentication is not active.", code="mfa_not_enrolled", status_code=409)
    codes = idsvc.issue_recovery_codes(db, s, enr, now)
    _sec(request, db, event_type="auth.mfa.recovery_regenerate", outcome="success", user_id=user.id)
    db.commit()
    return {"recovery_codes": codes}


# --- passwords ---------------------------------------------------------------------------------
@router.post("/auth/password/change")
def change_password(
    body: ChangePasswordIn,
    request: Request,
    response: Response,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    s, now = settings_of(request), clock_of(request).now()
    user = db.get(User, principal.user.id)
    if not _passwords(request).verify(user.password_hash, body.current_password):
        _sec(request, db, event_type="auth.password.change", outcome="failure", user_id=user.id)
        db.commit()
        raise AppError("Current password is incorrect.", code="invalid_credentials", status_code=400)
    _check_password_policy(request, body.new_password, user.email_normalized)
    user.password_hash, user.password_changed_at = _passwords(request).hash(body.new_password), now
    sess = db.get(UserSession, principal.session.id)
    revoked = idsvc.revoke_sessions(db, user.id, now, "password_changed", keep=sess.id)
    token, csrf = idsvc.rotate_session(s, sess)
    _sec(
        request,
        db,
        event_type="auth.password.change",
        outcome="success",
        user_id=user.id,
        details={"other_sessions_revoked": revoked},
    )
    db.commit()
    _set_cookies(request, response, token, csrf)
    _send(request, mail.send_security_notice, user.email, user.full_name, "your password was changed")
    return {"message": "Password changed. Other sessions were signed out.", "other_sessions_revoked": revoked}


@router.post("/auth/password/forgot", status_code=202, dependencies=[Depends(require_trusted_origin)])
def forgot_password(body: EmailIn, request: Request, db: Session = Depends(get_db)):
    s, now = settings_of(request), clock_of(request).now()
    try:
        email = normalize_email(body.email)
    except ValueError:
        return {"message": GENERIC_EMAIL_SENT}
    ip = client_meta(request).ip
    if not (
        _rate_ok(request, f"forgot:ip:{ip}", 10, 3600)
        and _rate_ok(request, f"forgot:em:{email}", s.email_request_max, s.email_request_window_s)
    ):
        _sec(request, db, event_type="auth.password.forgot.rate_limited", outcome="denied")
        db.commit()
        return {"message": GENERIC_EMAIL_SENT}
    user = db.execute(select(User).where(User.email_normalized == email)).scalar_one_or_none()
    if user and user.status == "active":
        raw = idsvc.issue_account_token(
            db, s, user, "password_reset", now, timedelta(minutes=s.password_reset_ttl_minutes)
        )
        _sec(request, db, event_type="auth.password.reset_requested", outcome="success", user_id=user.id)
        db.commit()
        _send(request, mail.send_password_reset, user.email, user.full_name, raw)
    else:
        _sec(
            request, db, event_type="auth.password.reset_requested", outcome="denied", user_id=user.id if user else None
        )
        db.commit()
    return {"message": GENERIC_EMAIL_SENT}


@router.post("/auth/password/reset", dependencies=[Depends(require_trusted_origin)])
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    s, now = settings_of(request), clock_of(request).now()
    user = idsvc.consume_account_token(db, s, body.token, "password_reset", now)
    if user is None or user.status != "active":
        db.rollback()
        log_security_independently(request, TenantContext(), event_type="auth.password.reset", outcome="failure")
        raise AppError(LINK_INVALID, code="invalid_token", status_code=400)
    _check_password_policy(request, body.new_password, user.email_normalized)
    user.password_hash, user.password_changed_at = _passwords(request).hash(body.new_password), now
    user.failed_login_count, user.locked_until = 0, None
    revoked = idsvc.revoke_sessions(db, user.id, now, "password_reset")
    _sec(
        request,
        db,
        event_type="auth.password.reset",
        outcome="success",
        user_id=user.id,
        details={"sessions_revoked": revoked},
    )
    db.commit()
    _send(request, mail.send_security_notice, user.email, user.full_name, "your password was reset")
    return {"message": "Password updated. Sign in with your new password."}


# --- self-service profile / sessions ---------------------------------------------------------------
@router.get("/me")
def me(request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    u = principal.user
    return {
        "id": str(u.id),
        "email": u.email,
        "full_name": u.full_name,
        "status": u.status,
        "email_verified_at": u.email_verified_at.isoformat() if u.email_verified_at else None,
        "password_changed_at": u.password_changed_at.isoformat() if u.password_changed_at else None,
        "mfa_enrolled": principal.subject.mfa_enrolled,
        "recovery_codes_remaining": idsvc.remaining_recovery_codes(db, u.id) if principal.subject.mfa_enrolled else 0,
        "is_synthetic": u.is_synthetic,
    }


@router.patch("/me")
def update_me(
    body: ProfileIn, request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
):
    user = db.get(User, principal.user.id)
    user.full_name = body.full_name.strip()
    _sec(request, db, event_type="account.profile_updated", outcome="success", user_id=user.id)
    db.commit()
    return {"full_name": user.full_name}


@router.get("/me/sessions")
def my_sessions(request: Request, principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    now = clock_of(request).now()
    rows = db.execute(
        select(UserSession)
        .where(
            UserSession.user_id == principal.user.id,
            UserSession.revoked_at.is_(None),
            UserSession.absolute_expires_at > now,
            UserSession.idle_expires_at > now,
        )
        .order_by(UserSession.created_at.desc())
    ).scalars()
    return [
        {
            "id": str(r.id),
            "created_at": r.created_at.isoformat(),
            "last_seen_at": r.last_seen_at.isoformat(),
            "user_agent": r.user_agent,
            "current": r.id == principal.session.id,
        }
        for r in rows
    ]


@router.post("/me/sessions/{session_id}/revoke")
def revoke_my_session(
    session_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    sess = db.get(UserSession, session_id)
    if sess is None or sess.user_id != principal.user.id:  # no cross-user session access
        raise AppError("Session not found.", code="not_found", status_code=404)
    if sess.revoked_at is None:
        sess.revoked_at, sess.revoked_reason = clock_of(request).now(), "user_revoked"
        _sec(request, db, event_type="auth.session.revoked", outcome="success", user_id=principal.user.id)
        db.commit()
    return {"message": "Session revoked."}
