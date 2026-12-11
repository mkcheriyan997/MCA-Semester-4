"""F2 integration fixtures: one disposable database (ethiclens_t_*) migrated to head for
the test session, fresh synthetic 'worlds' per test, an app bound to the least-privileged
runtime role with an injectable FixedClock, and captured outbound mail."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import pyotp
import pytest
from fastapi.testclient import TestClient

from app.core.clock import FixedClock
from app.core.db import make_engine
from app.db.session import session_factory
from app.devtools.seed import Seeder, World
from tests.support.dbtools import disposable_database, upgrade

ORIGIN = "http://127.0.0.1:5173"
BASE_URL = "http://127.0.0.1:8000"
API = "/api/v1"
FAST_ARGON = {"password_hash_time_cost": 1, "password_hash_memory_kib": 8192, "password_hash_parallelism": 1}


@pytest.fixture(scope="session")
def db_settings(tmp_path_factory):
    with disposable_database() as s:
        upgrade(s, "head")
        # F3: preserved originals of the disposable database live in a disposable store too
        yield s.model_copy(update=FAST_ARGON | {"kb_store_dir": tmp_path_factory.mktemp("kbstore")})


@pytest.fixture(scope="session")
def owner_engine(db_settings):
    eng = make_engine(db_settings.database_owner_url)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def app_engine(db_settings):
    eng = make_engine(db_settings.database_url, pool_size=2, max_overflow=0)
    yield eng
    eng.dispose()


@pytest.fixture
def clock():
    # Mid-day in Asia/Kolkata so appointment/day boundaries are not crossed accidentally.
    now = datetime.now(timezone.utc).replace(hour=6, minute=0, second=0, microsecond=0)
    return FixedClock(now)


@pytest.fixture
def owner_db(owner_engine):
    db = session_factory(owner_engine)()
    yield db
    db.rollback()
    db.close()


@pytest.fixture
def world(db_settings, owner_db, clock) -> World:
    w = Seeder(owner_db, db_settings, preenroll_mfa=True, now=clock.now()).build()
    owner_db.commit()
    return w


@dataclass
class Mailbox:
    messages: list[dict] = field(default_factory=list)

    def last_to(self, to: str) -> dict:
        for m in reversed(self.messages):
            if m["to"] == to:
                return m
        raise AssertionError(f"no mail to {to}")

    def token_for(self, to: str) -> str:
        body = self.last_to(to)["body"]
        return body.split("?token=", 1)[1].split()[0]


@pytest.fixture
def mailbox(monkeypatch) -> Mailbox:
    box = Mailbox()

    def fake_send(to, subject, body, settings=None):
        box.messages.append({"to": to, "subject": subject, "body": body})
        return subject

    monkeypatch.setattr("app.modules.identity.mail.send_mail", fake_send)
    return box


@pytest.fixture
def app(db_settings, app_engine, clock, mailbox):
    from app.main import create_app

    return create_app(settings=db_settings, engine=app_engine, clock=clock)


class Api:
    """Browser-like client: cookies, trusted Origin and the CSRF header from the cookie."""

    def __init__(self, app, clock):
        self.c = TestClient(app, base_url=BASE_URL)
        self.clock = clock

    def _headers(self, extra=None, origin=True):
        h = {}
        if origin:
            h["Origin"] = ORIGIN
        csrf = self.c.cookies.get("ethiclens_csrf")
        if csrf:
            h["X-CSRF-Token"] = csrf
        h.update(extra or {})
        return h

    def get(self, path, **kw):
        return self.c.get(API + path, **kw)

    def post(self, path, json=None, headers=None, origin=True):
        return self.c.post(API + path, json=json if json is not None else {}, headers=self._headers(headers, origin))

    def patch(self, path, json=None):
        return self.c.patch(API + path, json=json, headers=self._headers())

    def login(self, user, mfa=True):
        r = self.post("/auth/login", {"email": user.email, "password": user.password})
        assert r.status_code == 200, r.text
        if mfa and r.json()["mfa"] == "required":
            self.mfa(user)
        return r

    def totp(self, user):
        self.clock.advance(seconds=31)  # a fresh step: replay protection rejects reused steps
        return pyotp.TOTP(user.totp_secret).at(self.clock.now())

    def mfa(self, user):
        r = self.post("/auth/mfa/verify", {"code": self.totp(user)})
        assert r.status_code == 200, r.text
        return r


@pytest.fixture
def api_factory(app, clock):
    return lambda: Api(app, clock)


@pytest.fixture
def as_user(api_factory, world):
    def _login(key, mfa=True):
        a = api_factory()
        a.login(world.users[key], mfa=mfa)
        return a

    return _login


def later(clock: FixedClock, **kw) -> None:
    clock.advance(**kw)


ONE_DAY = timedelta(days=1)
