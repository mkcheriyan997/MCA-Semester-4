"""Credential primitives. Nothing here logs or returns secrets except to the caller
that must deliver them once (new tokens, recovery codes).

* Passwords: Argon2id (argon2-cffi), parameters from settings.
* Opaque tokens (session, CSRF, activation, reset): 256-bit random, stored as
  HMAC-SHA256(secret_key, token) so a database leak does not reveal usable tokens.
* Recovery codes: 10 x 50-bit codes, stored as HMAC hashes, single use.
* TOTP secrets: AES-256-GCM with the user id as associated data.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings

# --- email ---------------------------------------------------------------------
_EMAIL_RE = re.compile(
    r"^(?=.{3,254}$)[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$"
)


def normalize_email(value: str) -> str:
    v = (value or "").strip()
    if not _EMAIL_RE.match(v) or ".." in v:
        raise ValueError("invalid email address")
    return v.lower()


# --- passwords -----------------------------------------------------------------
_COMMON = {
    "password", "password123", "123456789012", "qwertyuiopas", "letmein12345",
    "administrator", "welcome12345", "ethiclens123", "changeme1234", "iloveyou1234",
}


def password_problems(password: str, *, email: str | None, min_length: int) -> list[str]:
    problems = []
    if len(password) < min_length:
        problems.append(f"must be at least {min_length} characters")
    if len(password) > 128:
        problems.append("must be at most 128 characters")
    if password.lower() in _COMMON:
        problems.append("is too common")
    if email and email.split("@")[0].lower() in password.lower():
        problems.append("must not contain your email name")
    if len(set(password)) < 5:
        problems.append("is too repetitive")
    return problems


class PasswordService:
    def __init__(self, s: Settings):
        self._ph = PasswordHasher(
            time_cost=s.password_hash_time_cost,
            memory_cost=s.password_hash_memory_kib,
            parallelism=s.password_hash_parallelism,
            type=Type.ID,
        )
        # Used to equalise timing when the account does not exist.
        self._dummy = self._ph.hash(secrets.token_urlsafe(16))

    def hash(self, password: str) -> str:
        return self._ph.hash(password)

    def verify(self, stored_hash: str | None, password: str) -> bool:
        try:
            return self._ph.verify(stored_hash or self._dummy, password) and stored_hash is not None
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, stored_hash: str) -> bool:
        return self._ph.check_needs_rehash(stored_hash)


# --- opaque tokens ---------------------------------------------------------------
def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(s: Settings, token: str) -> bytes:
    return hmac.new(s.secret_key_bytes(), token.encode(), hashlib.sha256).digest()


def tokens_equal(a: bytes, b: bytes) -> bool:
    return hmac.compare_digest(a, b)


# --- recovery codes ---------------------------------------------------------------
_RC_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


def new_recovery_codes(n: int = 10) -> list[str]:
    out = []
    for _ in range(n):
        raw = "".join(secrets.choice(_RC_ALPHABET) for _ in range(10))
        out.append(f"{raw[:5]}-{raw[5:]}")
    return out


def normalize_recovery_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


def recovery_code_hash(s: Settings, code: str) -> bytes:
    return token_hash(s, "rc:" + normalize_recovery_code(code))


# --- MFA secret encryption --------------------------------------------------------
@dataclass(frozen=True)
class SecretBox:
    key: bytes

    @classmethod
    def from_settings(cls, s: Settings) -> SecretBox:
        return cls(s.mfa_key_bytes())

    def encrypt(self, plaintext: str, user_id: uuid.UUID) -> bytes:
        nonce = secrets.token_bytes(12)
        return nonce + AESGCM(self.key).encrypt(nonce, plaintext.encode(), user_id.bytes)

    def decrypt(self, blob: bytes, user_id: uuid.UUID) -> str:
        return AESGCM(self.key).decrypt(blob[:12], blob[12:], user_id.bytes).decode()


def b32_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
