import pytest
from fastapi.testclient import TestClient

from app.ai import get_ai_provider
from app.ai.base import AIHealth, AIProvider, DisabledProvider
from app.ai.ollama import OllamaProvider
from app.api.health import get_database_checker
from app.core.db import DatabaseStatus
from app.main import app

DB_OK = DatabaseStatus(status="ok", server_version="17", pgvector_version="0.8.7", vector_query_ok=True)
DB_DOWN = DatabaseStatus(status="error", detail="database unavailable (OperationalError)")


class FakeAI(AIProvider):
    name = "fake"

    def __init__(self, status: str):
        self.status = status

    async def health(self):
        return AIHealth(provider="fake", status=self.status, model="m", model_available=self.status == "ok")

    async def is_model_available(self, model=None):
        return self.status == "ok"

    async def generate(self, prompt, *, system=None, options=None):
        raise NotImplementedError


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def _override(db: DatabaseStatus, ai: AIProvider):
    app.dependency_overrides[get_database_checker] = lambda: lambda: db
    app.dependency_overrides[get_ai_provider] = lambda: ai


def test_live(client):
    r = client.get("/api/v1/health/live")
    assert r.status_code == 200
    assert r.json()["status"] == "alive"
    assert "x-request-id" in r.headers


def test_ready_all_ok(client):
    _override(DB_OK, FakeAI("ok"))
    r = client.get("/api/v1/health/ready")
    body = r.json()
    assert r.status_code == 200
    assert body["status"] == "ready"
    # F2: public readiness is minimal - no versions, model names or error detail.
    assert body["components"]["database"] == {"status": "ok", "vector_query_ok": True}
    assert body["components"]["ai"] == {"status": "ok", "model_available": True}
    assert "version" not in body and "environment" not in body
    assert body["capabilities"] == {"manual_workflow": True, "ai_assistance": True}


@pytest.mark.parametrize("ai_status", ["unavailable", "degraded", "disabled", "misconfigured"])
def test_ready_degraded_when_ai_not_ok(client, ai_status):
    _override(DB_OK, FakeAI(ai_status))
    r = client.get("/api/v1/health/ready")
    body = r.json()
    assert r.status_code == 200
    assert body["status"] == "degraded"
    assert body["components"]["ai"]["status"] == ai_status
    assert body["capabilities"]["manual_workflow"] is True
    assert body["capabilities"]["ai_assistance"] is False


def test_ready_not_ready_when_db_down(client):
    _override(DB_DOWN, FakeAI("ok"))
    r = client.get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json()["status"] == "not_ready"
    assert r.json()["components"]["database"]["status"] == "error"


def test_ready_with_real_adapter_on_unused_port(client, unused_port):
    """Isolated adapter pointed at a port with no listener: app degrades, does not crash."""
    ai = OllamaProvider(base_url=f"http://127.0.0.1:{unused_port}", model="qwen3:8b", health_timeout_s=1)
    _override(DB_OK, ai)
    r = client.get("/api/v1/health/ready")
    body = r.json()
    assert r.status_code == 200
    assert body["status"] == "degraded"
    assert body["components"]["ai"]["status"] == "unavailable"
    assert "detail" not in body["components"]["ai"]  # detail only via /admin/diagnostics


def test_ready_with_disabled_provider(client):
    _override(DB_OK, DisabledProvider())
    assert client.get("/api/v1/health/ready").json()["components"]["ai"]["status"] == "disabled"


def test_ready_hides_failure_detail(client):
    _override(DB_DOWN, FakeAI("ok"))
    r = client.get("/api/v1/health/ready")
    assert "detail" not in r.json()["components"]["database"]
    assert "OperationalError" not in r.text


def test_diagnostics_requires_authentication(client):
    r = client.get("/api/v1/admin/diagnostics")
    assert r.status_code == 401


def test_security_headers_on_api(client):
    r = client.get("/api/v1/health/live")
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in r.headers["content-security-policy"]
