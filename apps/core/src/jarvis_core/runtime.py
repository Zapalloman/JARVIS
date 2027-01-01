"""Shared memory and classifier construction for embedded clients and gateway."""

from __future__ import annotations

from collections.abc import Awaitable, Generator
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine

from jarvis_core.config import Settings
from jarvis_core.llm.registry import ProviderRegistry
from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import init_db, make_engine, make_sessionmaker
from jarvis_core.memory.episodic import EpisodicMemory
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder
from jarvis_core.router.classifier import Classifier, RequestClassifier, RuleBasedClassifier
from jarvis_core.router.jev_advisor import (
    JevRouter,
    RoutingShadow,
    build_jev_router,
    build_routing_shadow,
    resolve_jev_endpoint,
)
from jarvis_core.router.policy import RoutingMatrix


class MemoryCloser(Awaitable[None]):
    """Idempotent awaitable; constructing it never leaks an unawaited coroutine."""

    def __init__(self, engine: AsyncEngine, episodic: EpisodicMemory | None = None) -> None:
        self.engine = engine
        self.episodic = episodic
        self.closed = False

    async def aclose(self) -> None:
        if not self.closed:
            if self.episodic is not None:
                await self.episodic.close()
            await self.engine.dispose()
            self.closed = True

    def __await__(self) -> Generator[Any, None, None]:
        return self.aclose().__await__()


async def build_memory(settings: Settings, master_key: str) -> tuple[MemoryManager, MemoryCloser]:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    engine = make_engine(settings.resolved_database_url())
    try:
        await init_db(engine)
        cipher = MemoryCipher(master_key)
        # The old table remains untouched for rollback; runtime reads the new index.
        vec = LanceVectorStore(settings.resolved_lancedb_path(), StubEmbedder(), cipher)
        sm = make_sessionmaker(engine)
        episodic = None
        if settings.history_recall_enabled:
            database = engine.url.database
            episodic = EpisodicMemory(
                sm,
                settings.resolved_lancedb_path(),
                cipher,
                database_path=Path(database) if database and database != ":memory:" else None,
            )
            episodic.start()
        memory = MemoryManager(sm, vec, cipher, episodic=episodic)
        # Disabling automatic history must also disable hash-based tool recall.
        memory.history_disabled = not settings.history_recall_enabled
        return memory, MemoryCloser(engine, episodic)
    except BaseException:
        await engine.dispose()
        raise


def make_classifier(matrix: RoutingMatrix, registry: ProviderRegistry) -> RequestClassifier:
    if matrix.classifier_provider == "rule_based":
        return RuleBasedClassifier()
    if matrix.classifier_provider == "hybrid":
        from jarvis_core.router.semantic_classifier import HybridClassifier

        return HybridClassifier()
    meta = matrix.providers.get(matrix.classifier_provider)
    if meta is None or not meta.is_local:
        raise ValueError("The sensitivity classifier must be local (ADR 0004)")
    return Classifier(registry.get(matrix.classifier_provider), model=matrix.classifier_model)


def make_jev_router(settings: Settings) -> JevRouter | None:
    """Jev as live routing signal; ``None`` unless JARVIS_JEV_ROUTING and a key are set."""
    return build_jev_router(
        enabled=settings.jev_routing_enabled,
        endpoint=resolve_jev_endpoint(
            settings.typesafe_api_key, settings.openrouter_api_key, settings.opencode_api_key
        ),
        min_confidence=settings.jev_min_confidence,
    )


def make_routing_shadow(settings: Settings) -> RoutingShadow | None:
    """Jev shadow pilot; ``None`` unless JARVIS_JEV_SHADOW and a key are set."""
    return build_routing_shadow(
        enabled=settings.jev_shadow_enabled,
        endpoint=resolve_jev_endpoint(
            settings.typesafe_api_key, settings.openrouter_api_key, settings.opencode_api_key
        ),
        log_path=settings.jev_shadow_log,
    )
