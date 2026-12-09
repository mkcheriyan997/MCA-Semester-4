import json

import httpx
import pytest

from app.ai.base import (
    AIModelNotFoundError,
    AIResponseError,
    AITimeoutError,
    AIUnavailableError,
    InferenceOptions,
)
from app.ai.ollama import OllamaProvider

TAGS = {"models": [{"name": "qwen3:8b"}, {"name": "other:latest"}]}


def make(handler, model="qwen3:8b"):
    return OllamaProvider("http://ollama.test", model, transport=httpx.MockTransport(handler))


def ok_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/version":
        return httpx.Response(200, json={"version": "0.40.21"})
    if request.url.path == "/api/tags":
        return httpx.Response(200, json=TAGS)
    if request.url.path == "/api/generate":
        body = json.loads(request.content)
        assert body["stream"] is False
        assert body["think"] is False
        assert body["options"] == {"temperature": 0.0, "num_predict": 8, "num_ctx": 2048}
        return httpx.Response(
            200,
            json={
                "model": "qwen3:8b",
                "response": "pong",
                "total_duration": 5_000_000,
                "prompt_eval_count": 10,
                "eval_count": 2,
            },
        )
    return httpx.Response(404)


async def test_health_ok():
    h = await make(ok_handler).health()
    assert h.status == "ok" and h.model_available and h.server_version == "0.40.21"


async def test_health_model_missing_is_degraded():
    h = await make(ok_handler, model="absent:1b").health()
    assert h.status == "degraded" and not h.model_available


async def test_model_available_latest_alias():
    assert await make(ok_handler, model="other").is_model_available()
    assert not await make(ok_handler).is_model_available("nope")


async def test_generate_success_and_options():
    r = await make(ok_handler).generate(
        "ping", options=InferenceOptions(max_tokens=8, num_ctx=2048, timeout_s=5)
    )
    assert r.text == "pong" and r.completion_tokens == 2 and r.duration_ms == 5.0


async def test_connection_error_health_unavailable_and_generate_raises():
    def handler(request):
        raise httpx.ConnectError("refused")

    p = make(handler)
    assert (await p.health()).status == "unavailable"
    with pytest.raises(AIUnavailableError):
        await p.generate("x")


async def test_timeout_maps_to_ai_timeout():
    def handler(request):
        raise httpx.ReadTimeout("slow")

    p = make(handler)
    with pytest.raises(AITimeoutError):
        await p.generate("x", options=InferenceOptions(timeout_s=0.1))
    assert (await p.health()).status == "unavailable"


@pytest.mark.parametrize(
    "status,exc", [(404, AIModelNotFoundError), (500, AIResponseError), (503, AIResponseError)]
)
async def test_http_errors(status, exc):
    p = make(lambda r: httpx.Response(status, json={"error": "x"}))
    with pytest.raises(exc):
        await p.generate("x")


async def test_invalid_json_and_missing_field():
    with pytest.raises(AIResponseError):
        await make(lambda r: httpx.Response(200, content=b"not json")).generate("x")
    with pytest.raises(AIResponseError):
        await make(lambda r: httpx.Response(200, json={"model": "m"})).generate("x")


async def test_real_unused_port(unused_port):
    p = OllamaProvider(f"http://127.0.0.1:{unused_port}", "qwen3:8b", health_timeout_s=1)
    h = await p.health()
    assert h.status == "unavailable"
    with pytest.raises(AIUnavailableError):
        await p.generate("x", options=InferenceOptions(timeout_s=1))
