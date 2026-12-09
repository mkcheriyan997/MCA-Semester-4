"""Database engine and readiness probe (PostgreSQL + pgvector)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings

log = logging.getLogger("ethiclens.db")


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return create_engine(
        s.database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        connect_args={"connect_timeout": s.db_connect_timeout_s},
    )


def get_sessionmaker() -> sessionmaker:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


@dataclass
class DatabaseStatus:
    status: str  # "ok" | "error"
    server_version: str | None = None
    pgvector_version: str | None = None
    vector_query_ok: bool = False
    detail: str | None = None

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def check_database(engine: Engine | None = None) -> DatabaseStatus:
    """Run real queries: connectivity, pgvector extension presence and a vector operation."""
    try:
        engine = engine or get_engine()
        with engine.connect() as conn:
            server_version = conn.execute(text("SHOW server_version")).scalar_one()
            ext = conn.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            ).scalar_one_or_none()
            if ext is None:
                return DatabaseStatus(
                    status="error",
                    server_version=server_version,
                    detail="pgvector extension not installed (run migrations)",
                )
            distance = conn.execute(text("SELECT '[1,2,3]'::vector <-> '[1,2,4]'::vector")).scalar_one()
            ok = abs(float(distance) - 1.0) < 1e-6
            return DatabaseStatus(
                status="ok" if ok else "error",
                server_version=server_version,
                pgvector_version=ext,
                vector_query_ok=ok,
                detail=None if ok else f"unexpected vector distance {distance}",
            )
    except Exception as exc:  # noqa: BLE001 - readiness must never raise
        log.warning("database_check_failed", extra={"exc_type": type(exc).__name__})
        return DatabaseStatus(status="error", detail=f"database unavailable ({type(exc).__name__})")
