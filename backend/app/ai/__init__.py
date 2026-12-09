"""Provider-independent AI interface. Application code depends on ``AIProvider`` only."""

from app.ai.base import (
    AIError,
    AIHealth,
    AIModelNotFoundError,
    AIProvider,
    AIResponseError,
    AITimeoutError,
    AIUnavailableError,
    GenerationResult,
    InferenceOptions,
)
from app.ai.factory import get_ai_provider

__all__ = [
    "AIError",
    "AIHealth",
    "AIModelNotFoundError",
    "AIProvider",
    "AIResponseError",
    "AITimeoutError",
    "AIUnavailableError",
    "GenerationResult",
    "InferenceOptions",
    "get_ai_provider",
]
