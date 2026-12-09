"""Build the configured AI provider."""

from __future__ import annotations

from urllib.parse import urlparse

from app.ai.base import AIProvider, DisabledProvider, InferenceOptions
from app.ai.ollama import OllamaProvider
from app.core.config import Settings, get_settings

_LOOPBACK = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}


def build_ai_provider(s: Settings) -> AIProvider:
    if s.ai_provider == "disabled":
        return DisabledProvider()
    host = urlparse(s.ollama_base_url).hostname or ""
    if s.runtime == "container" and host in _LOOPBACK:
        # Inside a container, loopback is the container itself, not the host's Ollama.
        return DisabledProvider(
            reason=(
                "Ollama URL points to container loopback; set ETHICLENS_OLLAMA_BASE_URL "
                "to an explicitly authorised reachable endpoint"
            ),
            status="misconfigured",
        )
    return OllamaProvider(
        base_url=s.ollama_base_url,
        model=s.ai_model,
        health_timeout_s=s.ai_health_timeout_s,
        default_options=InferenceOptions(
            temperature=s.ai_temperature,
            max_tokens=s.ai_max_tokens,
            num_ctx=s.ai_num_ctx,
            timeout_s=s.ai_request_timeout_s,
        ),
    )


def get_ai_provider() -> AIProvider:
    return build_ai_provider(get_settings())
