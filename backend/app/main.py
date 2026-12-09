"""EthicLens FastAPI application (modular monolith entry point)."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.engine import Engine

from app import __version__
from app.api.router import api_router
from app.core.clock import Clock, SystemClock
from app.core.config import Settings, get_settings
from app.core.db import get_engine
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from app.core.ratelimit import RateLimiter
from app.core.security import PasswordService
from app.db.session import session_factory


def create_app(settings: Settings | None = None, engine: Engine | None = None, clock: Clock | None = None) -> FastAPI:
    s = settings or get_settings()
    configure_logging(s.log_level)
    app = FastAPI(
        title="EthicLens API",
        version=__version__,
        description="EthicLens development build (F2). Not production-ready.",
        docs_url="/docs" if s.environment != "production" else None,
        redoc_url=None,
    )
    app.state.settings = s
    app.state.clock = clock or SystemClock()
    app.state.engine = engine or get_engine()
    app.state.session_factory = session_factory(app.state.engine)
    app.state.rate_limiter = RateLimiter(app.state.clock)
    app.state.passwords = PasswordService(s)
    app.state.catalog = None
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", "X-Request-ID", "X-CSRF-Token"],
    )
    register_exception_handlers(app)
    app.include_router(api_router)
    logging.getLogger("ethiclens").info(
        "startup", extra={"environment": s.environment, "runtime": s.runtime, "ai_provider": s.ai_provider}
    )
    return app


app = create_app()
