"""Provider-neutral AI contracts.

AI output is advisory only. Nothing in this layer makes or records an ethics
decision; human committee decisions remain authoritative.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class AIError(Exception):
    """Base class for all AI provider failures (callers catch this, never provider internals)."""

    code = "ai_error"


class AIUnavailableError(AIError):
    code = "ai_unavailable"


class AITimeoutError(AIError):
    code = "ai_timeout"


class AIModelNotFoundError(AIError):
    code = "ai_model_not_found"


class AIResponseError(AIError):
    code = "ai_bad_response"


@dataclass(frozen=True)
class InferenceOptions:
    temperature: float = 0.0
    max_tokens: int = 512
    num_ctx: int = 4096
    timeout_s: float = 120.0
    think: bool = False  # Qwen3 reasoning mode; off by default (latency)
    seed: int | None = None
    stop: tuple[str, ...] = ()


@dataclass
class AIHealth:
    provider: str
    status: str  # "ok" | "degraded" | "unavailable" | "disabled" | "misconfigured"
    model: str | None = None
    model_available: bool = False
    server_version: str | None = None
    detail: str | None = None
    available_models: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class GenerationResult:
    text: str
    model: str
    provider: str
    duration_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class AIProvider(ABC):
    name: str = "abstract"

    @abstractmethod
    async def health(self) -> AIHealth:
        """Never raises; returns a status object."""

    @abstractmethod
    async def is_model_available(self, model: str | None = None) -> bool:
        """Raises AIError subclasses on transport failure."""

    @abstractmethod
    async def generate(
        self, prompt: str, *, system: str | None = None, options: InferenceOptions | None = None
    ) -> GenerationResult:
        """Raises AIError subclasses on failure."""


class DisabledProvider(AIProvider):
    """Used when AI is switched off or misconfigured; manual workflows keep working."""

    name = "disabled"

    def __init__(self, reason: str = "AI provider disabled by configuration", status: str = "disabled"):
        self.reason = reason
        self.status = status

    async def health(self) -> AIHealth:
        return AIHealth(provider=self.name, status=self.status, detail=self.reason)

    async def is_model_available(self, model: str | None = None) -> bool:
        return False

    async def generate(self, prompt, *, system=None, options=None) -> GenerationResult:
        raise AIUnavailableError(self.reason)
