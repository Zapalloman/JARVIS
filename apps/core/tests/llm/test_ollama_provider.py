"""OllamaProvider against a mocked HTTP backend (respx)."""

from __future__ import annotations

import httpx
import pytest
import respx

from jarvis_core.llm.base import ChatMessage, LLMProviderError
from jarvis_core.llm.ollama_provider import OllamaProvider

BASE = "http://ollama.test:11434"


@pytest.fixture
async def provider() -> OllamaProvider:
    return OllamaProvider(name="ollama-test", base_url=BASE, default_model="qwen2.5:3b")


async def test_chat_returns_assistant_message(provider: OllamaProvider) -> None:
    payload = {
        "model": "qwen2.5:3b",
        "message": {"role": "assistant", "content": "hola, soy local"},
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": 7,
        "eval_count": 5,
    }
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/chat").mock(return_value=httpx.Response(200, json=payload))
        resp = await provider.chat(
            [ChatMessage(role="user", content="hola")],
            max_tokens=64,
            temperature=0.2,
        )
    assert resp.content == "hola, soy local"
    assert resp.provider == "ollama-test"
    assert resp.finish_reason == "stop"
    assert resp.usage.prompt_tokens == 7
    assert resp.usage.completion_tokens == 5
    assert resp.usage.total_tokens == 12
    await provider.aclose()


async def test_chat_translates_max_tokens_to_num_predict(provider: OllamaProvider) -> None:
    with respx.mock(base_url=BASE) as mock:
        route = mock.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={"model": "qwen2.5:3b", "message": {"role": "assistant", "content": "ok"}},
            )
        )
        await provider.chat([ChatMessage(role="user", content="x")], max_tokens=42)
    sent = route.calls[0].request
    body = sent.read().decode()
    assert '"num_predict":42' in body.replace(" ", "")
    assert '"max_tokens"' not in body
    await provider.aclose()


async def test_chat_raises_on_http_error(provider: OllamaProvider) -> None:
    with respx.mock(base_url=BASE) as mock:
        mock.post("/api/chat").mock(return_value=httpx.Response(500, json={"error": "boom"}))
        with pytest.raises(LLMProviderError, match="ollama chat failed"):
            await provider.chat([ChatMessage(role="user", content="hi")])
    await provider.aclose()


async def test_health_ok(provider: OllamaProvider) -> None:
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/tags").mock(return_value=httpx.Response(200, json={"models": []}))
        h = await provider.health()
    assert h.ok is True
    await provider.aclose()


async def test_health_unreachable(provider: OllamaProvider) -> None:
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/tags").mock(side_effect=httpx.ConnectError("boom"))
        h = await provider.health()
    assert h.ok is False
    assert h.detail is not None
    assert "unreachable" in h.detail
    await provider.aclose()
