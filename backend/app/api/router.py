from fastapi import APIRouter

from app.api import health
from app.modules.governance import api as governance_api
from app.modules.identity import api as identity_api
from app.modules.knowledge import api as knowledge_api

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(health.diagnostics_router)
api_router.include_router(identity_api.router)
api_router.include_router(governance_api.router)
api_router.include_router(knowledge_api.router)
