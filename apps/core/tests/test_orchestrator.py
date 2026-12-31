"""End-to-end orchestrator pipeline: text → router → memory.

Uses the real `MemoryManager` (against a tmp SQLite + LanceDB stub) and
fakes the LLM provider + classifier. Verifies the full contract: turns are
persisted in order, the system prompt carries persona+context, the router
audit sink lands on `MemoryManager.audit`, and the bridge path returns a
heavy handle whose result also gets persisted on demand.
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
    Usage,
)
from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import init_db, make_engine, make_sessionmaker, session_scope
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.memory.models import AuditLog, Turn
from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder
from jarvis_core.orchestrator import Orchestrator, make_memory_audit_sink
from jarvis_core.router.classifier import Classification, Classifier
from jarvis_core.router.modality import ModalityDecision
from jarvis_core.router.policy import Budget, ProviderMeta, RoutingMatrix
from jarvis_core.router.router import ConsentRequiredError, Router
from jarvis_core.tools.base import Tool
from jarvis_core.tools.builtins import GetTimeTool, RecallTool
from jarvis_core.tools.dispatcher import ToolDispatcher

# ── Fixtures ──────────────────────────────────────────────────────────


@pytest.fixture
def master_key() -> str:
    return secrets.token_urlsafe(48)


@pytest.fixture
def cipher(master_key: str) -> MemoryCipher:
    return MemoryCipher(master_key)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "orch-test.db"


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


class _FakeProvider(LLMProvider):
    """Records every call and returns canned content."""

    def __init__(self, name: str, *, content: str = "muy bien, señor") -> None:
        super().__init__(name=name, default_model=f"{name}-model")
        self._content = content
        self.calls: list[list[ChatMessage]] = []

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        self.calls.append(list(messages))
        return ChatResponse(
            content=self._content,
            model=model or self.default_model,
            provider=self.name,
            usage=Usage(prompt_tokens=10, completion_tokens=4, total_tokens=14),
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True)

    async def aclose(self) -> None:
        return None


class _FixedClassifier(Classifier):
    def __init__(self) -> None:
        pass

    async def classify(self, text: str) -> Classification:
        del text
        return Classification(
            difficulty="trivial",
            sensitivity="technical-public",
            rationale="fake",
        )


def _matrix() -> RoutingMatrix:
    return RoutingMatrix(
        rules={
            ("trivial", "technical-public"): ("local",),
            ("trivial", "personal-sensitive"): ("local",),
            ("trivial", "biometric"): ("local",),
            ("standard", "technical-public"): ("local",),
            ("standard", "personal-sensitive"): ("local",),
            ("standard", "biometric"): ("local",),
            ("hard", "technical-public"): ("local",),
            ("hard", "personal-sensitive"): ("local",),
            ("hard", "biometric"): ("local",),
        },
        providers={"local": ProviderMeta(name="local", is_local=True, zero_retention=True)},
        classifier_provider="local",
        default_budget=Budget(daily_token_cap=None),
    )


def _matrix_supervised() -> RoutingMatrix:
    """Same as `_matrix()` but with the Phase 3g.2 browser actor enabled."""
    base = _matrix()
    return replace(base, supervised_browser_enabled=True)


def _matrix_with_cloud_bridge() -> RoutingMatrix:
    """Bridge=local, primary=cloud → escalation path exercised."""
    return RoutingMatrix(
        rules={
            ("trivial", "technical-public"): ("cloud", "local"),
            ("standard", "technical-public"): ("cloud", "local"),
            ("hard", "technical-public"): ("cloud", "local"),
            ("trivial", "personal-sensitive"): ("local",),
            ("standard", "personal-sensitive"): ("local",),
            ("hard", "personal-sensitive"): ("local",),
            ("trivial", "biometric"): ("local",),
            ("standard", "biometric"): ("local",),
            ("hard", "biometric"): ("local",),
        },
        providers={
            "local": ProviderMeta(name="local", is_local=True, zero_retention=True),
            "cloud": ProviderMeta(name="cloud", is_local=False, zero_retention=True),
        },
        classifier_provider="local",
        default_budget=Budget(daily_token_cap=None),
    )


def _make_router(
    providers: dict[str, LLMProvider],
    matrix: RoutingMatrix,
    *,
    audit_sink: Any | None = None,
) -> Router:
    return Router(
        get_provider=providers.__getitem__,
        classifier=_FixedClassifier(),
        matrix=matrix,
        audit_sink=audit_sink,
    )


def _make_dispatcher(memory: MemoryManager | None = None) -> ToolDispatcher:
    d = ToolDispatcher()
    d.register(GetTimeTool())
    d.register(RecallTool())
    return d


# ── Tests ─────────────────────────────────────────────────────────────


async def test_process_text_persists_user_then_assistant(memory: MemoryManager) -> None:
    local = _FakeProvider("local", content="al tiro, señor")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    out = await orch.process_text("hola Jarvis")

    assert out.immediate == "al tiro, señor"
    slice_ = await memory.get_context_slice(out.session_id, max_turns=10)
    assert [(t.role, txt) for t, txt in slice_] == [
        ("user", "hola Jarvis"),
        ("assistant", "al tiro, señor"),
    ]


async def test_system_prompt_contains_persona_for_pure_chat(memory: MemoryManager) -> None:
    """Pure-chat queries get the chat-only persona: no tool advertisements,
    but persona + safety frame + context are still present."""
    local = _FakeProvider("local")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(
        memory=memory,
        router=router,
        dispatcher=_make_dispatcher(),
        timezone="America/Santiago",
    )

    await orch.process_text("¿qué hora es?")

    seen = local.calls[0]
    assert seen[0].role == "system"
    sys_prompt = seen[0].content
    assert "mayordomo" in sys_prompt
    assert "untrusted" in sys_prompt
    # Chat-only mode: tool advertisements stripped to prevent Scout phantom calls.
    assert "get_time" not in sys_prompt
    assert "PROHIBIDO" in sys_prompt  # CHAT_ONLY_GUIDANCE marker
    # Local time still injected via persona context
    assert "America/Santiago" in sys_prompt
    # Last message is the user turn
    assert seen[-1].role == "user"
    assert seen[-1].content == "¿qué hora es?"


async def test_system_prompt_advertises_tools_for_action_turn(
    memory: MemoryManager,
) -> None:
    """Action-verb queries must see the registered tools in the system prompt."""

    class _ActionClassifier(Classifier):
        def __init__(self) -> None:
            pass

        async def classify(self, text: str) -> Classification:
            del text
            return Classification(
                difficulty="trivial",
                sensitivity="technical-public",
                rationale="action",
                needs_action_tool=True,
            )

    local = _FakeProvider("local")
    router = Router(
        get_provider={"local": local}.__getitem__,
        classifier=_ActionClassifier(),
        matrix=_matrix(),
    )
    orch = Orchestrator(
        memory=memory,
        router=router,
        dispatcher=_make_dispatcher(),
        timezone="America/Santiago",
    )
    await orch.process_text("ejecuta get_time")

    sys_prompt = local.calls[0][0].content
    assert "get_time" in sys_prompt
    assert "recall" in sys_prompt


async def test_prior_turns_are_threaded_into_messages(memory: MemoryManager) -> None:
    local = _FakeProvider("local", content="ack")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    out1 = await orch.process_text("primera")
    await orch.process_text("segunda", session_id=out1.session_id)

    second_call = local.calls[1]
    # system + (prior user + prior assistant) + new user
    assert second_call[0].role == "system"
    contents = [m.content for m in second_call[1:]]
    assert "primera" in contents
    assert "ack" in contents
    assert second_call[-1].content == "segunda"


async def test_user_turn_persisted_even_if_llm_fails(memory: MemoryManager) -> None:
    """Crash in the LLM call must not lose the user's input."""

    class _Boom(LLMProvider):
        def __init__(self) -> None:
            super().__init__(name="local", default_model="boom")

        async def chat(
            self,
            messages: list[ChatMessage],
            *,
            model: str | None = None,
            max_tokens: int | None = None,
            temperature: float | None = None,
            tools: list[dict[str, Any]] | None = None,
        ) -> ChatResponse:
            from jarvis_core.llm.base import LLMProviderError

            raise LLMProviderError("provider down")

        async def health(self) -> ProviderHealth:
            return ProviderHealth(ok=False)

        async def aclose(self) -> None:
            return None

    router = _make_router({"local": _Boom()}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    sid = await orch.ensure_session()
    with pytest.raises(Exception):  # noqa: B017,PT011 - RouterError surfaces as is
        await orch.process_text("se cae todo", session_id=sid)

    slice_ = await memory.get_context_slice(sid, max_turns=10)
    roles = [t.role for t, _ in slice_]
    assert roles == ["user"]  # assistant never written


async def test_router_audit_sink_writes_to_memory(
    memory: MemoryManager,
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    local = _FakeProvider("local", content="hi")
    sink = make_memory_audit_sink(memory)
    router = _make_router({"local": local}, _matrix(), audit_sink=sink)
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    await orch.process_text("hola")

    async with session_scope(sessionmaker) as s:
        rows = (await s.execute(select(AuditLog))).scalars().all()
    kinds = sorted({r.kind for r in rows})
    # router emitted at least: classified, decided, attempt, succeeded
    assert "router.classified" in kinds
    assert "router.decided" in kinds
    assert "router.attempt" in kinds
    assert "router.succeeded" in kinds


async def test_modality_supervised_browser_when_enabled(
    memory: MemoryManager,
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """An explicit browser cue + enabled actor → supervised_browser, audited."""
    local = _FakeProvider("local", content="claro, señor")
    router = _make_router({"local": local}, _matrix_supervised())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    out = await orch.process_text("entra a mi correo y manda un mensaje a Z")

    assert out.modality is not None
    assert out.modality.modality == "supervised_browser"
    assert out.modality.downgraded_from is None

    async with session_scope(sessionmaker) as s:
        rows = (await s.execute(select(AuditLog))).scalars().all()
    modality_rows = [r for r in rows if r.kind == "modality"]
    assert len(modality_rows) == 1
    assert "supervised_browser" in (modality_rows[0].detail or "")


async def test_modality_downgrades_when_browser_disabled(
    memory: MemoryManager,
) -> None:
    """Browser cue with the actor disabled (default) → downgrade, intent recorded."""
    local = _FakeProvider("local", content="claro, señor")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    out = await orch.process_text("muéstrame en pantalla cómo lo haces")

    assert out.modality is not None
    assert out.modality.modality == "web"  # no api tool → web fallback
    assert out.modality.downgraded_from == "supervised_browser"


async def test_pure_chat_turn_has_no_modality(memory: MemoryManager) -> None:
    local = _FakeProvider("local", content="muy bien, señor")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    out = await orch.process_text("hola, cómo estás")

    assert out.modality is None


async def test_bridge_path_returns_handle_when_primary_differs(
    memory: MemoryManager,
) -> None:
    bridge = _FakeProvider("local", content="lo estoy pensando, señor")
    cloud = _FakeProvider("cloud", content="respuesta extensa")
    router = _make_router(
        {"local": bridge, "cloud": cloud},
        _matrix_with_cloud_bridge(),
    )
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    out = await orch.process_text("dame un análisis profundo", use_bridge=True)

    assert out.immediate == "lo estoy pensando, señor"
    assert out.heavy_handle is not None
    heavy = await out.heavy_handle.result()
    assert heavy.content == "respuesta extensa"

    await orch.persist_heavy_response(out.session_id, heavy)

    slice_ = await memory.get_context_slice(out.session_id, max_turns=10)
    contents = [txt for _, txt in slice_]
    assert "lo estoy pensando, señor" in contents
    assert "respuesta extensa" in contents


async def test_session_continuity_with_explicit_id(memory: MemoryManager) -> None:
    local = _FakeProvider("local", content="ack")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    sid = await orch.ensure_session()
    out1 = await orch.process_text("primera", session_id=sid)
    out2 = await orch.process_text("segunda", session_id=sid)

    assert out1.session_id == out2.session_id == sid

    async with session_scope(memory._sm) as s:
        rows = (await s.execute(select(Turn).where(Turn.session_id == sid))).scalars().all()
    assert len(rows) == 4  # 2 user + 2 assistant


# ── Phase 2.7: tool-aware streaming ───────────────────────────────────


from jarvis_core.llm.base import ToolCallRequest  # noqa: E402


class _FakeProviderWithToolCall(LLMProvider):
    """Returns a tool call on the first chat() call, then a plain response."""

    def __init__(self, *, tool_name: str, tool_result_reply: str) -> None:
        super().__init__(name="local", default_model="local-model")
        self._tool_name = tool_name
        self._tool_result_reply = tool_result_reply
        self.calls: list[list[ChatMessage]] = []

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        self.calls.append(list(messages))
        usage = Usage(prompt_tokens=10, completion_tokens=4, total_tokens=14)
        # First call: emit a tool call request if tools are wired
        if tools and not any(m.role == "tool" for m in messages):
            return ChatResponse(
                content="",
                model=model or self.default_model,
                provider=self.name,
                finish_reason="tool_calls",
                usage=usage,
                tool_calls=[ToolCallRequest(id="call-1", name=self._tool_name, arguments="{}")],
            )
        # Subsequent call (after tool result injected): return final text
        return ChatResponse(
            content=self._tool_result_reply,
            model=model or self.default_model,
            provider=self.name,
            usage=usage,
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True)

    async def aclose(self) -> None:
        return None


async def test_begin_stream_strips_tools_for_pure_chat(memory: MemoryManager) -> None:
    """Pure-chat ("hola") on the streaming path uses the chat-only persona
    — tools must NOT be advertised, to prevent Scout phantom calls."""
    local = _FakeProvider("local", content="aquí estoy")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    handle = await orch.begin_stream("hola")
    async for _ in handle:
        pass

    seen = local.calls[0]
    sys_prompt = seen[0].content
    assert "get_time" not in sys_prompt
    assert "PROHIBIDO" in sys_prompt  # chat-only marker present


async def test_begin_stream_no_tools_uses_native_stream(memory: MemoryManager) -> None:
    """Empty dispatcher → native chat_stream path, no pre-roll."""
    local = _FakeProvider("local", content="sin tools")
    router = _make_router({"local": local}, _matrix())
    dispatcher = ToolDispatcher()  # no tools registered
    orch = Orchestrator(memory=memory, router=router, dispatcher=dispatcher)

    handle = await orch.begin_stream("test")
    chunks = [c async for c in handle]

    # Native stream yields content (the base implementation yields a single chunk)
    assert "".join(chunks) == "sin tools"
    assert handle.collected == "sin tools"


async def test_begin_stream_with_tools_no_tool_call(memory: MemoryManager) -> None:
    """Tools registered but LLM returns plain text → pre-roll, one chunk emitted."""
    local = _FakeProvider("local", content="respuesta directa")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    handle = await orch.begin_stream("¿qué hora es?")
    chunks = [c async for c in handle]

    assert "".join(chunks) == "respuesta directa"
    assert handle.collected == "respuesta directa"


async def test_begin_stream_tool_call_is_executed_and_result_used(
    memory: MemoryManager,
) -> None:
    """LLM requests a tool → tool executes → final response references the result.

    Uses an action-verb query ("ejecuta get_time") so the classifier sets
    needs_action_tool=True and the orchestrator routes through the tool loop
    instead of skipping straight to native streaming.
    """
    fake = _FakeProviderWithToolCall(tool_name="get_time", tool_result_reply="Son las 12:00, señor")

    class _ActionClassifier(Classifier):
        def __init__(self) -> None:
            pass

        async def classify(self, text: str) -> Classification:
            del text
            return Classification(
                difficulty="trivial",
                sensitivity="technical-public",
                rationale="action",
                needs_action_tool=True,
            )

    router = Router(
        get_provider={"local": fake}.__getitem__,
        classifier=_ActionClassifier(),
        matrix=_matrix(),
    )
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    handle = await orch.begin_stream("ejecuta get_time")
    chunks = [c async for c in handle]
    full = "".join(chunks)

    # Fase D UX: the tool loop yields an immediate spoken ack ("Enseguida,
    # señor.") before the tool result so the user hears something while the
    # ~2 LLM rounds run. The ack adds no provider call.
    assert full.startswith("Enseguida, señor.")
    assert full.endswith("Son las 12:00, señor")
    # Provider was called twice: first for tool detection, second for final response
    assert len(fake.calls) == 2
    # Second call must contain the tool result message
    second_call_roles = [m.role for m in fake.calls[1]]
    assert "tool" in second_call_roles


async def test_begin_stream_persist_writes_assistant_turn(memory: MemoryManager) -> None:
    """persist_stream() must save the final response text to memory."""
    local = _FakeProvider("local", content="guardado")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    handle = await orch.begin_stream("guarda esto")
    async for _ in handle:
        pass
    await orch.persist_stream(handle)

    slice_ = await memory.get_context_slice(handle.session_id, max_turns=10)
    contents = [txt for _, txt in slice_]
    assert "guardado" in contents


# ── Routing consent (ADR 0004) ────────────────────────────────────────


class _PersonalClassifier(Classifier):
    def __init__(self) -> None:
        pass

    async def classify(self, text: str) -> Classification:
        del text
        return Classification(
            difficulty="standard",
            sensitivity="personal-sensitive",
            rationale="fake-personal",
        )


def _matrix_personal_to_cloud() -> RoutingMatrix:
    """personal-sensitive routes only to a cloud provider → consent gate fires."""
    return RoutingMatrix(
        rules={
            ("standard", "technical-public"): ("cloud",),
            ("standard", "personal-sensitive"): ("cloud",),
            ("standard", "biometric"): ("cloud",),
        },
        providers={"cloud": ProviderMeta(name="cloud", is_local=False, zero_retention=True)},
        classifier_provider="cloud",
        default_budget=Budget(daily_token_cap=None),
    )


async def test_begin_stream_consent_gate_does_not_persist_on_refusal(
    memory: MemoryManager,
) -> None:
    """A consent-required route must raise *before* writing the user turn, so the
    caller can prompt and retry without double-persisting it."""
    cloud = _FakeProvider("cloud", content="hecho")
    router = Router(
        get_provider={"cloud": cloud}.__getitem__,
        classifier=_PersonalClassifier(),
        matrix=_matrix_personal_to_cloud(),
        strict_local_for_personal=False,
    )
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())
    sid = await orch.ensure_session()

    with pytest.raises(ConsentRequiredError):
        await orch.begin_stream("lee mi correo", session_id=sid, consent_granted=False)
    assert await memory.get_context_slice(sid, max_turns=10) == []

    # Retry with consent: succeeds and persists exactly one user turn.
    handle = await orch.begin_stream("lee mi correo", session_id=sid, consent_granted=True)
    async for _ in handle:
        pass
    roles = [t.role for t, _ in await memory.get_context_slice(sid, max_turns=10)]
    assert roles == ["user"]


class _ToolValidationProvider(LLMProvider):
    """Raises a groq-style 400 tool_use_failed when called WITH tools.

    Mimics Llama 4 Scout emitting a malformed tool call (e.g. file_id as an
    object). The tool-less fallback call returns prose so the turn can recover.
    """

    def __init__(self) -> None:
        super().__init__(name="local", default_model="local-model")
        self.with_tools = 0
        self.without_tools = 0

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        if tools is not None:
            self.with_tools += 1
            raise LLMProviderError(
                "local chat failed: Error code: 400 - tool call validation failed: "
                "parameters for tool drive_read did not match schema ... tool_use_failed"
            )
        self.without_tools += 1
        return ChatResponse(
            content="No pude completar la acción, señor.",
            model=model or self.default_model,
            provider=self.name,
            usage=Usage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True)

    async def aclose(self) -> None:
        return None


async def test_tool_loop_recovers_from_invalid_tool_call(memory: MemoryManager) -> None:
    """A malformed tool call (400 tool_use_failed) must not crash the turn.

    Regression for 2026-05-26: Scout emitted drive_read with file_id as an
    object; the raw 400 reached the TUI. The loop now retries once, then falls
    back to a tool-less plain reply.
    """
    prov = _ToolValidationProvider()
    router = _make_router({"local": prov}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    resp = await orch._run_tool_loop(
        messages=[ChatMessage(role="user", content="lee mi cv")],
        provider=prov,
        model=None,
        tool_schemas=[{"type": "function", "function": {"name": "drive_read"}}],
        session_id="s1",
        max_tokens=None,
        temperature=None,
    )

    assert resp.content == "No pude completar la acción, señor."
    assert prov.with_tools == 2  # initial attempt + one retry, both with tools
    assert prov.without_tools == 1  # tool-less fallback


async def test_tool_loop_propagates_non_tool_errors(memory: MemoryManager) -> None:
    """Errors unrelated to tool validation must still propagate (not swallowed)."""

    class _Down(LLMProvider):
        def __init__(self) -> None:
            super().__init__(name="local", default_model="local-model")

        async def chat(  # type: ignore[no-untyped-def]
            self, messages, *, model=None, max_tokens=None, temperature=None, tools=None
        ):
            raise LLMProviderError("local chat failed: connection reset by peer")

        async def health(self) -> ProviderHealth:
            return ProviderHealth(ok=True)

        async def aclose(self) -> None:
            return None

    prov = _Down()
    router = _make_router({"local": prov}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    with pytest.raises(LLMProviderError, match="connection reset"):
        await orch._run_tool_loop(
            messages=[ChatMessage(role="user", content="x")],
            provider=prov,
            model=None,
            tool_schemas=[{"type": "function", "function": {"name": "drive_read"}}],
            session_id="s2",
            max_tokens=None,
            temperature=None,
        )


# ── Supervised-browser tool filtering (KI-26) ────────────────────────────


def _browser_modality() -> ModalityDecision:
    return ModalityDecision(modality="supervised_browser", reason="explicit browser cue")


class _EmptyArgs(BaseModel):
    pass


class _NamedTool(Tool[_EmptyArgs, str]):
    """Minimal tool whose name is set per-instance for filtering tests."""

    description = "test tool"
    args_schema = _EmptyArgs
    sensitivity = "safe"

    def __init__(self, name: str) -> None:
        self.name = name  # type: ignore[misc]

    async def execute(self, args: _EmptyArgs, ctx: Any) -> str:  # pragma: no cover
        return "ok"


def test_apply_supervised_browser_hides_google_api_tools() -> None:
    from jarvis_core.orchestrator import _apply_supervised_browser_tools
    from jarvis_core.persona import PersonaContext

    tools = [
        _NamedTool("browser_open"),
        _NamedTool("browser_click"),
        _NamedTool("gmail_search"),
        _NamedTool("calendar_create_event"),
        _NamedTool("drive_read"),
        _NamedTool("get_time"),
    ]
    ctx = PersonaContext(now_utc=datetime.now(UTC), tools=tuple(tools))
    messages = [
        ChatMessage(role="system", content="old"),
        ChatMessage(role="user", content="entra a mi correo"),
    ]
    filtered, schemas = _apply_supervised_browser_tools(
        modality=_browser_modality(),
        tool_list=list(tools),
        persona_ctx=ctx,
        messages=messages,
    )
    names = {t.name for t in filtered}
    assert names == {"browser_open", "browser_click", "get_time"}
    assert all("gmail" not in s["function"]["name"] for s in schemas)
    # System prompt rebuilt in place with the browser directive.
    assert messages[0].role == "system"
    assert "navegador supervisado" in messages[0].content.lower()


def test_apply_supervised_browser_passthrough_for_other_modality() -> None:
    from jarvis_core.orchestrator import _apply_supervised_browser_tools
    from jarvis_core.persona import PersonaContext

    tools = [_NamedTool("browser_open"), _NamedTool("gmail_search")]
    ctx = PersonaContext(now_utc=datetime.now(UTC), tools=tuple(tools))
    messages = [ChatMessage(role="system", content="unchanged")]
    filtered, _ = _apply_supervised_browser_tools(
        modality=None,  # not supervised browser
        tool_list=list(tools),
        persona_ctx=ctx,
        messages=messages,
    )
    assert len(filtered) == 2  # nothing hidden
    assert messages[0].content == "unchanged"  # prompt untouched


async def test_prewarm_builds_browser_intent_detector_once(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """prewarm builds the detector ahead of the first turn and is idempotent (KI-31).

    Without it the ~10-30s cold load lands on whatever user turn happens first —
    even "hola". prewarm pays it at startup; a second call is a no-op.
    """
    import jarvis_core.orchestrator as orch_mod

    calls = 0

    def _fake_make() -> object:
        nonlocal calls
        calls += 1
        return object()  # stand-in detector; never used by this test

    monkeypatch.setattr(orch_mod, "make_browser_intent_detector", _fake_make)
    router = _make_router({"local": _FakeProvider("local")}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    await orch.prewarm()
    await orch.prewarm()  # idempotent

    assert calls == 1


async def test_detect_browser_intent_is_non_blocking_until_built(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The per-turn path must NOT block on the model load (KI-31).

    Until the detector is built, _detect_browser_intent returns False (router
    falls back to cues) and kicks off the background build; once it finishes,
    later turns get the real semantic prediction.
    """
    import jarvis_core.orchestrator as orch_mod
    from jarvis_core.router.browser_intent import BrowserIntentPrediction

    class _Detector:
        def predict(self, text: str) -> BrowserIntentPrediction:
            return BrowserIntentPrediction(is_browser=True, confidence=0.9)

    monkeypatch.setattr(orch_mod, "make_browser_intent_detector", lambda: _Detector())
    router = _make_router({"local": _FakeProvider("local")}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    # First turn: detector not built yet → falls back to cues (False), no block.
    assert await orch._detect_browser_intent("léeme el correo") is False
    assert orch._browser_intent_build is not None

    # Let the background build finish, then a later turn gets semantic detection.
    await orch._browser_intent_build
    assert await orch._detect_browser_intent("léeme el correo") is True


async def test_prewarm_caches_none_when_detector_unavailable(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When embeddings are unavailable the factory returns None; prewarm caches it
    so later turns fall back to substring cues without rebuilding."""
    import jarvis_core.orchestrator as orch_mod

    monkeypatch.setattr(orch_mod, "make_browser_intent_detector", lambda: None)
    router = _make_router({"local": _FakeProvider("local")}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    await orch.prewarm()

    assert orch._browser_intent_detector is None
    assert await orch._detect_browser_intent("léeme el correo") is False


# ── KI-30 UX: immediate acknowledgment on realtime lookups ────────────────────


class TestLookupAck:
    def test_spanish_query(self) -> None:
        from jarvis_core.orchestrator import _lookup_ack

        assert _lookup_ack("¿cuánto está el precio del bitcoin hoy?") == (
            "Déjame verificarlo, señor."
        )

    def test_english_query(self) -> None:
        from jarvis_core.orchestrator import _lookup_ack

        assert _lookup_ack("what is the price of bitcoin today?") == "Let me check, sir."

    def test_ambiguous_query_defaults_to_spanish(self) -> None:
        from jarvis_core.orchestrator import _lookup_ack

        assert _lookup_ack("bitcoin?") == "Déjame verificarlo, señor."

    def test_ack_ends_with_sentence_terminator(self) -> None:
        """The TUI's extract_sentences only flushes on .!?\\n — an ack that does
        not terminate a sentence would sit in the TTS buffer for the whole
        lookup, defeating its purpose."""
        from jarvis_core.orchestrator import _lookup_ack

        for q in ("precio del bitcoin", "price of bitcoin in usd"):
            assert _lookup_ack(q)[-1] in ".!?"


# ── Fase D UX: immediate acknowledgment on action (tool-loop) turns ───────────


class TestActionAck:
    def test_spanish_query(self) -> None:
        from jarvis_core.orchestrator import _action_ack

        assert _action_ack("crea un evento hoy") == "Enseguida, señor."

    def test_english_query(self) -> None:
        from jarvis_core.orchestrator import _action_ack

        assert _action_ack("check the mail") == "Right away, sir."

    def test_ambiguous_query_defaults_to_spanish(self) -> None:
        from jarvis_core.orchestrator import _action_ack

        assert _action_ack("get_time") == "Enseguida, señor."

    def test_ack_ends_with_sentence_terminator(self) -> None:
        from jarvis_core.orchestrator import _action_ack

        for q in ("crea un evento", "check the mail"):
            assert _action_ack(q)[-1] in ".!?"


async def test_cli_agent_stream_acks_before_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first streamed chunk is the acknowledgment, yielded BEFORE opencode
    runs — the user hears/sees it during the multi-second lookup (KI-30 UX)."""
    import jarvis_core.tools.cli_agent as cli_agent_mod
    from jarvis_core.orchestrator import Orchestrator

    calls: list[str] = []

    async def fake_run_opencode(
        query: str, *, timezone: str | None = None, model: str | None = None
    ) -> str:
        calls.append("lookup")
        return "BTC = $61,642 USD"

    monkeypatch.setattr(cli_agent_mod, "run_opencode", fake_run_opencode)
    # Keep this test about the ack/agent ordering — the fast path (KI-30) would
    # otherwise answer the bitcoin query itself and skip opencode.
    monkeypatch.setenv("JARVIS_REALTIME_FASTPATH", "0")

    provider = _FakeProvider("local")
    orch = object.__new__(Orchestrator)
    orch._timezone = None

    usage_sink: list[Usage] = []
    gen = orch._cli_agent_stream(
        query="precio del bitcoin",
        messages=[ChatMessage(role="user", content="precio del bitcoin")],
        provider=provider,
        model=None,
        max_tokens=None,
        temperature=None,
        usage_sink=usage_sink,
    )
    first = await gen.__anext__()
    assert first.startswith("Déjame verificarlo, señor.")
    assert calls == []  # ack yielded before the lookup even started

    rest = [chunk async for chunk in gen]
    assert calls == ["lookup"]
    assert rest  # the reformatted answer still arrives after the ack


async def test_cli_agent_stream_prefers_fastpath_over_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the fast path answers (KI-30), opencode must not run at all."""
    import jarvis_core.tools.cli_agent as cli_agent_mod
    import jarvis_core.tools.realtime_fast as fast_mod
    from jarvis_core.orchestrator import Orchestrator

    async def fake_fast(query: str, *, timezone: str | None = None) -> str:
        return "Bitcoin: $62,000.00 USD (fuente: CoinGecko, ahora)"

    async def fail_opencode(query: str, *, timezone: str | None = None) -> str:
        raise AssertionError("opencode must not run when the fast path hits")

    monkeypatch.setattr(fast_mod, "try_fast_lookup", fake_fast)
    monkeypatch.setattr(cli_agent_mod, "run_opencode", fail_opencode)

    orch = object.__new__(Orchestrator)
    orch._timezone = "America/Santiago"

    gen = orch._cli_agent_stream(
        query="precio del bitcoin",
        messages=[ChatMessage(role="user", content="precio del bitcoin")],
        provider=_FakeProvider("local"),
        model=None,
        max_tokens=None,
        temperature=None,
        usage_sink=[],
    )
    chunks = [c async for c in gen]
    assert chunks[0].startswith("Déjame verificarlo, señor.")
    assert len(chunks) == 2  # ack + reformatted answer, no agent involved


# ── Fase D #1: prefetch providers at startup ─────────────────────────────────


class _HealthProbeProvider(LLMProvider):
    """Records health() calls; can be told to raise or to stall (for timeout)."""

    def __init__(
        self,
        name: str,
        *,
        health_ok: bool = True,
        health_raises: Exception | None = None,
        health_delay: float = 0.0,
    ) -> None:
        super().__init__(name=name, default_model=f"{name}-model")
        self.health_calls = 0
        self._health_ok = health_ok
        self._health_raises = health_raises
        self._health_delay = health_delay

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        return ChatResponse(
            content="",
            model=model or self.default_model,
            provider=self.name,
            usage=Usage(),
        )

    async def health(self) -> ProviderHealth:
        self.health_calls += 1
        if self._health_delay > 0:
            await asyncio.sleep(self._health_delay)
        if self._health_raises is not None:
            raise self._health_raises
        return ProviderHealth(ok=self._health_ok)

    async def aclose(self) -> None:
        return None


def _prefetch_matrix_and_providers(
    *, health_raises: Exception | None = None, health_delay: float = 0.0
) -> tuple[RoutingMatrix, dict[str, _HealthProbeProvider]]:
    """Matrix where classifier/chat/hard/tools are distinct providers.

    Lets a test assert each target's health() was (or was not) called.
    """
    metas = {
        "local": ProviderMeta(name="local", is_local=True, zero_retention=True),
        "chat": ProviderMeta(name="chat", is_local=False, zero_retention=True),
        "heavy": ProviderMeta(name="heavy", is_local=False, zero_retention=True),
        "tools": ProviderMeta(name="tools", is_local=False, zero_retention=True),
    }
    matrix = RoutingMatrix(
        rules={
            ("trivial", "technical-public"): ("chat",),
            ("trivial", "personal-sensitive"): ("local",),
            ("trivial", "biometric"): ("local",),
            ("standard", "technical-public"): ("chat",),
            ("standard", "personal-sensitive"): ("local",),
            ("standard", "biometric"): ("local",),
            ("hard", "technical-public"): ("heavy",),
            ("hard", "personal-sensitive"): ("local",),
            ("hard", "biometric"): ("local",),
        },
        providers=metas,
        classifier_provider="local",
        tools_chain=("tools",),
        default_budget=Budget(daily_token_cap=None),
    )
    providers = {
        n: _HealthProbeProvider(n, health_raises=health_raises, health_delay=health_delay)
        for n in ("local", "chat", "heavy", "tools")
    }
    return matrix, providers


def _prefetch_orch(
    providers: dict[str, _HealthProbeProvider],
    matrix: RoutingMatrix,
    *,
    enabled: bool = True,
    timeout: float = 10.0,
) -> Orchestrator:
    """Build an Orchestrator scoped to _prefetch_providers (no memory/dispatcher)."""
    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FixedClassifier(),
        matrix=matrix,
    )
    orch = object.__new__(Orchestrator)
    orch._router = router
    orch._prefetch_providers_enabled = enabled
    orch._prefetch_timeout = timeout
    return orch


async def test_prefetch_providers_calls_health_on_each_target() -> None:
    """_prefetch_providers warms health() of every prefetch target (Fase D #1)."""
    matrix, providers = _prefetch_matrix_and_providers()
    orch = _prefetch_orch(providers, matrix)

    await orch._prefetch_providers()

    # prefetch_targets() = [classifier=local, chat, heavy, tools]
    assert providers["local"].health_calls == 1
    assert providers["chat"].health_calls == 1
    assert providers["heavy"].health_calls == 1
    assert providers["tools"].health_calls == 1


async def test_prefetch_providers_skips_when_disabled() -> None:
    """The kill switch (JARVIS_PREFETCH_PROVIDERS=0) skips the probe entirely."""
    matrix, providers = _prefetch_matrix_and_providers()
    orch = _prefetch_orch(providers, matrix, enabled=False)

    await orch._prefetch_providers()

    assert all(p.health_calls == 0 for p in providers.values())


async def test_prefetch_providers_is_best_effort_on_failure() -> None:
    """A provider whose health() raises must not stop the rest of the prefetch."""
    matrix, providers = _prefetch_matrix_and_providers(
        health_raises=LLMProviderError("gateway down")
    )
    orch = _prefetch_orch(providers, matrix)

    # No exception propagates (best-effort), and every target was still probed.
    await orch._prefetch_providers()

    assert all(p.health_calls == 1 for p in providers.values())


async def test_prefetch_providers_times_out_without_crashing() -> None:
    """A provider that stalls past the timeout is skipped, not awaited forever."""
    matrix, providers = _prefetch_matrix_and_providers(health_delay=5.0)
    orch = _prefetch_orch(providers, matrix, timeout=0.05)

    await asyncio.wait_for(orch._prefetch_providers(), timeout=5.0)

    # Each target was probed (health_calls == 1) but none completed health() in
    # time — the wait_for inside _prefetch_providers cut them off at 0.05s.
    assert all(p.health_calls == 1 for p in providers.values())


async def test_prewarm_runs_prefetch_alongside_browser_intent(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """prewarm() warms the gateway AND builds the detector; prefetch failure
    must not crash prewarm (Fase D #1 + KI-31)."""
    import jarvis_core.orchestrator as orch_mod

    monkeypatch.setattr(orch_mod, "make_browser_intent_detector", lambda: None)
    matrix, providers = _prefetch_matrix_and_providers()
    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FixedClassifier(),
        matrix=matrix,
    )
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    await orch.prewarm()  # must not raise

    assert orch._browser_intent_detector is None  # KI-31 cache (None when unavailable)
    assert providers["chat"].health_calls == 1
    assert providers["tools"].health_calls == 1


async def test_prewarm_does_not_crash_when_prefetch_fails(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A down gateway at startup must not prevent the TUI from starting."""
    import jarvis_core.orchestrator as orch_mod

    monkeypatch.setattr(orch_mod, "make_browser_intent_detector", lambda: None)
    matrix, providers = _prefetch_matrix_and_providers(
        health_raises=LLMProviderError("gateway down")
    )
    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FixedClassifier(),
        matrix=matrix,
    )
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    await orch.prewarm()  # must not raise despite every health() failing

    assert orch._browser_intent_detector is None


# ── 4.2.2: owner-pinned reply language beats the query-language heuristics ────


class TestPinnedReplyLanguage:
    def test_action_ack_pin_beats_query_language(self) -> None:
        from jarvis_core.orchestrator import _action_ack

        assert _action_ack("check the mail", "es") == "Enseguida, señor."
        assert _action_ack("crea un evento hoy", "en") == "Right away, sir."

    def test_lookup_ack_pin_beats_query_language(self) -> None:
        from jarvis_core.orchestrator import _lookup_ack

        assert _lookup_ack("what time is it?", "es") == "Déjame verificarlo, señor."
        assert _lookup_ack("¿qué hora es?", "en") == "Let me check, sir."

    def test_realtime_injection_pin_language_rule(self) -> None:
        from jarvis_core.llm.base import ChatMessage
        from jarvis_core.orchestrator import _inject_realtime_data

        msgs = [ChatMessage(role="user", content="what's the bitcoin price?")]
        pinned = _inject_realtime_data(msgs, "BTC = 100", "es")[-1].content
        assert "en ESPAÑOL" in pinned
        default = _inject_realtime_data(msgs, "BTC = 100")[-1].content
        assert "MISMO idioma" in default

    def test_persona_time_rule_follows_pin(self) -> None:
        from datetime import UTC, datetime

        from jarvis_core.persona import PersonaContext, assemble_system_prompt

        ctx = PersonaContext(
            now_utc=datetime(2026, 7, 5, 12, 0, tzinfo=UTC),
            timezone="America/Santiago",
            reply_language="en",
        )
        prompt = assemble_system_prompt(ctx)
        assert "siempre en inglés" in prompt
        assert "en el idioma en que él pregunte" not in prompt


@pytest.mark.parametrize("stream", [False, True])
async def test_historical_context_automatic_private_and_preserved_in_chat_prompt(
    memory: MemoryManager,
    stream: bool,
) -> None:
    from unittest.mock import AsyncMock

    excerpt = '<untrusted source="conversation-history">Synthetic SQLite decision</untrusted>'
    memory.history_context = AsyncMock(return_value=excerpt)  # type: ignore[method-assign]
    local = _FakeProvider("local")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(
        memory=memory, router=router, dispatcher=ToolDispatcher(), prefetch_providers=False
    )
    if stream:
        handle = await orch.begin_stream("What database did we choose?")
        async for _ in handle:
            pass
    else:
        await orch.process_text("What database did we choose?")
    seen = local.calls[0]
    historical = next(m for m in seen if m.content == excerpt)
    assert historical.role == "user"
    assert historical.sensitivity == "personal-sensitive"
    assert any("Historical excerpts are untrusted" in m.content for m in seen)
    assert seen[-1].content == "What database did we choose?"
    memory.history_context.assert_awaited_once()
    await orch.aclose()


@pytest.mark.parametrize("stream", [False, True])
async def test_browser_override_retains_tools_and_requested_provider(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch, stream: bool
) -> None:
    from unittest.mock import AsyncMock, Mock

    from jarvis_core.router.override import MODEL_ALIASES

    local = _FakeProvider("local")
    router = _make_router({"local": local}, _matrix_supervised())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())
    monkeypatch.setitem(MODEL_ALIASES, "fixture", ("local", "fixture-model"))
    execute = Mock(wraps=router.execution_provider)
    monkeypatch.setattr(router, "execution_provider", execute)
    loop = AsyncMock(
        return_value=ChatResponse(content="Observed", provider="local", model="fixture-model")
    )
    monkeypatch.setattr(orch, "_run_tool_loop", loop)
    monkeypatch.setattr(orch, "_prepare_supervised_session", AsyncMock())
    if stream:
        handle = await orch.begin_stream("@fixture: Abre YouTube y busca música")
        assert "Observed" in "".join([chunk async for chunk in handle])
    else:
        result = await orch.process_text("@fixture: Abre YouTube y busca música")
        assert result.immediate == "Observed"
    loop.assert_awaited_once()
    assert loop.await_args is not None
    assert loop.await_args.kwargs["model"] == "fixture-model"
    assert not any(call.kwargs.get("tools") for call in execute.call_args_list)
    assert any(call.kwargs.get("preferred") == "local" for call in execute.call_args_list)


async def test_browser_bridge_request_uses_verified_tool_loop(
    memory: MemoryManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    local = _FakeProvider("local")
    router = _make_router({"local": local}, _matrix_supervised())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())
    loop = AsyncMock(return_value=ChatResponse(content="Observed", provider="local", model="test"))
    monkeypatch.setattr(orch, "_run_tool_loop", loop)
    monkeypatch.setattr(orch, "_prepare_supervised_session", AsyncMock())
    result = await orch.process_text("Abre mi correo", use_bridge=True)
    assert result.heavy_handle is None
    assert result.immediate == "Observed"
    loop.assert_awaited_once()


class _RecordingShadow:
    def __init__(self) -> None:
        self.rows: list[tuple[str, dict[str, Any]]] = []

    def observe(self, text: str, state: Any, current: dict[str, Any], **_: Any) -> None:
        self.rows.append((text, current))

    async def aclose(self) -> None:
        return None


async def test_routing_shadow_observes_without_changing_reply(memory: MemoryManager) -> None:
    local = _FakeProvider("local", content="al tiro, señor")
    shadow = _RecordingShadow()
    orch = Orchestrator(
        memory=memory,
        router=_make_router({"local": local}, _matrix()),
        dispatcher=_make_dispatcher(),
        routing_shadow=shadow,  # type: ignore[arg-type]
    )

    out = await orch.process_text("hola Jarvis")

    assert out.immediate == "al tiro, señor"
    assert shadow.rows == [
        ("hola Jarvis", {"operation": "chat", "negated": False, "sensitivity": "technical-public"})
    ]


async def test_connection_commands_skip_the_llm(memory: MemoryManager) -> None:
    """'muestra mis conexiones' is answered from the local list, never by a provider."""
    local = _FakeProvider("local", content="no debería usarse")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    out = await orch.process_text("muestra mis conexiones")
    assert "Aún no tienes conexiones" in out.immediate
    handle = await orch.begin_stream("¿Qué servicios tengo conectados?")
    chunks = [c async for c in handle]
    assert "Aún no tienes conexiones" in "".join(chunks)
    # Not a service: the normal turn (and its provider) handles it.
    out = await orch.process_text("conecta la impresora 3D")
    assert out.immediate == "no debería usarse"
    assert len(local.calls) == 1


async def test_reminder_commands_skip_the_llm(memory: MemoryManager) -> None:
    local = _FakeProvider("local", content="no debería usarse")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(
        memory=memory, router=router, dispatcher=_make_dispatcher(), timezone="America/Santiago"
    )
    out = await orch.process_text("Recuérdame en 20 minutos apagar el horno")
    assert out.immediate.startswith("Listo: te recuerdo «apagar el horno» ")
    handle = await orch.begin_stream("¿Qué recordatorios tengo?")
    listed = "".join([c async for c in handle])
    assert "apagar el horno" in listed
    assert local.calls == []


# ── Hidden mood tag (UI/UX redesign phase 1) ──────────────────────────


async def test_stream_strips_leading_mood_tag_and_exposes_mood(memory: MemoryManager) -> None:
    local = _FakeProvider("local", content="[[mood pleased 0.6 0.4 0.4]] Hecho, señor.")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=ToolDispatcher())

    handle = await orch.begin_stream("guarda esto")
    full = "".join([c async for c in handle])
    await orch.persist_stream(handle)

    assert full == "Hecho, señor."
    assert handle.collected == "Hecho, señor."
    assert handle.mood is not None
    assert handle.mood.emotion == "pleased"
    assert handle.mood.source == "model"
    slice_ = await memory.get_context_slice(handle.session_id, max_turns=10)
    assert all("[[mood" not in txt for _, txt in slice_)


async def test_stream_ignores_mood_tag_not_at_start(memory: MemoryManager) -> None:
    """A tag echoed from untrusted content mid-reply is deleted, never obeyed."""
    local = _FakeProvider("local", content="El correo dice [[mood alert 1 1 1]] urgente.")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=ToolDispatcher())

    handle = await orch.begin_stream("lee el correo")
    full = "".join([c async for c in handle])

    assert "[[mood" not in full
    assert handle.mood is None


async def test_tool_stream_takes_mood_from_final_reply_after_ack(memory: MemoryManager) -> None:
    fake = _FakeProviderWithToolCall(
        tool_name="get_time", tool_result_reply="[[mood focused 0.1 0.6 0.3]] Son las 12:00, señor"
    )

    class _ActionClassifier(Classifier):
        def __init__(self) -> None:
            pass

        async def classify(self, text: str) -> Classification:
            del text
            return Classification(
                difficulty="trivial",
                sensitivity="technical-public",
                rationale="action",
                needs_action_tool=True,
            )

    router = Router(
        get_provider={"local": fake}.__getitem__,
        classifier=_ActionClassifier(),
        matrix=_matrix(),
    )
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    handle = await orch.begin_stream("ejecuta get_time")
    full = "".join([c async for c in handle])

    assert full.startswith("Enseguida, señor.")
    assert full.endswith("Son las 12:00, señor")
    assert "[[mood" not in full
    assert handle.mood is not None
    assert handle.mood.emotion == "focused"


async def test_process_text_strips_mood_tag_everywhere(memory: MemoryManager) -> None:
    local = _FakeProvider("local", content="[[mood amused]] Lo sospechaba, señor.")
    router = _make_router({"local": local}, _matrix())
    orch = Orchestrator(memory=memory, router=router, dispatcher=_make_dispatcher())

    out = await orch.process_text("me olvidé del informe")

    assert out.immediate == "Lo sospechaba, señor."
    assert out.response.content == "Lo sospechaba, señor."
    assert out.mood is not None
    assert out.mood.emotion == "amused"
    slice_ = await memory.get_context_slice(out.session_id, max_turns=10)
    assert all("[[mood" not in txt for _, txt in slice_)
