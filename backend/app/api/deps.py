"""Request dependencies: session authentication, CSRF/Origin verification, MFA gating,
tenant context and authorisation with audited denials."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import token_hash, tokens_equal
from app.db.session import TenantContext, get_db, set_tenant_context
from app.engines.authz import policy
from app.engines.authz.loader import Catalog, active_membership_institutions, load_catalog, load_subject
from app.engines.authz.model import Decision, Grant, StudyFacts, Subject
from app.modules.audit import service as audit
from app.modules.identity.models import User, UserSession

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


# --- app.state accessors -----------------------------------------------------------
def settings_of(request: Request) -> Settings:
    return request.app.state.settings


def clock_of(request: Request) -> Clock:
    return request.app.state.clock


def catalog_of(request: Request, db: Session) -> Catalog:
    cat = getattr(request.app.state, "catalog", None)
    if cat is None:
        cat = load_catalog(db)
        request.app.state.catalog = cat
    return cat


def cookie_names(s: Settings) -> tuple[str, str]:
    if s.cookie_secure:
        return "__Host-ethiclens_session", "__Host-ethiclens_csrf"
    return "ethiclens_session", "ethiclens_csrf"


@dataclass
class ClientMeta:
    ip: str | None
    user_agent: str | None
    correlation_id: str | None


def client_meta(request: Request) -> ClientMeta:
    return ClientMeta(
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        correlation_id=getattr(request.state, "request_id", None),
    )


def log_security_independently(request: Request, ctx: TenantContext, **kwargs) -> None:
    meta = client_meta(request)
    kwargs.setdefault("client_ip", meta.ip)
    kwargs.setdefault("user_agent", meta.user_agent)
    kwargs.setdefault("correlation_id", meta.correlation_id)
    audit.write_independently(request.app.state.session_factory, ctx, audit.security, **kwargs)


# --- origin / CSRF ------------------------------------------------------------------
def verify_origin(request: Request) -> None:
    """State-changing requests must come from a trusted origin (Origin, else Referer)."""
    s = settings_of(request)
    origin = request.headers.get("origin")
    if not origin:
        ref = request.headers.get("referer") or ""
        parts = ref.split("/")
        origin = "/".join(parts[:3]) if len(parts) >= 3 else ""
    if origin not in s.trusted_origins:
        log_security_independently(
            request, TenantContext(), event_type="csrf.origin_rejected", outcome="denied", details={"origin": origin}
        )
        raise AppError("Request origin not allowed", code="csrf_failed", status_code=403)


def require_trusted_origin(request: Request) -> None:
    if request.method in UNSAFE_METHODS:
        verify_origin(request)


def require_secure_cookie_context(request: Request) -> None:
    """Plain-HTTP cookies are a development exception restricted to loopback hosts."""
    s = settings_of(request)
    if not s.insecure_cookie_allowed_for(request.headers.get("host")):
        raise AppError("Insecure session transport refused", code="insecure_transport", status_code=403)


# --- principal ------------------------------------------------------------------------
@dataclass
class Principal:
    user: User
    session: UserSession
    subject: Subject
    ctx: TenantContext
    mfa_state: str  # not_required | verified | required | enrollment_required
    catalog: Catalog
    grants: list[Grant] = field(default_factory=list)

    @property
    def mfa_satisfied(self) -> bool:
        return self.mfa_state in ("not_required", "verified")

    def actor(self) -> audit.AuditActor:
        return audit.AuditActor(self.user.id, tuple(sorted({g.role_key for g in self.grants})))


def _unauthenticated(code: str, message: str) -> AppError:
    return AppError(message, code=code, status_code=401)


def require_session(request: Request, db: Session = Depends(get_db)) -> Principal:
    """Authenticated session; MFA may still be pending (use require_principal for that)."""
    s = settings_of(request)
    now = clock_of(request).now()
    session_cookie, _ = cookie_names(s)
    raw = request.cookies.get(session_cookie)
    if not raw:
        raise _unauthenticated("not_authenticated", "Sign in to continue.")
    sess = db.execute(select(UserSession).where(UserSession.token_hash == token_hash(s, raw))).scalar_one_or_none()
    if sess is None or sess.revoked_at is not None:
        raise _unauthenticated("session_invalid", "Your session is no longer valid. Sign in again.")
    if now >= sess.idle_expires_at or now >= sess.absolute_expires_at:
        sess.revoked_at, sess.revoked_reason = now, "expired"
        db.commit()
        raise _unauthenticated("session_expired", "Your session has expired. Sign in again.")
    user = db.get(User, sess.user_id)
    if user is None or user.status != "active":
        sess.revoked_at, sess.revoked_reason = now, f"account_{user.status if user else 'missing'}"
        db.commit()
        raise _unauthenticated("session_invalid", "Your session is no longer valid. Sign in again.")
    if request.method in UNSAFE_METHODS:
        verify_origin(request)
        header = request.headers.get("x-csrf-token") or ""
        if not header or not tokens_equal(token_hash(s, header), sess.csrf_hash):
            log_security_independently(
                request,
                TenantContext(user_id=user.id),
                event_type="csrf.token_rejected",
                outcome="denied",
                user_id=user.id,
            )
            raise AppError("Security token missing or invalid. Reload the page.", code="csrf_failed", status_code=403)

    ctx = TenantContext(user_id=user.id)
    set_tenant_context(db, ctx)
    tenants = active_membership_institutions(db, user.id)
    ctx = TenantContext(user_id=user.id, tenant_ids=tuple(sorted(tenants, key=str)))
    set_tenant_context(db, ctx)
    catalog = catalog_of(request, db)
    subject = load_subject(db, user, session_mfa_verified=sess.mfa_verified_at is not None, candidate_tenants=tenants)
    grants = policy.effective_grants(subject, now)
    needs_mfa = policy.requires_mfa(subject, catalog.role_requires_mfa, now)
    if not needs_mfa:
        mfa_state = "not_required"
    elif sess.mfa_verified_at is not None:
        mfa_state = "verified"
    elif subject.mfa_enrolled:
        mfa_state = "required"
    else:
        mfa_state = "enrollment_required"
    platform = any(g.institution_id is None and g.role_key == "platform_admin" for g in grants) and mfa_state in (
        "verified",
        "not_required",
    )
    ctx = TenantContext(
        user_id=user.id, tenant_ids=tuple(sorted(subject.active_institutions, key=str)), platform=platform
    )
    set_tenant_context(db, ctx)

    if (now - sess.last_seen_at) > timedelta(seconds=60):
        sess.last_seen_at = now
        sess.idle_expires_at = min(now + timedelta(minutes=s.session_idle_minutes), sess.absolute_expires_at)
        db.commit()  # context is re-applied automatically at the next transaction begin
    return Principal(user, sess, subject, ctx, mfa_state, catalog, grants)


def require_principal(principal: Principal = Depends(require_session)) -> Principal:
    """Authenticated AND MFA-satisfied (staff roles must have verified TOTP this session)."""
    if principal.mfa_state == "enrollment_required":
        raise AppError(
            "Set up multi-factor authentication to continue.", code="mfa_enrollment_required", status_code=403
        )
    if principal.mfa_state == "required":
        raise AppError("Multi-factor verification required.", code="mfa_required", status_code=403)
    return principal


# --- authorisation ----------------------------------------------------------------------
def check(
    request: Request,
    principal: Principal,
    permission: str,
    *,
    institution_id: uuid.UUID | None = None,
    committee_id: uuid.UUID | None = None,
    study: StudyFacts | None = None,
) -> Decision:
    c = principal.catalog
    return policy.decide(
        principal.subject,
        permission,
        now=clock_of(request).now(),
        role_permissions=c.role_permissions,
        role_requires_mfa=c.role_requires_mfa,
        permission_scope=c.permission_scope,
        permission_confidential=c.permission_confidential,
        institution_id=institution_id,
        committee_id=committee_id,
        study=study,
    )


def deny(
    request: Request,
    principal: Principal,
    *,
    action: str,
    reason: str,
    institution_id: uuid.UUID | None = None,
    committee_id: uuid.UUID | None = None,
    object_type: str | None = None,
    object_id=None,
    details: dict | None = None,
    message: str = "You do not have permission to perform this action.",
    status_code: int = 403,
    code: str = "forbidden",
) -> AppError:
    """Record a governance denial in its own transaction and return the error to raise."""
    audit.write_independently(
        request.app.state.session_factory,
        principal.ctx,
        audit.governance,
        action=action,
        outcome="denied",
        actor=principal.actor(),
        institution_id=institution_id,
        committee_id=committee_id,
        object_type=object_type,
        object_id=object_id,
        details={"reason": reason, **(details or {})},
        correlation_id=client_meta(request).correlation_id,
    )
    log_security_independently(
        request,
        principal.ctx,
        event_type="authz.denied",
        outcome="denied",
        user_id=principal.user.id,
        details={"action": action, "reason": reason},
    )
    return AppError(message, code=code, status_code=status_code)


def authorize(
    request: Request,
    principal: Principal,
    permission: str,
    *,
    institution_id: uuid.UUID | None = None,
    committee_id: uuid.UUID | None = None,
    study: StudyFacts | None = None,
    object_type: str | None = None,
    object_id=None,
) -> Decision:
    d = check(request, principal, permission, institution_id=institution_id, committee_id=committee_id, study=study)
    if not d.allowed:
        raise deny(
            request,
            principal,
            action=f"authz:{permission}",
            reason=d.reason,
            institution_id=institution_id or (study.institution_id if study else None),
            committee_id=committee_id,
            object_type=object_type,
            object_id=object_id,
        )
    return d
