"""Credential primitives: Argon2id, HMAC token hashing, AES-GCM secret box, recovery codes,
password policy, email normalisation, rate limiter, production configuration guards."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from cryptography.exceptions import InvalidTag
from pydantic import ValidationError

from app.core.clock import FixedClock
from app.core.config import Settings
from app.core.ratelimit import RateLimiter
from app.core.security import (
    PasswordService,
    SecretBox,
    new_recovery_codes,
    new_token,
    normalize_email,
    password_problems,
    recovery_code_hash,
    token_hash,
)

KEY = "k" * 43


def settings(**kw):
    base = {
        "_env_file": None,
        "secret_key": "s" * 48,
        "mfa_encryption_key": "A" * 43 + "=",
        "password_hash_time_cost": 1,
        "password_hash_memory_kib": 8192,
        "password_hash_parallelism": 1,
    }
    return Settings(**(base | kw))


def test_argon2id_hash_and_verify():
    ps = PasswordService(settings())
    h = ps.hash("Correct-Horse-Battery-9")
    assert h.startswith("$argon2id$") and "Correct-Horse" not in h
    assert ps.verify(h, "Correct-Horse-Battery-9")
    assert not ps.verify(h, "wrong")
    assert not ps.verify(None, "anything")  # unknown user path still runs a hash


def test_token_hash_is_keyed_and_deterministic():
    t = new_token()
    a, b = settings(), settings(secret_key="t" * 48)
    assert token_hash(a, t) == token_hash(a, t) != token_hash(b, t)
    assert len(t) >= 40


def test_secret_box_binds_ciphertext_to_user():
    s = settings()
    box = SecretBox.from_settings(s)
    u1, u2 = uuid.uuid4(), uuid.uuid4()
    ct = box.encrypt("JBSWY3DPEHPK3PXP", u1)
    assert b"JBSWY3DPEHPK3PXP" not in ct
    assert box.decrypt(ct, u1) == "JBSWY3DPEHPK3PXP"
    with pytest.raises(InvalidTag):
        box.decrypt(ct, u2)


def test_recovery_codes_unique_and_hash_normalised():
    codes = new_recovery_codes()
    assert len(codes) == 10 and len(set(codes)) == 10
    s = settings()
    assert recovery_code_hash(s, codes[0]) == recovery_code_hash(s, codes[0].lower().replace("-", " "))


@pytest.mark.parametrize("pw,ok", [("short", False), ("alice-is-great-2026", False), ("Long-enough-passphrase", True)])
def test_password_policy(pw, ok):
    assert (password_problems(pw, email="alice@example.test", min_length=12) == []) is ok


def test_email_normalisation():
    assert normalize_email("  Alice@Example.TEST ") == "alice@example.test"
    for bad in ("no-at-sign", "a@b", "a b@example.test", "x" * 300 + "@example.test"):
        with pytest.raises(ValueError):
            normalize_email(bad)


def test_rate_limiter_sliding_window():
    clock = FixedClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    rl = RateLimiter(clock)
    assert all(rl.hit("k", 3, 60) for _ in range(3))
    assert not rl.hit("k", 3, 60)
    clock.advance(seconds=61)
    assert rl.hit("k", 3, 60)


def test_production_requires_secure_cookies_and_strong_argon2():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", cookie_secure=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", cookie_secure=True, password_hash_time_cost=1)


def test_dev_mail_must_be_local():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, smtp_host="smtp.gmail.com")


@pytest.mark.parametrize(
    "env,host,ok",
    [
        ("development", "127.0.0.1:8000", True),
        ("development", "localhost:5173", True),
        ("development", "ethiclens.example.org", False),
        ("production", "127.0.0.1", False),
    ],
)
def test_insecure_cookie_exception_is_loopback_dev_only(env, host, ok):
    s = Settings(_env_file=None, environment="development", cookie_secure=False)
    s = s.model_copy(update={"environment": env})
    assert s.insecure_cookie_allowed_for(host) is ok
