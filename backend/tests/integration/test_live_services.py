"""Live checks against EthicLens services and local Ollama. Run via scripts/test.sh."""

import time
import uuid

import httpx
import pytest
from sqlalchemy import text

from app.ai.base import InferenceOptions
from app.ai.factory import get_ai_provider
from app.core.config import get_settings
from app.core.db import check_database, get_engine
from app.core.mail import send_mail

pytestmark = pytest.mark.integration


def test_database_connectivity_and_pgvector():
    st = check_database()
    assert st.status == "ok", st.detail
    assert st.pgvector_version and st.vector_query_ok
    with get_engine().begin() as conn:
        assert conn.execute(text("SELECT current_database()")).scalar_one() == get_settings().db_name
        conn.execute(text("CREATE TEMP TABLE f1_vec (id int, v vector(3)) ON COMMIT DROP"))
        conn.execute(text("INSERT INTO f1_vec VALUES (1,'[1,0,0]'),(2,'[0,1,0]'),(3,'[0.9,0.1,0]')"))
        nearest = conn.execute(text("SELECT id FROM f1_vec ORDER BY v <-> '[1,0,0]' LIMIT 2")).scalars().all()
        assert nearest == [1, 3]


def test_migrations_at_head():
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    from app.core.config import REPO_ROOT

    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    with get_engine().connect() as conn:
        assert MigrationContext.configure(conn).get_current_revision() == head


async def test_ollama_live_health_and_generation():
    ai = get_ai_provider()
    h = await ai.health()
    assert h.status == "ok", h.detail
    assert await ai.is_model_available()
    r = await ai.generate(
        "Reply with exactly one word: pong",
        options=InferenceOptions(max_tokens=16, timeout_s=120, think=False),
    )
    assert r.text.strip(), "empty model response"
    assert r.model.startswith(get_settings().ai_model.split(":")[0])


def test_ready_endpoint_live():
    from fastapi.testclient import TestClient

    from app.main import app

    body = TestClient(app).get("/api/v1/health/ready").json()
    assert body["status"] == "ready", body


def test_mailpit_receives_mail():
    s = get_settings()
    subject = f"EthicLens F1 synthetic test {uuid.uuid4().hex[:12]}"
    send_mail("reviewer@example.test", subject, "Synthetic development message. No real data.")
    found = False
    for _ in range(20):
        r = httpx.get(
            f"{s.mailpit_api_url}/api/v1/search", params={"query": f'subject:"{subject}"'}, timeout=5
        )
        r.raise_for_status()
        if r.json().get("messages_count", 0) >= 1:
            found = True
            break
        time.sleep(0.25)
    assert found, "message not found in Mailpit"
