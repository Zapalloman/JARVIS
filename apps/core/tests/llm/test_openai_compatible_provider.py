"""OpenAICompatibleProvider with a stub AsyncOpenAI client.

We don't go through the network — we replace the chat.completions.create
coroutine with a fake that returns the shape we expect, plus exercise the
reasoning extraction path that NIM/DeepSeek-R1 need.
"""

from __future__ import annotations

from typing import Any

import pytest

from jarvis_core.llm.base import ChatMessage, LLMProviderError
from jarvis_core.llm.openai_compatible_provider import OpenAICompatibleProvider


class _FakeMessage:
    def __init__(self, content: str, extra: dict[str, Any] | None = None) -> None:
        self.content = content
        # Mimic Pydantic's .model_extra slot for non-OpenAI fields.
        self.model_extra = extra or {}


class _FakeChoice:
    def __init__(self, content: str, extra: dict[str, Any] | None = None) -> None:
        self.message = _FakeMessage(content, extra)
        self.finish_reason = "stop"


class _FakeUsage:
    def __init__(self) -> None:
        self.prompt_tokens = 11
        self.completion_tokens = 22
        self.total_tokens = 33


class _FakeCompletion:
    def __init__(self, content: str, extra: dict[str, Any] | None = None) -> None:
        self.choices = [_FakeChoice(content, extra)]
        self.usage = _FakeUsage()
        self.model = "stub-model-v1"

    def model_dump(self) -> dict[str, Any]:
        return {"choices": [{"message": {"content": self.choices[0].message.content}}]}


class _FakeCompletions:
    def __init__(self, completion: _FakeCompletion) -> None:
        self._completion = completion
        self.last_kwargs: dict[str, Any] | None = None

    async def create(self, **kwargs: Any) -> _FakeCompletion:
        self.last_kwargs = kwargs
        return self._completion


class _FakeChat:
    def __init__(self, completions: _FakeCompletions) -> None:
        self.completions = completions


class _FakeModels:
    async def list(self) -> list[Any]:
        return []


class _FakeAsyncOpenAI:
    def __init__(self, completion: _FakeCompletion) -> None:
        self._completions = _FakeCompletions(completion)
        self.chat = _FakeChat(self._completions)
        self.models = _FakeModels()

    async def close(self) -> None:
        pass


async def test_chat_basic_content() -> None:
    fake = _FakeAsyncOpenAI(_FakeCompletion("respuesta"))
    p = OpenAICompatibleProvider(
        name="nim",
        base_url="https://example/v1",
        api_key="dummy",
        default_model="some-model",
        client=fake,  # type: ignore[arg-type]
    )
    resp = await p.chat([ChatMessage(role="user", content="hola")])
    assert resp.content == "respuesta"
    assert resp.provider == "nim"
    assert resp.model == "stub-model-v1"
    assert resp.usage.total_tokens == 33
    assert resp.reasoning is None
    await p.aclose()


async def test_chat_extracts_reasoning_content() -> None:
    fake = _FakeAsyncOpenAI(
        _FakeCompletion("final answer", extra={"reasoning_content": "thinking..."})
    )
    p = OpenAICompatibleProvider(
        name="nim",
        base_url="https://example/v1",
        api_key="k",
        default_model="m",
        client=fake,  # type: ignore[arg-type]
    )
    resp = await p.chat([ChatMessage(role="user", content="x")])
    assert resp.content == "final answer"
    assert resp.reasoning == "thinking..."
    await p.aclose()


async def test_chat_passes_extra_body_through() -> None:
    fake = _FakeAsyncOpenAI(_FakeCompletion("ok"))
    extra = {"chat_template_kwargs": {"thinking": True}}
    p = OpenAICompatibleProvider(
        name="nim",
        base_url="https://example/v1",
        api_key="k",
        default_model="m",
        extra_body=extra,
        client=fake,  # type: ignore[arg-type]
    )
    await p.chat(
        [ChatMessage(role="user", content="x")],
        max_tokens=128,
        temperature=0.7,
    )
    sent = fake._completions.last_kwargs
    assert sent is not None
    assert sent["extra_body"] == extra
    assert sent["max_tokens"] == 128
    assert sent["temperature"] == 0.7
    assert sent["stream"] is False
    await p.aclose()


def test_missing_api_key_raises_eagerly() -> None:
    with pytest.raises(LLMProviderError, match="no api_key"):
        OpenAICompatibleProvider(
            name="nim",
            base_url="https://example/v1",
            api_key="",
            default_model="m",
        )


async def test_health_ok_when_models_list_succeeds() -> None:
    fake = _FakeAsyncOpenAI(_FakeCompletion("x"))
    p = OpenAICompatibleProvider(
        name="nim",
        base_url="https://example/v1",
        api_key="k",
        default_model="m",
        client=fake,  # type: ignore[arg-type]
    )
    h = await p.health()
    assert h.ok is True
    await p.aclose()


async def test_opencode_session_is_stable_isolated_and_absent_from_message_body() -> None:
    import asyncio

    captured: list[dict[str, Any]] = []
    fake = _FakeAsyncOpenAI(_FakeCompletion("ok"))

    async def capture(**kwargs: Any) -> _FakeCompletion:
        captured.append(kwargs)
        await asyncio.sleep(0)
        return _FakeCompletion("ok")

    fake.chat.completions.create = capture  # type: ignore[method-assign]
    p = OpenAICompatibleProvider(
        name="tools",
        base_url="https://opencode.ai/zen/go/v1",
        api_key="dummy",
        default_model="stub",
        client=fake,  # type: ignore[arg-type]
    )
    await asyncio.gather(
        *[
            p.chat([ChatMessage("user", "synthetic", conversation_id=sid)])
            for sid in ["conversation-a", "conversation-b", "conversation-a"]
        ]
    )
    ids = [c["extra_headers"]["x-opencode-session"] for c in captured]
    assert ids[0] == ids[2]
    assert ids[0] != ids[1]
    assert "conversation-a" not in ids[0]
    assert all(c["extra_headers"]["User-Agent"] == "jarvis/0.1" for c in captured)
    assert all(c["messages"] == [{"role": "user", "content": "synthetic"}] for c in captured)


@pytest.mark.parametrize("url", ["https://example/v1", "https://opencode.ai.evil.test/v1"])
async def test_opencode_headers_do_not_leak_to_other_providers(url: str) -> None:
    fake = _FakeAsyncOpenAI(_FakeCompletion("ok"))
    p = OpenAICompatibleProvider(
        name="other",
        base_url=url,
        api_key="dummy",
        default_model="stub",
        client=fake,  # type: ignore[arg-type]
    )
    await p.chat([ChatMessage("user", "hello", conversation_id="a")])
    assert fake._completions.last_kwargs is not None
    assert "extra_headers" not in fake._completions.last_kwargs


async def test_opencode_stream_uses_same_session_as_chat() -> None:
    from collections.abc import AsyncIterator

    captured: list[dict[str, Any]] = []
    fake = _FakeAsyncOpenAI(_FakeCompletion("ok"))

    async def chunks() -> AsyncIterator[Any]:
        if False:
            yield None

    async def capture(**kwargs: Any) -> Any:
        captured.append(kwargs)
        return chunks() if kwargs["stream"] else _FakeCompletion("ok")

    fake.chat.completions.create = capture  # type: ignore[method-assign]
    p = OpenAICompatibleProvider(
        name="tools",
        base_url="https://opencode.ai/zen/go/v1",
        api_key="dummy",
        default_model="stub",
        client=fake,  # type: ignore[arg-type]
    )
    messages = [ChatMessage("user", "synthetic", conversation_id="stream-session")]
    await p.chat(messages)
    assert [part async for part in p.chat_stream(messages)] == []
    assert captured[0]["extra_headers"] == captured[1]["extra_headers"]
