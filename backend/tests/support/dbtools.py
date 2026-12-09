"""Disposable-database helpers (owner connection). Never touches the dev database
'ethiclens' or any LabOps database: names are always ethiclens_t_<random>."""

from __future__ import annotations

import secrets
from contextlib import contextmanager

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.core.config import REPO_ROOT, Settings, get_settings


def _admin_engine(s: Settings):
    return create_engine(s.database_owner_url, isolation_level="AUTOCOMMIT", hide_parameters=True)


def alembic_config(s: Settings) -> Config:
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.attributes["database_url"] = s.database_owner_url
    return cfg


@contextmanager
def disposable_database(prefix: str = "ethiclens_t_"):
    base = get_settings()
    name = f"{prefix}{secrets.token_hex(4)}"
    assert name.startswith("ethiclens_t_")
    admin = _admin_engine(base)
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
    s = base.model_copy(update={"db_name": name})
    try:
        yield s
    finally:
        with admin.connect() as c:
            c.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :n AND pid <> pg_backend_pid()"
                ),
                {"n": name},
            )
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()


def upgrade(s: Settings, rev: str = "head") -> None:
    command.upgrade(alembic_config(s), rev)


def downgrade(s: Settings, rev: str) -> None:
    command.downgrade(alembic_config(s), rev)
