from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai.base import DisabledProvider
from app.ai.factory import build_ai_provider
from app.ai.ollama import OllamaProvider
from app.core.config import Settings
from app.core.db import check_database
from app.core.errors import AppError, register_exception_handlers
from app.main import app


def test_factory_host_ollama():
    p = build_ai_provider(Settings(_env_file=None, runtime="host"))
    assert isinstance(p, OllamaProvider)


def test_factory_disabled():
    assert isinstance(build_ai_provider(Settings(_env_file=None, ai_provider="disabled")), DisabledProvider)


async def test_factory_container_rejects_loopback():
    p = build_ai_provider(Settings(_env_file=None, runtime="container", ollama_base_url="http://127.0.0.1:11434"))
    assert isinstance(p, DisabledProvider)
    assert (await p.health()).status == "misconfigured"


def test_database_url_does_not_leak_in_repr():
    s = Settings(_env_file=None, db_password="s3cret", db_app_password="app-s3cret", secret_key="k" * 40)
    assert "s3cret" not in repr(s)
    # F2: the application uses the least-privileged runtime role; migrations use the owner.
    assert "ethiclens_app:app-s3cret@" in s.database_url
    assert ":s3cret@" in s.database_owner_url and "app-s3cret" not in s.database_owner_url


def test_check_database_unreachable_does_not_raise(unused_port):
    from sqlalchemy import create_engine

    s = Settings(_env_file=None, db_port=unused_port, db_password="x")
    engine = create_engine(s.database_url, connect_args={"connect_timeout": 1})
    st = check_database(engine)
    assert st.status == "error" and "unavailable" in st.detail


def test_unknown_route_json_error():
    r = TestClient(app).get("/api/v1/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "http_404"


def test_app_error_and_unhandled_error_shapes():
    test_app = FastAPI()
    register_exception_handlers(test_app)

    @test_app.get("/app-error")
    def _a():
        raise AppError("bad thing", code="bad", status_code=409)

    @test_app.get("/boom")
    def _b():
        raise RuntimeError("internal secret detail")

    c = TestClient(test_app, raise_server_exceptions=False)
    r = c.get("/app-error")
    assert r.status_code == 409 and r.json()["error"]["code"] == "bad"
    r = c.get("/boom")
    assert r.status_code == 500
    assert "secret" not in r.text
