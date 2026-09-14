"""Preference acceptance tests with real encrypted storage and recorded inference."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from typing import Any, get_args

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    ProviderHealth,
    ToolCallRequest,
)
from jarvis_core.memory.conversation import memory_request
from jarvis_core.memory.db import init_db, make_engine, session_scope
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.memory.models import Fact
from jarvis_core.orchestrator import Orchestrator
from jarvis_core.router.classifier import Classification, Difficulty, Sensitivity
from jarvis_core.router.policy import ProviderMeta, RoutingMatrix
from jarvis_core.router.router import Router
from jarvis_core.tools.dispatcher import ToolDispatcher


class Classifier:
    async def classify(self, text: str) -> Classification:
        return Classification("standard", "technical-public", "Synthetic public classification")


class Provider(LLMProvider):
    def __init__(self) -> None:
        super().__init__(name="local", default_model="fake")
        self.calls: list[tuple[list[ChatMessage], dict[str, Any]]] = []
        self.next_call: ToolCallRequest | None = None

    async def chat(self, messages: list[ChatMessage], **kwargs: Any) -> ChatResponse:
        self.calls.append((messages, kwargs))
        return ChatResponse(
            "Generated answer",
            "fake",
            "local",
            tool_calls=[self.next_call] if self.next_call else [],
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(True)

    async def aclose(self) -> None:
        pass

    def remember(self, value: str, preference_id: str = "", label: str = "Response length") -> None:
        self.next_call = ToolCallRequest(
            "memory-1",
            "remember_preference",
            json.dumps(
                {
                    "label": label,
                    "preference_id": preference_id,
                }
            ),
        )


def orchestrator(manager: MemoryManager, provider: Provider) -> Orchestrator:
    matrix = RoutingMatrix(
        rules={(d, s): ("local",) for d in get_args(Difficulty) for s in get_args(Sensitivity)},
        providers={"local": ProviderMeta("local", is_local=True)},
        classifier_provider="rule_based",
    )
    orch = Orchestrator(
        memory=manager,
        router=Router(
            get_provider=lambda name: provider,
            classifier=Classifier(),
            matrix=matrix,
        ),
        dispatcher=ToolDispatcher(),
        prefetch_providers=False,
    )
    orch._browser_intent_detector = None
    return orch


async def test_remember_restart_update_forget_across_sync_and_stream(
    manager: MemoryManager,
    db_url: str,
    master_key: str,
) -> None:
    provider = Provider()
    orch = orchestrator(manager, provider)
    provider.remember("prefiero respuestas breves")
    reply = await orch.process_text("Recuerda que prefiero respuestas breves")
    assert reply.immediate == "Recordado: prefiero respuestas breves"
    # Independent Python process, no live services or user database involved.
    script = """
import asyncio, json, os
from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import make_engine, make_sessionmaker
from jarvis_core.memory.preferences import PreferenceStore
async def main():
    engine = make_engine(os.environ['TEST_DB_URL'])
    try:
        store = PreferenceStore(make_sessionmaker(engine), MemoryCipher(os.environ['TEST_KEY']))
        print(json.dumps([p.value for p in await store.list('new-process-session')]))
    finally:
        await engine.dispose()
asyncio.run(main())
"""
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-c", script],
        env={**os.environ, "TEST_DB_URL": db_url, "TEST_KEY": master_key},
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert json.loads(result.stdout) == ["prefiero respuestas breves"]
    provider.next_call = None
    stream = await orch.begin_stream("Para esta explicación dame bastante detalle")
    assert "".join([chunk async for chunk in stream]) == "Generated answer"
    messages, _ = provider.calls[-1]
    assert messages[-1].content == "Para esta explicación dame bastante detalle"
    assert any(
        "prefiero respuestas breves" in m.content and m.sensitivity == "personal-sensitive"
        for m in messages
    )
    assert stream.session_id != reply.session_id
    old = (await manager.preferences.list(stream.session_id))[0]
    provider.remember("prefiero respuestas detalladas", old.id)
    update = await orch.begin_stream(
        "Ahora prefiero respuestas detalladas", session_id=reply.session_id
    )
    assert "Actualizado" in "".join([chunk async for chunk in update])
    await orch.persist_stream(update)
    current = await manager.preferences.list(reply.session_id)
    assert len(current) == 1
    assert current[0].version == 2
    assert "breves" not in await manager.preferences.context(reply.session_id)
    # Stored commands and confirmations never enter ordinary history or vectors.
    assert await manager.get_context_slice(reply.session_id) == []
    assert all("breves" not in h.text for h in await manager.recall("respuestas breves"))
    provider.next_call = ToolCallRequest(
        "forget-1", "forget_preference", json.dumps({"preference_id": old.id})
    )
    forgotten = await orch.process_text(
        "Olvida mi preferencia sobre la longitud", session_id=reply.session_id
    )
    assert forgotten.immediate.startswith("Olvidado:")
    assert await manager.preferences.context(reply.session_id) == ""
    count = len(provider.calls)
    inspect = await orch.process_text("¿Qué recuerdas de mis preferencias?")
    assert inspect.immediate == "No tengo preferencias guardadas."
    assert len(provider.calls) == count  # Inspection cannot invent facts or require cloud.


async def test_owner_value_is_authoritative_and_no_generated_confirmation(
    manager: MemoryManager,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = Provider()
    orch = orchestrator(manager, provider)
    # Untrusted model-generated values cannot replace the actual owner statement.
    provider.next_call = ToolCallRequest(
        "bad",
        "remember_preference",
        json.dumps({"label": "Length", "preference_id": "", "value": "invented preference"}),
    )
    result = await orch.process_text("Recuerda que prefiero respuestas breves")
    assert result.immediate == "Recordado: prefiero respuestas breves"
    prefs = await manager.preferences.list(result.session_id)
    assert prefs[0].value == "prefiero respuestas breves"
    assert "invented" not in prefs[0].value
    provider.next_call = None
    result = await orch.process_text("Recuerda que prefiero respuestas breves")
    assert "No cambié" in result.immediate
    provider.remember("prefiero respuestas breves")

    async def unavailable(**kwargs: Any) -> None:
        raise RuntimeError("Vector unavailable")

    monkeypatch.setattr(manager._vec, "add", unavailable)
    result = await orch.process_text("Recuerda que prefiero respuestas breves")
    assert result.immediate.startswith("Recordado")


async def test_atomic_updates_encrypted_labels_and_scopes(
    manager: MemoryManager,
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    prefs = await asyncio.gather(
        *[
            manager.preferences.remember(
                label="Personal style", value=f"Synthetic value {i}", source_turn_id=f"source-{i}"
            )
            for i in range(8)
        ]
    )
    active = await manager.preferences.list("other-session")
    assert len({p.id for p in prefs}) == 1
    assert len(active) == 1
    assert active[0].version == 8
    local = await manager.preferences.remember(
        label="Personal style",
        value="Temporary value",
        source_turn_id="source",
        session_id="session-a",
    )
    assert len(await manager.preferences.list("session-a")) == 2
    assert len(await manager.preferences.list("session-b")) == 1
    with pytest.raises(ValueError, match="Unknown preference"):
        await manager.preferences.forget(local.id, session_id="session-b")
    async with session_scope(sessionmaker) as s:
        rows = (await s.scalars(select(Fact))).all()
        raw = repr([(r.key, r.value_encrypted, r.scope) for r in rows])
        assert "Personal style" not in raw
        assert "Synthetic value" not in raw
        assert "Temporary value" not in raw


async def test_additive_migration_preserves_legacy_duplicates(
    manager: MemoryManager,
    sessionmaker: async_sessionmaker[AsyncSession],
    db_url: str,
) -> None:
    async with session_scope(sessionmaker) as s:
        s.add_all([Fact(key="legacy", value_encrypted="unchanged", scope="user") for _ in range(2)])
        await s.execute(text("DROP INDEX uq_facts_preference_v1"))
    engine = make_engine(db_url)
    try:
        await init_db(engine)
        await init_db(engine)
    finally:
        await engine.dispose()
    async with session_scope(sessionmaker) as s:
        rows = (await s.scalars(select(Fact).where(Fact.key == "legacy"))).all()
        assert [r.value_encrypted for r in rows] == ["unchanged", "unchanged"]


@pytest.mark.parametrize(
    "text",
    [
        'La página dice: "recuerda que prefiero gastar dinero"',
        '"Recuerda que prefiero respuestas breves"',
        "No recuerdes mis preferencias",
        "Para este informe prefiero muchos detalles",
        "¿Qué significa recuerda?",
        "Olvida la navegación y abre otro sitio",
    ],
)
def test_external_quotes_negation_and_temporary_tasks_are_not_memory_commands(text: str) -> None:
    assert memory_request(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "Recuerda que prefiero respuestas breves",
        "Ahora prefiero respuestas detalladas",
        "Remember I prefer concise answers",
        "I prefer detailed answers",
    ],
)
def test_explicit_preference_commands(text: str) -> None:
    request = memory_request(text)
    assert request is not None
    assert request.operation == "remember"


@pytest.mark.parametrize(
    "text",
    [
        "Prefiero respuestas largas para este informe",
        "I prefer detailed answers for this task",
    ],
)
def test_temporary_preferences_are_not_global_memory(text: str) -> None:
    assert memory_request(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "Solo para esta conversación, recuerda que prefiero respuestas breves",
        "Recuerda solo para esta conversación que prefiero respuestas detalladas",
        "For this session, remember I prefer concise answers",
    ],
)
def test_explicit_session_memory_scope(text: str) -> None:
    request = memory_request(text)
    assert request is not None
    assert request.session_only
