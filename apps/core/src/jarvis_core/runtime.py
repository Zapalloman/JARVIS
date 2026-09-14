"""Shared memory and classifier construction for embedded clients and gateway."""

from __future__ import annotations

from collections.abc import Awaitable, Generator
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine

from jarvis_core.config import Settings
from jarvis_core.llm.registry import ProviderRegistry
from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import init_db, make_engine, make_sessionmaker
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder
from jarvis_core.router.classifier import Classifier, RequestClassifier, RuleBasedClassifier
from jarvis_core.router.policy import RoutingMatrix


class MemoryCloser(Awaitable[None]):
    """Idempotent awaitable; constructing it never leaks an unawaited coroutine."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self.closed = False

    async def aclose(self) -> None:
        if not self.closed:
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
        # Historical semantic indexing is a separate versioned migration.
        vec = LanceVectorStore(settings.resolved_lancedb_path(), StubEmbedder(), cipher)
        return MemoryManager(make_sessionmaker(engine), vec, cipher), MemoryCloser(engine)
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
