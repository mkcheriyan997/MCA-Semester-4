"""Minimal Ollama adapter (local, CPU inference). Uses only the documented REST API."""

from __future__ import annotations

import logging

import httpx

from app.ai.base import (
    AIHealth,
    AIModelNotFoundError,
    AIProvider,
    AIResponseError,
    AITimeoutError,
    AIUnavailableError,
    GenerationResult,
    InferenceOptions,
)

log = logging.getLogger("ethiclens.ai.ollama")


class OllamaProvider(AIProvider):
    name = "ollama"

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        health_timeout_s: float = 3.0,
        default_options: InferenceOptions | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.health_timeout_s = health_timeout_s
        self.default_options = default_options or InferenceOptions()
        self._transport = transport  # injectable for tests

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(timeout, connect=min(timeout, 3.0)),
            transport=self._transport,
        )

    async def _get_json(self, path: str, timeout: float) -> dict:
        try:
            async with self._client(timeout) as client:
                resp = await client.get(path)
        except httpx.TimeoutException as exc:
            raise AITimeoutError(f"Ollama {path} timed out after {timeout}s") from exc
        except httpx.TransportError as exc:
            raise AIUnavailableError(f"Ollama unreachable ({type(exc).__name__})") from exc
        if resp.status_code != 200:
            raise AIResponseError(f"Ollama {path} returned HTTP {resp.status_code}")
        try:
            return resp.json()
        except ValueError as exc:
            raise AIResponseError(f"Ollama {path} returned invalid JSON") from exc

    async def list_models(self) -> list[str]:
        data = await self._get_json("/api/tags", self.health_timeout_s)
        return [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]

    async def is_model_available(self, model: str | None = None) -> bool:
        target = model or self.model
        names = await self.list_models()
        return target in names or (":" not in target and f"{target}:latest" in names)

    async def health(self) -> AIHealth:
        try:
            version = (await self._get_json("/api/version", self.health_timeout_s)).get("version")
            models = await self.list_models()
        except (AIUnavailableError, AITimeoutError, AIResponseError) as exc:
            return AIHealth(provider=self.name, status="unavailable", model=self.model, detail=str(exc))
        available = self.model in models
        return AIHealth(
            provider=self.name,
            status="ok" if available else "degraded",
            model=self.model,
            model_available=available,
            server_version=version,
            available_models=models,
            detail=None if available else f"model '{self.model}' not installed",
        )

    async def generate(
        self, prompt: str, *, system: str | None = None, options: InferenceOptions | None = None
    ) -> GenerationResult:
        opts = options or self.default_options
        payload: dict = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "think": opts.think,
            "options": {
                "temperature": opts.temperature,
                "num_predict": opts.max_tokens,
                "num_ctx": opts.num_ctx,
            },
        }
        if system:
            payload["system"] = system
        if opts.seed is not None:
            payload["options"]["seed"] = opts.seed
        if opts.stop:
            payload["options"]["stop"] = list(opts.stop)
        try:
            async with self._client(opts.timeout_s) as client:
                resp = await client.post("/api/generate", json=payload)
        except httpx.TimeoutException as exc:
            raise AITimeoutError(f"Ollama generation timed out after {opts.timeout_s}s") from exc
        except httpx.TransportError as exc:
            raise AIUnavailableError(f"Ollama unreachable ({type(exc).__name__})") from exc
        if resp.status_code == 404:
            raise AIModelNotFoundError(f"model '{self.model}' not found on Ollama server")
        if resp.status_code != 200:
            raise AIResponseError(f"Ollama generate returned HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise AIResponseError("Ollama generate returned invalid JSON") from exc
        if "response" not in data:
            raise AIResponseError("Ollama generate response missing 'response' field")
        total_ns = data.get("total_duration")
        # Metadata only: prompt/response content is never logged.
        log.info(
            "ai_generate",
            extra={"provider": self.name, "model": self.model, "eval_count": data.get("eval_count")},
        )
        return GenerationResult(
            text=data["response"],
            model=data.get("model", self.model),
            provider=self.name,
            duration_ms=total_ns / 1e6 if isinstance(total_ns, (int, float)) else None,
            prompt_tokens=data.get("prompt_eval_count"),
            completion_tokens=data.get("eval_count"),
        )
