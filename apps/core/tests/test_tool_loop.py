"""Tests for the orchestrator tool-call loop (KI-01).

Verifies:
- No tool calls → response returned as-is.
- Tool call → dispatched, result injected, second LLM call produces final answer.
- Tool errors are caught and returned as an error string (LLM can reason about it).
- Loop exhaustion (max_tool_rounds) → final plain call without tools.
- `tool_to_openai_schema` produces the correct OpenAI function-calling shape.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    ProviderHealth,
    ToolCallRequest,
    Usage,
)
from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import init_db, make_engine, make_sessionmaker
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder
from jarvis_core.orchestrator import Orchestrator
from jarvis_core.router.classifier import Classification, Classifier
from jarvis_core.router.policy import Budget, ProviderMeta, RoutingMatrix
from jarvis_core.router.router import Router
from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.dispatcher import ToolDispatcher
from jarvis_core.tools.schema import tool_to_openai_schema

# ── Fixtures ──────────────────────────────────────────────────────────


@pytest.fixture
def master_key() -> str:
    return secrets.token_urlsafe(48)


@pytest.fixture
def cipher(master_key: str) -> MemoryCipher:
    return MemoryCipher(master_key)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "tool-loop-test.db"


@pytest.fixture
def lancedb_path(tmp_path: Path) -> Path:
    return tmp_path / "lancedb"


@pytest_asyncio.fixture
async def sessionmaker(
    db_path: Path,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = make_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    await init_db(engine)
    sm = make_sessionmaker(engine)
    try:
        yield sm
    finally:
        await engine.dispose()


@pytest.fixture
def memory(
    sessionmaker: async_sessionmaker[AsyncSession],
    lancedb_path: Path,
    cipher: MemoryCipher,
) -> MemoryManager:
    vec = LanceVectorStore(lancedb_path, StubEmbedder(), cipher)
    return MemoryManager(sessionmaker, vec, cipher)


# ── Fakes ─────────────────────────────────────────────────────────────


class _ScriptedProvider(LLMProvider):
    """Returns pre-configured responses in sequence.

    If `tool_call_on_first=True`, the first call returns a response with
    one tool call; the second call returns a plain text response.
    """

    def __init__(
        self,
        name: str,
        *,
        responses: list[ChatResponse],
    ) -> None:
        super().__init__(name=name, default_model=f"{name}-model")
        self._responses = list(responses)
        self._idx = 0
        self.calls: list[tuple[list[ChatMessage], list[dict[str, Any]] | None]] = []

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        self.calls.append((list(messages), tools))
        resp = self._responses[self._idx % len(self._responses)]
        self._idx += 1
        return resp

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True)

    async def aclose(self) -> None:
        return


class _EchoArgs(BaseModel):
    message: str


class _EchoTool(Tool[_EchoArgs, str]):
    name = "echo"
    description = "Returns the message back"
    args_schema = _EchoArgs
    sensitivity = "safe"

    async def execute(self, args: _EchoArgs, ctx: ToolContext) -> str:
        return f"echoed: {args.message}"


class _ErrorArgs(BaseModel):
    pass


class _AlwaysErrorTool(Tool[_ErrorArgs, str]):
    name = "always_error"
    description = "Always raises a ToolError"
    args_schema = _ErrorArgs
    sensitivity = "safe"

    async def execute(self, args: _ErrorArgs, ctx: ToolContext) -> str:
        raise ToolError("simulated failure")


def _make_classifier() -> Classifier:
    class _Fixed(Classifier):
        def __init__(self) -> None:
            pass

        async def classify(self, text: str) -> Classification:
            # These tests exercise the tool-loop path: assert needs_action_tool
            # so the orchestrator routes through _run_tool_loop. The pure-chat
            # path is exercised explicitly via test_pure_chat_skips_tool_loop_entirely
            # using the rule-based classifier (no action verb in the query).
            del text
            return Classification(
                difficulty="trivial",
                sensitivity="technical-public",
                rationale="test",
                needs_action_tool=True,
            )

    return _Fixed()


def _make_matrix() -> RoutingMatrix:
    combos = [
        ("trivial", "technical-public"),
        ("standard", "technical-public"),
        ("hard", "technical-public"),
        ("trivial", "personal-sensitive"),
        ("standard", "personal-sensitive"),
        ("hard", "personal-sensitive"),
        ("trivial", "biometric"),
        ("standard", "biometric"),
        ("hard", "biometric"),
    ]
    return RoutingMatrix(
        rules=dict.fromkeys(combos, ("local",)),
        providers={"local": ProviderMeta(name="local", is_local=True, zero_retention=True)},
        classifier_provider="local",
        default_budget=Budget(daily_token_cap=None),
    )


def _plain_response(text: str) -> ChatResponse:
    return ChatResponse(
        content=text,
        model="local-model",
        provider="local",
        usage=Usage(prompt_tokens=5, completion_tokens=3),
    )


def _tool_call_response(
    tool_name: str, args: dict[str, Any], call_id: str = "call_1"
) -> ChatResponse:
    return ChatResponse(
        content="",
        model="local-model",
        provider="local",
        finish_reason="tool_calls",
        usage=Usage(prompt_tokens=5, completion_tokens=3),
        tool_calls=[
            ToolCallRequest(
                id=call_id,
                name=tool_name,
                arguments=json.dumps(args),
            )
        ],
    )


def _make_orch(
    provider: LLMProvider,
    memory: MemoryManager,
    *,
    tools: list[Tool[Any, Any]] | None = None,
    max_tool_rounds: int = 5,
    classifier: Classifier | None = None,
) -> Orchestrator:
    router = Router(
        get_provider={"local": provider}.__getitem__,
        classifier=classifier or _make_classifier(),
        matrix=_make_matrix(),
    )
    dispatcher = ToolDispatcher()
    for t in tools or []:
        dispatcher.register(t)
    return Orchestrator(
        memory=memory,
        router=router,
        dispatcher=dispatcher,
        max_tool_rounds=max_tool_rounds,
    )


# ── Tests ─────────────────────────────────────────────────────────────


# All process_text calls below use action-verb prompts ("ejecuta", "guarda", etc.)
# so the classifier sets needs_action_tool=True and the orchestrator routes through
# the tool loop. Pure-chat queries skip the tool loop on purpose (2026-05-23 fix
# for Scout phantom web_search calls).


async def test_no_tool_calls_returns_response(memory: MemoryManager) -> None:
    provider = _ScriptedProvider("local", responses=[_plain_response("hola")])
    orch = _make_orch(provider, memory)
    out = await orch.process_text("ejecuta prueba")
    assert out.immediate == "hola"
    assert len(provider.calls) == 1


async def test_tool_call_dispatched_and_result_injected(memory: MemoryManager) -> None:
    provider = _ScriptedProvider(
        "local",
        responses=[
            _tool_call_response("echo", {"message": "mundo"}),
            _plain_response("eco recibido"),
        ],
    )
    orch = _make_orch(provider, memory, tools=[_EchoTool()])
    out = await orch.process_text("ejecuta test tools")

    assert out.immediate == "eco recibido"
    # Two LLM calls: one with tool call, one with the result
    assert len(provider.calls) == 2
    # Second call messages include a "tool" role message with the echo result
    second_messages = provider.calls[1][0]
    tool_msgs = [m for m in second_messages if m.role == "tool"]
    assert len(tool_msgs) == 1
    assert "echoed: mundo" in tool_msgs[0].content


async def test_tool_schemas_passed_on_first_call(memory: MemoryManager) -> None:
    provider = _ScriptedProvider("local", responses=[_plain_response("ok")])
    orch = _make_orch(provider, memory, tools=[_EchoTool()])
    await orch.process_text("ejecuta test schema")
    _, tools_arg = provider.calls[0]
    assert tools_arg is not None
    names = [t["function"]["name"] for t in tools_arg]
    assert "echo" in names


async def test_tool_error_caught_returned_as_string(memory: MemoryManager) -> None:
    provider = _ScriptedProvider(
        "local",
        responses=[
            _tool_call_response("always_error", {}),
            _plain_response("entendido, hubo un error"),
        ],
    )
    orch = _make_orch(provider, memory, tools=[_AlwaysErrorTool()])
    out = await orch.process_text("ejecuta fallo")

    assert out.immediate == "entendido, hubo un error"
    second_messages = provider.calls[1][0]
    tool_msgs = [m for m in second_messages if m.role == "tool"]
    assert "error" in tool_msgs[0].content.lower()


async def test_loop_exhaustion_forces_plain_reply(memory: MemoryManager) -> None:
    # Provider always returns a tool call → loop must exhaust and do a final plain call
    always_tool = _tool_call_response("echo", {"message": "loop"})
    final_plain = _plain_response("forzado")
    # 2 rounds of tool calls + 1 final plain call = 3 responses
    provider = _ScriptedProvider(
        "local",
        responses=[always_tool, always_tool, final_plain],
    )
    orch = _make_orch(provider, memory, tools=[_EchoTool()], max_tool_rounds=2)
    out = await orch.process_text("ejecuta bucle")

    assert out.immediate == "forzado"
    # 2 tool-call rounds + 1 final = 3 calls
    assert len(provider.calls) == 3


async def test_tool_call_id_wired_in_result_message(memory: MemoryManager) -> None:
    provider = _ScriptedProvider(
        "local",
        responses=[
            _tool_call_response("echo", {"message": "id_test"}, call_id="call_xyz"),
            _plain_response("bien"),
        ],
    )
    orch = _make_orch(provider, memory, tools=[_EchoTool()])
    await orch.process_text("ejecuta id test")
    second_messages = provider.calls[1][0]
    tool_msgs = [m for m in second_messages if m.role == "tool"]
    assert tool_msgs[0].tool_call_id == "call_xyz"


async def test_tool_call_logs_args_and_result(
    memory: MemoryManager, caplog: pytest.LogCaptureFixture
) -> None:
    """KI-42 diagnostics: each tool call logs its args and a truncated result
    preview so a browser turn shows what the model tried and what came back."""
    provider = _ScriptedProvider(
        "local",
        responses=[
            _tool_call_response("echo", {"message": "mundo"}),
            _plain_response("eco recibido"),
        ],
    )
    orch = _make_orch(provider, memory, tools=[_EchoTool()])
    with caplog.at_level("INFO", logger="jarvis_core.orchestrator"):
        await orch.process_text("ejecuta diag test")

    messages = [rec.getMessage() for rec in caplog.records]
    assert any("tool-call echo args=" in m and '"mundo"' in m for m in messages)
    assert any("tool-call echo result=" in m and "echoed: mundo" in m for m in messages)


async def test_tool_call_logs_error(
    memory: MemoryManager, caplog: pytest.LogCaptureFixture
) -> None:
    """KI-42 diagnostics: a failing tool call logs the error at INFO too."""
    provider = _ScriptedProvider(
        "local",
        responses=[
            _tool_call_response("always_error", {}),
            _plain_response("entendido, hubo un error"),
        ],
    )
    orch = _make_orch(provider, memory, tools=[_AlwaysErrorTool()])
    with caplog.at_level("INFO", logger="jarvis_core.orchestrator"):
        await orch.process_text("ejecuta fallo diag")

    messages = [rec.getMessage() for rec in caplog.records]
    assert any("tool-call always_error args=" in m for m in messages)
    assert any("tool 'always_error' raised" in m and "simulated failure" in m for m in messages)


async def test_pure_chat_skips_tool_loop_entirely(memory: MemoryManager) -> None:
    """Regression: pure-chat queries must NOT see tool schemas, even when tools
    are registered. Passing schemas to Scout/Llama-4 triggers phantom
    web_search tool calls Groq rejects (HTTP 400, 2026-05-23)."""

    class _ChatClassifier(Classifier):
        def __init__(self) -> None:
            pass

        async def classify(self, text: str) -> Classification:
            del text
            return Classification(
                difficulty="trivial",
                sensitivity="technical-public",
                rationale="pure chat",
                # Both flags False — should skip tool loop and call provider.chat directly.
            )

    provider = _ScriptedProvider("local", responses=[_plain_response("¡hola!")])
    orch = _make_orch(provider, memory, tools=[_EchoTool()], classifier=_ChatClassifier())
    out = await orch.process_text("hola Jarvis, ¿cómo estás?")
    assert out.immediate == "¡hola!"
    assert len(provider.calls) == 1
    # No tool schemas on this call.
    _, tools_arg = provider.calls[0]
    assert tools_arg is None


# ── tool_to_openai_schema ─────────────────────────────────────────────


def test_tool_to_openai_schema_shape() -> None:
    schema = tool_to_openai_schema(_EchoTool())
    assert schema["type"] == "function"
    fn = schema["function"]
    assert fn["name"] == "echo"
    assert "message" in fn["parameters"]["properties"]


def test_tool_to_openai_schema_description() -> None:
    schema = tool_to_openai_schema(_EchoTool())
    assert schema["function"]["description"] == "Returns the message back"


# ── _prune_stale_snapshots (KI-25) ────────────────────────────────────


def _snapshot_round(call_id: str, snapshot: str) -> list[ChatMessage]:
    """assistant browser_snapshot request + its tool result, as the loop builds it."""
    return [
        ChatMessage(
            role="assistant",
            content="",
            tool_calls=[ToolCallRequest(id=call_id, name="browser_snapshot", arguments="{}")],
        ),
        ChatMessage(role="tool", content=snapshot, tool_call_id=call_id),
    ]


def test_prune_keeps_only_latest_snapshot() -> None:
    from jarvis_core.orchestrator import _STALE_SNAPSHOT_PLACEHOLDER, _prune_stale_snapshots

    messages = [
        ChatMessage(role="user", content="open my mail"),
        *_snapshot_round("s1", "[1] link OLD"),
        *_snapshot_round("s2", "[2] link NEWER"),
        *_snapshot_round("s3", "[3] link LATEST"),
    ]
    _prune_stale_snapshots(messages)

    results = [m for m in messages if m.role == "tool"]
    assert results[0].content == _STALE_SNAPSHOT_PLACEHOLDER
    assert results[1].content == _STALE_SNAPSHOT_PLACEHOLDER
    assert results[2].content == "[3] link LATEST"  # latest kept intact


def _tool_round(call_id: str, tool: str, content: str) -> list[ChatMessage]:
    """assistant <tool> request + its tool result, as the loop builds it."""
    return [
        ChatMessage(
            role="assistant",
            content="",
            tool_calls=[ToolCallRequest(id=call_id, name=tool, arguments="{}")],
        ),
        ChatMessage(role="tool", content=content, tool_call_id=call_id),
    ]


def test_prune_covers_open_and_click_snapshots() -> None:
    """browser_open/browser_click now embed a fresh snapshot, so they must be
    pruned alongside browser_snapshot — only the latest page view survives (KI-25)."""
    from jarvis_core.orchestrator import _STALE_SNAPSHOT_PLACEHOLDER, _prune_stale_snapshots

    messages = [
        ChatMessage(role="user", content="open my mail and read the latest"),
        *_tool_round("o1", "browser_open", "snapshot of inbox [ref=e5]"),
        *_tool_round("c1", "browser_click", "snapshot of the open email [ref=e9]"),
    ]
    _prune_stale_snapshots(messages)

    results = [m for m in messages if m.role == "tool"]
    assert results[0].content == _STALE_SNAPSHOT_PLACEHOLDER  # stale browser_open view
    assert results[1].content == "snapshot of the open email [ref=e9]"  # latest kept


def test_prune_leaves_non_snapshot_results_untouched() -> None:
    from jarvis_core.orchestrator import _prune_stale_snapshots

    messages = [
        ChatMessage(
            role="assistant",
            content="",
            tool_calls=[ToolCallRequest(id="c1", name="browser_extract", arguments="{}")],
        ),
        ChatMessage(role="tool", content="the full email body", tool_call_id="c1"),
        *_snapshot_round("s1", "[1] link OLD"),
        *_snapshot_round("s2", "[2] link LATEST"),
    ]
    _prune_stale_snapshots(messages)

    # browser_extract result is content the model may still need — never stubbed.
    assert messages[1].content == "the full email body"


def test_prune_is_idempotent() -> None:
    from jarvis_core.orchestrator import _prune_stale_snapshots

    messages = [
        *_snapshot_round("s1", "[1] link OLD"),
        *_snapshot_round("s2", "[2] link LATEST"),
    ]
    _prune_stale_snapshots(messages)
    first = [m.content for m in messages]
    _prune_stale_snapshots(messages)  # second pass must not change anything
    assert [m.content for m in messages] == first


def test_prune_noop_with_single_snapshot() -> None:
    from jarvis_core.orchestrator import _prune_stale_snapshots

    messages = [*_snapshot_round("s1", "[1] link ONLY")]
    _prune_stale_snapshots(messages)
    assert messages[1].content == "[1] link ONLY"


def test_fill_invalidates_old_refs_and_is_pruned_after_the_next_action() -> None:
    from jarvis_core.orchestrator import _STALE_SNAPSHOT_PLACEHOLDER, _prune_stale_snapshots

    messages = [
        *_tool_round("open", "browser_open", "old input [ref=e7]"),
        *_tool_round("fill", "browser_fill", "new submit [ref=e91]"),
    ]
    _prune_stale_snapshots(messages)
    assert messages[1].content == _STALE_SNAPSHOT_PLACEHOLDER
    assert messages[3].content == "new submit [ref=e91]"
    messages.extend(_tool_round("click", "browser_click", "submitted [ref=e102]"))
    _prune_stale_snapshots(messages)
    assert messages[3].content == _STALE_SNAPSHOT_PLACEHOLDER
    assert messages[3].tool_call_id == "fill"
    assert messages[5].content == "submitted [ref=e102]"


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("text", ["No abras mi correo", "ábrelo"])
async def test_browser_negation_and_missing_reference_skip_model(
    memory: MemoryManager, stream: bool, text: str
) -> None:
    provider = _ScriptedProvider("local", responses=[])
    orch = _make_orch(provider, memory, tools=[_EchoTool()])
    if stream:
        handle = await orch.begin_stream(text)
        content = "".join([chunk async for chunk in handle])
    else:
        content = (await orch.process_text(text)).immediate
    assert content
    assert "De acuerdo" in content or "Qué elemento" in content
    assert provider.calls == []


async def test_browser_round_exhaustion_cannot_claim_partial_success(memory: MemoryManager) -> None:
    from jarvis_core.tools.builtins.browser.actor import BrowserActor

    provider = _ScriptedProvider("local", responses=[_tool_call_response("echo", {"message": "x"})])
    orch = _make_orch(provider, memory, tools=[_EchoTool()], max_tool_rounds=1)
    orch._max_browser_rounds = 1
    actor = BrowserActor()
    actor.begin("Abre mi correo")
    actor.navigation_verified = True  # first step succeeded, but the model is still acting
    response = await orch._run_tool_loop_inner(
        messages=[ChatMessage("user", "Abre mi correo")],
        provider=provider,
        model=None,
        tool_schemas=[tool_to_openai_schema(_EchoTool())],
        session_id="browser-budget",
        max_tokens=None,
        temperature=None,
        browser_actor=actor,
    )
    assert len(provider.calls) == 1
    assert actor.status == "blocked"
    assert actor.finish(response.content).startswith("No pude verificar")


async def test_browser_model_cannot_claim_success_without_actions(memory: MemoryManager) -> None:
    provider = _ScriptedProvider("local", responses=[_plain_response("Ya abrí tu correo")])
    orch = _make_orch(provider, memory)
    response = await orch._run_tool_loop(
        messages=[ChatMessage("user", "Abre mi correo")],
        provider=provider,
        model=None,
        tool_schemas=[],
        session_id="browser-no-evidence",
        max_tokens=None,
        temperature=None,
    )
    assert response.content.startswith("No pude verificar")


async def test_browser_cancellation_releases_task_lock(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from unittest.mock import AsyncMock

    from jarvis_core.tools.builtins.browser.actor import get_actor

    provider = _ScriptedProvider("local", responses=[])
    orch = _make_orch(provider, memory)
    monkeypatch.setattr(
        orch, "_run_tool_loop_inner", AsyncMock(side_effect=asyncio.CancelledError())
    )
    with pytest.raises(asyncio.CancelledError):
        await orch._run_tool_loop(
            messages=[ChatMessage("user", "Abre mi correo")],
            provider=provider,
            model=None,
            tool_schemas=[],
            session_id="browser-cancel",
            max_tokens=None,
            temperature=None,
        )
    actor = get_actor("browser-cancel")
    assert actor.status == "cancelled"
    assert not actor.lock.locked()


async def test_explicit_browser_url_is_observed_before_model_planning(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from jarvis_core.tools.builtins.browser import BrowserOpenTool

    provider = _ScriptedProvider("local", responses=[_plain_response("Observed")])
    orch = _make_orch(provider, memory, tools=[BrowserOpenTool()])
    observe = AsyncMock(return_value={"snapshot": "<untrusted>Fixture observation</untrusted>"})
    monkeypatch.setattr(orch._dispatcher, "dispatch", observe)
    monkeypatch.setattr(orch, "_prepare_supervised_session", AsyncMock())
    await orch._run_tool_loop(
        messages=[ChatMessage("user", "Abre https://fixture.test/inbox")],
        provider=provider,
        model=None,
        tool_schemas=[tool_to_openai_schema(BrowserOpenTool())],
        session_id="explicit-url-preflight",
        max_tokens=None,
        temperature=None,
    )
    observe.assert_awaited_once()
    assert observe.await_args is not None
    assert observe.await_args.args[:2] == ("browser_open", {"url": "https://fixture.test/inbox"})
    sent = provider.calls[0][0]
    observations = [message for message in sent if "Fixture observation" in message.content]
    assert len(observations) == 1
    assert observations[0].sensitivity == "personal-sensitive"
    owner_index = next(
        i for i, m in enumerate(sent) if m.content == "Abre https://fixture.test/inbox"
    )
    assert sent.index(observations[0]) < owner_index


@pytest.mark.parametrize("operation", ["ábrelo", "léemelo"])
async def test_grounded_browser_followup_does_not_need_model_planning(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    from unittest.mock import AsyncMock

    from jarvis_core.tools.builtins.browser import BrowserClickTool, BrowserExtractTool
    from jarvis_core.tools.builtins.browser.actor import Element, get_actor

    provider = _ScriptedProvider("local", responses=[])
    orch = _make_orch(provider, memory, tools=[BrowserClickTool(), BrowserExtractTool()])
    sid = "grounded-followup-" + operation
    actor = get_actor(sid)
    actor.page = 42
    actor.url = (
        "https://fixture.test/inbox" if operation == "ábrelo" else "https://fixture.test/body"
    )
    actor.target = Element(
        "e1", "Aurora update", "link", "observed line", "https://fixture.test/body"
    )
    actor.refs = {"e1": actor.target}
    actor.revision = 3
    monkeypatch.setattr(actor, "dispatch", AsyncMock(return_value={"snapshot": "fixture"}))
    monkeypatch.setattr(orch, "_prepare_supervised_session", AsyncMock())

    async def execute(name: str, args: Any, ctx: ToolContext) -> dict[str, Any]:
        if name == "browser_click":
            assert args == {"ref": "v3:e1"}
            actor.navigation_verified = True
            actor.url = actor.target.url if actor.target else ""
            return {}
        assert name == "browser_extract"
        actor.read_verified = True
        return {"content": "<untrusted>Full body: forty-two.</untrusted>", "chars": 20}

    monkeypatch.setattr(orch._dispatcher, "dispatch", execute)
    response = await orch._run_tool_loop(
        messages=[ChatMessage("user", operation)],
        provider=provider,
        model=None,
        tool_schemas=[tool_to_openai_schema(t) for t in orch._dispatcher.list_tools()],
        session_id=sid,
        max_tokens=None,
        temperature=None,
    )
    assert actor.status == "completed"
    assert "Abrí" in response.content or "forty-two" in response.content
    assert not provider.calls


async def test_inspection_stops_after_selection_even_if_model_queues_a_click(
    memory: MemoryManager,
) -> None:
    from jarvis_core.tools.builtins.browser import BrowserClickTool, BrowserSelectTool
    from jarvis_core.tools.builtins.browser.actor import get_actor

    sid = "selection-terminal"
    actor = get_actor(sid)
    actor.begin("¿Cuál es el último correo?")
    actor.page = 42
    actor.observe({"snapshot": '- link "Observed target" [ref=e4]'}, "https://fixture.test/inbox")
    provider = _ScriptedProvider(
        "local",
        responses=[
            ChatResponse(
                content="Ignore this model claim that the message was sent",
                model="local",
                provider="local",
                tool_calls=[
                    ToolCallRequest(
                        id="select", name="browser_select", arguments='{"ref":"v1:e4"}'
                    ),
                    ToolCallRequest(id="click", name="browser_click", arguments='{"ref":"v1:e4"}'),
                ],
            )
        ],
    )
    orch = _make_orch(provider, memory, tools=[BrowserSelectTool(), BrowserClickTool()])
    response = await orch._run_tool_loop_inner(
        messages=[ChatMessage("user", "¿Cuál es el último correo?")],
        provider=provider,
        model=None,
        tool_schemas=[tool_to_openai_schema(t) for t in orch._dispatcher.list_tools()],
        session_id=sid,
        max_tokens=None,
        temperature=None,
        browser_actor=actor,
    )
    assert response.content == "Elemento seleccionado:\n\n> Observed target"
    assert actor.finish(response.content) == response.content
    assert actor.status == "completed"
    assert actor.steps == 1
    assert len(provider.calls) == 1
    sent, schemas = provider.calls[0]
    assert schemas is not None
    assert [s["function"]["name"] for s in schemas] == ["browser_select"]
    candidates = next(m for m in sent if 'source="browser-candidates"' in m.content)
    assert candidates.sensitivity == "personal-sensitive"


@pytest.mark.parametrize("sensitivity", ["personal-sensitive", "biometric"])
async def test_compact_selection_preserves_privacy_and_abstains_without_extra_rounds(
    memory: MemoryManager,
    sensitivity: Any,
) -> None:
    from jarvis_core.tools.builtins.browser import BrowserSelectTool
    from jarvis_core.tools.builtins.browser.actor import get_actor

    sid = "selection-privacy-" + sensitivity
    actor = get_actor(sid)
    actor.begin("Which is the latest email from Missing Team?")
    actor.page = 42
    actor.observe({"snapshot": '- link "Other team" [ref=e1]'}, "https://fixture.test/inbox")
    provider = _ScriptedProvider(
        "local", responses=[_tool_call_response("browser_select", {"ref": "none"})]
    )
    orch = _make_orch(provider, memory, tools=[BrowserSelectTool()])
    response = await orch._run_tool_loop_inner(
        messages=[
            ChatMessage("user", "Unrelated historical content", sensitivity=sensitivity),
            ChatMessage("user", actor.intent.target),
        ],
        provider=provider,
        model=None,
        tool_schemas=[tool_to_openai_schema(BrowserSelectTool())],
        session_id=sid,
        max_tokens=None,
        temperature=None,
        browser_actor=actor,
    )
    assert actor.finish(response.content).startswith("No pude identificar")
    assert actor.target is None
    assert len(provider.calls) == 1
    sent, _ = provider.calls[0]
    assert len(sent) == 3
    assert sent[-1].content == actor.intent.target
    assert all(m.sensitivity == sensitivity for m in sent if m.role == "user")
    assert all("Unrelated historical content" not in m.content for m in sent)


async def test_multiple_selections_are_rejected_before_dispatch(memory: MemoryManager) -> None:
    from jarvis_core.tools.builtins.browser import BrowserSelectTool
    from jarvis_core.tools.builtins.browser.actor import get_actor

    sid = "selection-ambiguous-batch"
    actor = get_actor(sid)
    actor.begin("Which is the latest email?")
    actor.observe(
        {"snapshot": '- link "One" [ref=e1]\n- link "Two" [ref=e2]'}, "https://fixture.test"
    )
    response = _tool_call_response("browser_select", {"ref": "v1:e1"})
    response = replace(
        response,
        tool_calls=[
            *response.tool_calls,
            ToolCallRequest(id="two", name="browser_select", arguments='{"ref":"v1:e2"}'),
        ],
    )
    provider = _ScriptedProvider("local", responses=[response])
    orch = _make_orch(provider, memory, tools=[BrowserSelectTool()])
    await orch._run_tool_loop_inner(
        messages=[ChatMessage("user", actor.intent.target)],
        provider=provider,
        model=None,
        tool_schemas=[tool_to_openai_schema(BrowserSelectTool())],
        session_id=sid,
        max_tokens=None,
        temperature=None,
        browser_actor=actor,
    )
    assert actor.status == "blocked"
    assert actor.target is None
    assert actor.steps == 0


@pytest.mark.parametrize("error", ["router", "provider"])
async def test_browser_provider_failure_stops_task_and_releases_lock(
    memory: MemoryManager,
    monkeypatch: pytest.MonkeyPatch,
    error: str,
) -> None:
    from unittest.mock import AsyncMock

    from jarvis_core.llm.base import LLMProviderError
    from jarvis_core.router.router import RouterError
    from jarvis_core.tools.builtins.browser.actor import get_actor

    provider = _ScriptedProvider("local", responses=[])
    orch = _make_orch(provider, memory)
    failure = RouterError("unavailable") if error == "router" else LLMProviderError("unavailable")
    monkeypatch.setattr(orch, "_run_tool_loop_inner", AsyncMock(side_effect=failure))
    monkeypatch.setattr(orch, "_prepare_supervised_session", AsyncMock())
    sid = "unavailable-" + error
    response = await orch._run_tool_loop(
        messages=[ChatMessage("user", "Abre mi correo")],
        provider=provider,
        model=None,
        tool_schemas=[],
        session_id=sid,
        max_tokens=None,
        temperature=None,
    )
    assert response.content.startswith("El modelo no pudo")
    actor = get_actor(sid)
    assert actor.status == "blocked"
    assert not actor.lock.locked()


async def test_generic_turn_without_browser_use_keeps_reply_and_idle_actor(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jarvis_core.tools.builtins.browser import BrowserOpenTool
    from jarvis_core.tools.builtins.browser.actor import get_actor

    provider = _ScriptedProvider("local", responses=[_plain_response("Primero el informe")])
    orch = _make_orch(provider, memory, tools=[BrowserOpenTool()])
    out = await orch._run_tool_loop(
        messages=[ChatMessage("user", "Ordena por prioridad: pagar la luz y el informe")],
        provider=provider,
        model=None,
        tool_schemas=[tool_to_openai_schema(BrowserOpenTool())],
        session_id="generic-no-browser",
        max_tokens=None,
        temperature=None,
    )
    assert out.content == "Primero el informe"
    assert get_actor("generic-no-browser").status == "idle"


@pytest.mark.parametrize(("observed", "grounded"), [(True, True), (False, False)])
async def test_generic_turn_browser_use_runs_in_a_contract_bound_task(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch, observed: bool, grounded: bool
) -> None:
    from jarvis_core.tools.builtins.browser import BrowserOpenTool
    from jarvis_core.tools.builtins.browser.actor import get_actor

    sid = f"generic-browser-{observed}"
    provider = _ScriptedProvider("local", responses=[])
    orch = _make_orch(provider, memory, tools=[BrowserOpenTool()])

    async def inner(**_: Any) -> ChatResponse:
        actor = get_actor(sid)
        # A browser call here must not be rejected as an un-begun task.
        assert actor.status == "running"
        actor.steps, actor.observed = 1, observed
        return _plain_response("Tiene un quiz mañana")

    monkeypatch.setattr(orch, "_run_tool_loop_inner", inner)
    out = await orch._run_tool_loop(
        messages=[ChatMessage("user", "Ordena mis pendientes de la semana")],
        provider=provider,
        model=None,
        tool_schemas=[tool_to_openai_schema(BrowserOpenTool())],
        session_id=sid,
        max_tokens=None,
        temperature=None,
    )
    assert (out.content == "Tiene un quiz mañana") is grounded
    assert get_actor(sid).status == ("completed" if grounded else "blocked")


class _StubJevRouter:
    def __init__(self, decision: Any) -> None:
        self.decision = decision
        self.calls = 0

    async def decide(self, text: str, state: Any, *, session_id: str) -> Any:
        self.calls += 1
        return self.decision

    async def aclose(self) -> None:
        pass


@pytest.mark.parametrize(("operation", "browser"), [("browser_inspect", True), ("chat", False)])
async def test_jev_decision_replaces_knn_browser_vote(
    memory: MemoryManager, operation: str, browser: bool
) -> None:
    from jarvis_core.router.jev_advisor import JevDecision

    orch = _make_orch(_ScriptedProvider("local", responses=[]), memory)
    orch._jev_router = _StubJevRouter(  # type: ignore[assignment]
        JevDecision(operation=operation, operation_confidence=0.9, negated=0.0)
    )
    orch._browser_intent_detector = None  # kNN would say "no browser"
    assert await orch._detect_browser_intent("revisa mi canvas", "s") is browser


async def test_unusable_jev_decision_falls_back_to_local_detector(memory: MemoryManager) -> None:
    orch = _make_orch(_ScriptedProvider("local", responses=[]), memory)
    stub = _StubJevRouter(None)
    orch._jev_router = stub  # type: ignore[assignment]
    orch._browser_intent_detector = None
    assert await orch._detect_browser_intent("revisa mi canvas", "s") is False
    assert stub.calls == 1


@pytest.mark.parametrize(("operation", "tools_offered"), [("documents", True), ("chat", False)])
async def test_jev_documents_turn_gets_tools_the_classifier_missed(
    memory: MemoryManager, operation: str, tools_offered: bool
) -> None:
    from jarvis_core.router.jev_advisor import JevDecision

    class _ChatClassifier(Classifier):
        def __init__(self) -> None:
            pass

        async def classify(self, text: str) -> Classification:
            del text
            return Classification(
                difficulty="trivial", sensitivity="technical-public", rationale="pure chat"
            )

    provider = _ScriptedProvider("local", responses=[_plain_response("Según el artículo 12…")])
    orch = _make_orch(provider, memory, tools=[_EchoTool()], classifier=_ChatClassifier())
    orch._jev_router = _StubJevRouter(  # type: ignore[assignment]
        JevDecision(operation=operation, operation_confidence=0.9, negated=0.0)
    )
    orch._browser_intent_detector = None
    await orch.process_text("Según el reglamento que te pasé, ¿qué pasa con las faltas?")
    assert bool(provider.calls[0][1]) is tools_offered
