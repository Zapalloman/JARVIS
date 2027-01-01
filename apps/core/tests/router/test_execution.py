"""The destination that actually executes must honor the full-context policy."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any, get_args

import pytest

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
    ToolCallRequest,
    Usage,
)
from jarvis_core.redact.redactor import Redactor
from jarvis_core.router.classifier import Classification, Sensitivity
from jarvis_core.router.policy import PolicyError, ProviderMeta, RoutingMatrix
from jarvis_core.router.router import ConsentRequiredError, Router, RouterError


class FixedClassifier:
    async def classify(self, text: str) -> Classification:
        return Classification("standard", "technical-public", "test", needs_action_tool=True)


class RecordingProvider(LLMProvider):
    def __init__(self, name: str, *, fail: bool = False) -> None:
        super().__init__(name=name, default_model="test")
        self.calls: list[list[ChatMessage]] = []
        self.fail = fail

    async def chat(self, messages: list[ChatMessage], **kwargs: Any) -> ChatResponse:
        self.calls.append(messages)
        if self.fail:
            raise LLMProviderError("offline")
        return ChatResponse(messages[-1].content, "test", self.name)

    async def health(self) -> ProviderHealth:
        return ProviderHealth(True)

    async def aclose(self) -> None:
        pass


def runtime(
    *,
    strict: bool = True,
    cloud_retention: bool = True,
    chat_chain: tuple[str, ...] = ("local", "cloud"),
) -> tuple[Router, dict[str, RecordingProvider]]:
    providers = {name: RecordingProvider(name) for name in ("local", "cloud", "backup")}
    matrix = RoutingMatrix(
        rules={("standard", s): chat_chain for s in get_args(Sensitivity)},
        providers={
            "local": ProviderMeta("local", is_local=True),
            "cloud": ProviderMeta("cloud", zero_retention=cloud_retention),
            "backup": ProviderMeta("backup", is_local=True),
        },
        classifier_provider="rule_based",
        tools_chain=("cloud", "backup"),
    )
    return Router(
        get_provider=providers.__getitem__,
        classifier=FixedClassifier(),
        matrix=matrix,
        strict_local_for_personal=strict,
    ), providers


async def test_private_context_tools_and_override_never_call_cloud() -> None:
    router, providers = runtime()
    messages = [
        ChatMessage("user", "Saved preference data", sensitivity="personal-sensitive"),
        ChatMessage("user", "Do it"),
    ]
    decision, _ = await router.classify_and_route(messages)
    assert decision.classification.sensitivity == "personal-sensitive"
    assert decision.tools_primary is not None
    assert decision.tools_primary.provider_name == "backup"
    await router.execution_provider(decision, tools=True).chat(messages, tools=[])
    assert not providers["cloud"].calls
    with pytest.raises(PolicyError):
        await router.execution_provider(decision, preferred="cloud").chat(messages)
    assert not providers["cloud"].calls


async def test_consent_checked_for_actual_tool_destination_and_only_attempted_fallback() -> None:
    router, providers = runtime(strict=False)
    messages = [ChatMessage("user", "Preference data", sensitivity="personal-sensitive")]
    decision, _ = await router.classify_and_route(messages)
    # Local primary must not ask consent just because cloud exists as a fallback.
    await router.execution_provider(decision).chat(messages)
    assert len(providers["local"].calls) == 1
    with pytest.raises(ConsentRequiredError) as error:
        await router.execution_provider(decision, tools=True).chat(messages)
    assert error.value.decision.primary.provider_name == "cloud"
    assert not providers["cloud"].calls
    providers["local"].fail = True
    with pytest.raises(RouterError, match="all providers failed"):
        await router.execution_provider(decision).chat(messages)
    assert not providers["cloud"].calls


async def test_retention_policy_and_new_private_tool_result() -> None:
    router, providers = runtime(strict=False, cloud_retention=False)
    messages = [ChatMessage("user", "public question")]
    decision, _ = await router.classify_and_route(messages)
    boundary = router.execution_provider(decision, tools=True, consent_granted=True)
    await boundary.chat(messages)
    assert len(providers["cloud"].calls) == 1
    messages.append(
        ChatMessage(
            "tool", "Private observation", tool_call_id="effect-1", sensitivity="personal-sensitive"
        )
    )
    await boundary.chat(messages)
    assert len(providers["cloud"].calls) == 1
    assert providers["backup"].calls[-1][-1].tool_call_id == "effect-1"


async def test_new_private_observation_does_not_trigger_a_whole_turn_consent_retry() -> None:
    router, providers = runtime(strict=False)
    messages = [ChatMessage("user", "public question")]
    decision, _ = await router.classify_and_route(messages)
    boundary = router.execution_provider(decision, tools=True)
    await boundary.chat(messages)
    assert len(providers["cloud"].calls) == 1
    # The model has already issued an action. Its observation reveals personal
    # context. Keep the result and continue locally, without a retryable consent
    # exception that would make the UI rerun the original action.
    completed = ChatMessage(
        "tool", "Private observation", tool_call_id="effect-1", sensitivity="personal-sensitive"
    )
    response = await boundary.chat([*messages, completed])
    assert response.provider == "backup"
    assert providers["backup"].calls[-1][-1] == completed
    assert len(providers["cloud"].calls) == 1


async def test_streaming_history_redaction_and_fallback_preserve_tool_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("jarvis_core.redact.detector.detect_ner", lambda *args, **kwargs: [])
    router, providers = runtime(strict=False, chat_chain=("cloud", "local"))
    messages = [
        ChatMessage("user", "first@example.test"),
        ChatMessage("user", "second@example.test"),
    ]
    decision, _ = await router.classify_and_route(messages, consent_granted=True)
    result = "".join(
        [
            chunk
            async for chunk in router.execution_provider(
                decision, consent_granted=True
            ).chat_stream(messages)
        ]
    )
    assert result == "second@example.test"
    outbound = providers["cloud"].calls[-1]
    assert "first@example.test" not in repr(outbound)
    assert outbound[0].content != outbound[1].content
    # A failed inference after a completed effect passes the existing result to
    # the fallback, rather than restarting the tool runner and repeating the effect.
    providers["cloud"].fail = True
    completed = ChatMessage("tool", "already-written", tool_call_id="effect-1")
    response = await router.execution_provider(decision, consent_granted=True).chat(
        [*messages, completed]
    )
    assert response.provider == "local"
    assert providers["local"].calls[-1][-1] == completed


def test_redaction_stable_across_history_arguments_and_reasoning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("jarvis_core.redact.detector.detect_ner", lambda *args, **kwargs: [])
    redactor = Redactor()
    messages = [
        ChatMessage("user", "first@example.test"),
        ChatMessage(
            "assistant",
            "second@example.test",
            reasoning_content="first@example.test",
            tool_calls=[ToolCallRequest("id-1", "send", json.dumps({"to": "second@example.test"}))],
        ),
        ChatMessage("tool", "first@example.test", tool_call_id="id-1"),
    ]
    safe, reverse = redactor.redact_messages(messages)
    assert safe[0].content != safe[1].content
    assert safe[1].reasoning_content == safe[0].content == safe[2].content
    assert safe[2].tool_call_id == "id-1"
    assert safe[1].tool_calls is not None
    assert json.loads(safe[1].tool_calls[0].arguments)["to"] == safe[1].content
    response = ChatResponse(safe[1].content, "test", "cloud", tool_calls=safe[1].tool_calls)
    restored = redactor.reverse_response(response, reverse)
    assert restored.content == "second@example.test"
    assert json.loads(restored.tool_calls[0].arguments)["to"] == "second@example.test"
    assert messages[1].content == "second@example.test"  # Input is immutable.


@pytest.mark.parametrize("partial", [False, True])
async def test_native_stream_only_falls_back_before_output(partial: bool) -> None:
    router, providers = runtime(chat_chain=("cloud", "local"))

    async def broken_stream(
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        usage_sink: list[Usage] | None = None,
    ) -> AsyncGenerator[str, None]:
        if partial:
            yield "already displayed"
        raise LLMProviderError("connection lost")

    providers["cloud"].chat_stream = broken_stream  # type: ignore[method-assign]
    messages = [ChatMessage("user", "public question")]
    decision, _ = await router.classify_and_route(messages)
    output = []
    stream = router.execution_provider(decision).chat_stream(messages)

    async def consume() -> None:
        async for chunk in stream:
            output.append(chunk)

    if partial:
        with pytest.raises(LLMProviderError, match="connection lost"):
            await consume()
        assert output == ["already displayed"]
        assert not providers["local"].calls
    else:
        output = [chunk async for chunk in stream]
        assert output == ["public question"]
        assert len(providers["local"].calls) == 1


def test_placeholder_restorer_holds_split_placeholders() -> None:
    from jarvis_core.router.execution import PlaceholderRestorer

    restorer = PlaceholderRestorer(Redactor(), {"[EMAIL_1]": "ana@example.test"})
    out = [restorer.feed(c) for c in ("Escríbale a [EM", "AIL_", "1] hoy. [nota] y [", "x")]
    out.append(restorer.flush())
    assert out == ["Escríbale a ", "", "ana@example.test hoy. [nota] y ", "[x", ""]
    assert "".join(out) == "Escríbale a ana@example.test hoy. [nota] y [x"


async def test_redacted_stream_is_not_buffered_into_one_chunk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("jarvis_core.redact.detector.detect_ner", lambda *args, **kwargs: [])
    router, providers = runtime(strict=False, chat_chain=("cloud", "local"))

    async def chunked(
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        usage_sink: list[Usage] | None = None,
    ) -> AsyncGenerator[str, None]:
        placeholder = messages[-1].content
        assert "@" not in placeholder
        for part in ("Hola, ", "su correo es ", placeholder[:3], placeholder[3:], "."):
            yield part

    providers["cloud"].chat_stream = chunked  # type: ignore[method-assign]
    messages = [ChatMessage("user", "ana@example.test")]
    decision, _ = await router.classify_and_route(messages, consent_granted=True)
    chunks = [
        c
        async for c in router.execution_provider(decision, consent_granted=True).chat_stream(
            messages
        )
    ]
    assert len(chunks) > 1
    assert "".join(chunks) == "Hola, su correo es ana@example.test."
