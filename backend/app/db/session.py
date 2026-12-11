"""Sessions carrying a tenant context into PostgreSQL row-level security.

The context is applied with ``set_config(..., is_local => true)`` at the start of EVERY
transaction (``after_begin``), so it is scoped to that transaction and discarded on
commit/rollback - a pooled connection can never carry one request's tenant into
another. An empty context is applied explicitly when none is set (deny by default).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache

from fastapi import Request
from sqlalchemy import event
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import get_engine


@dataclass(frozen=True)
class TenantContext:
    user_id: uuid.UUID | None = None
    tenant_ids: tuple[uuid.UUID, ...] = field(default_factory=tuple)
    platform: bool = False
    # Knowledge-base write mode ('' | 'global' | 'tenant'), set only after authorisation (0006 RLS).
    kb_write: str = ""


EMPTY = TenantContext()


def apply_context(conn: Connection, ctx: TenantContext) -> None:
    conn.exec_driver_sql(
        "SELECT set_config('ethiclens.user_id', %s, true), "
        "set_config('ethiclens.tenant_ids', %s, true), "
        "set_config('ethiclens.platform', %s, true), "
        "set_config('ethiclens.kb_write', %s, true)",
        (
            str(ctx.user_id) if ctx.user_id else "",
            "{" + ",".join(str(t) for t in ctx.tenant_ids) + "}",
            "on" if ctx.platform else "off",
            ctx.kb_write if ctx.kb_write in ("global", "tenant") else "",
        ),
    )


class AppSession(Session):
    pass


@event.listens_for(AppSession, "after_begin")
def _apply_on_begin(session: Session, transaction, connection: Connection) -> None:
    apply_context(connection, session.info.get("tenant_ctx", EMPTY))


def set_tenant_context(session: Session, ctx: TenantContext) -> None:
    session.info["tenant_ctx"] = ctx
    if session.in_transaction():
        apply_context(session.connection(), ctx)


def get_tenant_context(session: Session) -> TenantContext:
    return session.info.get("tenant_ctx", EMPTY)


@lru_cache
def _factory_for(engine_id: int, engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, class_=AppSession, expire_on_commit=False, autoflush=False)


def session_factory(engine: Engine | None = None) -> sessionmaker:
    engine = engine or get_engine()
    return _factory_for(id(engine), engine)


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request (factory from app.state, so tests can
    bind a disposable database). Endpoints commit explicitly; anything uncommitted is
    rolled back here."""
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.rollback()
        db.close()
