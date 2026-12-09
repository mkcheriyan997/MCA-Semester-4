"""EthicLens FastAPI application (modular monolith entry point)."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware


def create_app() -> FastAPI:
    s = get_settings()
    configure_logging(s.log_level)
    app = FastAPI(
        title="EthicLens API",
        version=__version__,
        description="EthicLens development foundation (F1). Not production-ready.",
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID"],
    )
    register_exception_handlers(app)
    app.include_router(api_router)
    logging.getLogger("ethiclens").info(
        "startup", extra={"environment": s.environment, "runtime": s.runtime, "ai_provider": s.ai_provider}
    )
    return app


app = create_app()
