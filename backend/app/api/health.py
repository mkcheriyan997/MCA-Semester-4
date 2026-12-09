"""Liveness and readiness endpoints.

* ``/health/live``  - the process is up (no dependency checks).
* ``/health/ready`` - dependency readiness: database (+pgvector) and AI availability.
  Database failure => 503 ``not_ready``. AI failure => 200 ``degraded``: manual
  workflows must remain available when AI is down.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response
from starlette.concurrency import run_in_threadpool

from app import __version__
from app.ai import AIProvider, get_ai_provider
from app.core.config import get_settings
from app.core.db import DatabaseStatus, check_database

router = APIRouter(prefix="/health", tags=["health"])


def get_database_checker() -> Callable[[], DatabaseStatus]:
    return check_database


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("/live")
async def live() -> dict:
    s = get_settings()
    return {"status": "alive", "app": s.app_name, "version": __version__, "time": _now()}


@router.get("/ready")
async def ready(
    response: Response,
    db_check: Callable[[], DatabaseStatus] = Depends(get_database_checker),
    ai: AIProvider = Depends(get_ai_provider),
) -> dict:
    s = get_settings()
    db_status, ai_health = await asyncio.gather(run_in_threadpool(db_check), ai.health())
    db_ok = db_status.status == "ok"
    ai_ok = ai_health.status == "ok"
    if not db_ok:
        overall = "not_ready"
        response.status_code = 503
    elif not ai_ok:
        overall = "degraded"
    else:
        overall = "ready"
    ai_dict = ai_health.as_dict()
    ai_dict.pop("available_models", None)
    return {
        "status": overall,
        "time": _now(),
        "version": __version__,
        "environment": s.environment,
        "components": {
            "application": {"status": "ok"},
            "database": db_status.as_dict(),
            "ai": ai_dict,
        },
        "capabilities": {
            "manual_workflow": db_ok,
            "ai_assistance": db_ok and ai_ok,
        },
    }
