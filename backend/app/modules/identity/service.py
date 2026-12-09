"""Identity service: sessions, account tokens, passwords and TOTP MFA.

All credential material is stored hashed (Argon2id / HMAC-SHA256) or encrypted
(AES-256-GCM); plaintext tokens/codes are returned only to the caller that must deliver
them once (cookie, email link, one-time recovery-code display).
"""

from __future__ import annotations

import base64
import io
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import pyotp
import segno
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import (
    SecretBox,
    b32_secret,
    new_recovery_codes,
    new_token,
    recovery_code_hash,
    token_hash,
)
from app.modules.identity.models import AccountToken, MfaEnrollment, MfaRecoveryCode, User, UserSession

TOTP_STEP = 30
TOTP_DRIFT_STEPS = 1


# --- sessions ---------------------------------------------------------------------
@dataclass
class IssuedSession:
    session: UserSession
    token: str
    csrf: str


def issue_session(db: Session, s: Settings, user: User, now: datetime, user_agent: str | None) -> IssuedSession:
    token, csrf = new_token(), new_token()
    sess = UserSession(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=token_hash(s, token),
        csrf_hash=token_hash(s, csrf),
        created_at=now,
        last_seen_at=now,
        idle_expires_at=now + timedelta(minutes=s.session_idle_minutes),
        absolute_expires_at=now + timedelta(hours=s.session_absolute_hours),
        user_agent=(user_agent or "")[:200] or None,
    )
    db.add(sess)
    return IssuedSession(sess, token, csrf)


def rotate_session(s: Settings, sess: UserSession) -> tuple[str, str]:
    """New token + CSRF on privilege change (MFA verified, password changed): prevents fixation."""
    token, csrf = new_token(), new_token()
    sess.token_hash, sess.csrf_hash = token_hash(s, token), token_hash(s, csrf)
    return token, csrf


def revoke_sessions(db: Session, user_id: uuid.UUID, now: datetime, reason: str, keep: uuid.UUID | None = None) -> int:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revoked_reason=reason)
    )
    if keep is not None:
        stmt = stmt.where(UserSession.id != keep)
    return db.execute(stmt).rowcount or 0


# --- account tokens -----------------------------------------------------------------
def issue_account_token(
    db: Session,
    s: Settings,
    user: User,
    purpose: str,
    now: datetime,
    ttl: timedelta,
    created_by: uuid.UUID | None = None,
) -> str:
    # Only the newest token of a purpose is usable.
    db.execute(
        update(AccountToken)
        .where(AccountToken.user_id == user.id, AccountToken.purpose == purpose, AccountToken.used_at.is_(None))
        .values(used_at=now)
    )
    raw = new_token()
    db.add(
        AccountToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=token_hash(s, raw),
            expires_at=now + ttl,
            created_at=now,
            created_by=created_by,
        )
    )
    return raw


def consume_account_token(db: Session, s: Settings, raw: str, purpose: str, now: datetime) -> User | None:
    """Single use: the UPDATE succeeds once; expired or reused tokens return None."""
    if not raw or len(raw) > 200:
        return None
    row = db.execute(
        update(AccountToken)
        .where(
            AccountToken.token_hash == token_hash(s, raw),
            AccountToken.purpose == purpose,
            AccountToken.used_at.is_(None),
            AccountToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(AccountToken.user_id)
    ).first()
    return db.get(User, row[0]) if row else None


# --- TOTP --------------------------------------------------------------------------
def _matching_step(secret: str, code: str, now: datetime) -> int | None:
    code = (code or "").strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return None
    totp = pyotp.TOTP(secret, interval=TOTP_STEP)
    base = int(now.timestamp()) // TOTP_STEP
    for step in range(base - TOTP_DRIFT_STEPS, base + TOTP_DRIFT_STEPS + 1):
        if pyotp.utils.strings_equal(totp.at(step * TOTP_STEP), code):
            return step
    return None


def otpauth_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret, interval=TOTP_STEP).provisioning_uri(name=email, issuer_name="EthicLens (dev)")


def qr_data_uri(uri: str) -> str:
    buf = io.BytesIO()
    segno.make(uri, error="m").save(buf, kind="svg", scale=5, border=2)
    return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()


def start_enrollment(db: Session, s: Settings, user: User, now: datetime) -> tuple[MfaEnrollment, str]:
    db.execute(
        update(MfaEnrollment)
        .where(MfaEnrollment.user_id == user.id, MfaEnrollment.status == "pending")
        .values(status="disabled", disabled_at=now)
    )
    db.flush()
    secret = b32_secret()
    enr = MfaEnrollment(
        id=uuid.uuid4(),
        user_id=user.id,
        secret_ciphertext=SecretBox.from_settings(s).encrypt(secret, user.id),
        status="pending",
    )
    db.add(enr)
    return enr, secret


def active_or_pending(db: Session, user_id: uuid.UUID, status: str) -> MfaEnrollment | None:
    return db.execute(
        select(MfaEnrollment).where(MfaEnrollment.user_id == user_id, MfaEnrollment.status == status)
    ).scalar_one_or_none()


def verify_totp(s: Settings, enr: MfaEnrollment, code: str, now: datetime) -> bool:
    """Accepts +-1 step of drift; rejects reuse of an already-used (or older) step."""
    secret = SecretBox.from_settings(s).decrypt(enr.secret_ciphertext, enr.user_id)
    step = _matching_step(secret, code, now)
    if step is None or (enr.last_used_step is not None and step <= enr.last_used_step):
        return False
    enr.last_used_step = step
    return True


def issue_recovery_codes(db: Session, s: Settings, enr: MfaEnrollment, now: datetime) -> list[str]:
    db.execute(
        update(MfaRecoveryCode)
        .where(MfaRecoveryCode.user_id == enr.user_id, MfaRecoveryCode.used_at.is_(None))
        .values(used_at=now)  # invalidate previous batch
    )
    codes = new_recovery_codes()
    for c in codes:
        db.add(MfaRecoveryCode(user_id=enr.user_id, enrollment_id=enr.id, code_hash=recovery_code_hash(s, c)))
    return codes


def consume_recovery_code(db: Session, s: Settings, user_id: uuid.UUID, code: str, now: datetime) -> bool:
    row = db.execute(
        update(MfaRecoveryCode)
        .where(
            MfaRecoveryCode.user_id == user_id,
            MfaRecoveryCode.code_hash == recovery_code_hash(s, code),
            MfaRecoveryCode.used_at.is_(None),
        )
        .values(used_at=now)
        .returning(MfaRecoveryCode.id)
    ).first()
    return row is not None


def remaining_recovery_codes(db: Session, user_id: uuid.UUID) -> int:
    return len(
        db.execute(
            select(MfaRecoveryCode.id).where(MfaRecoveryCode.user_id == user_id, MfaRecoveryCode.used_at.is_(None))
        ).all()
    )
