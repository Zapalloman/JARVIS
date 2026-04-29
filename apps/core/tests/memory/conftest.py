"""Memory-layer test fixtures.

Each test gets its own SQLite file + LanceDB dir under `tmp_path` so tests are
fully isolated and parallel-safe.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import init_db, make_engine, make_sessionmaker
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder


@pytest.fixture
def master_key() -> str:
    return secrets.token_urlsafe(48)


@pytest.fixture
def cipher(master_key: str) -> MemoryCipher:
    return MemoryCipher(master_key)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "jarvis-test.db"


@pytest.fixture
def db_url(db_path: Path) -> str:
    return f"sqlite+aiosqlite:///{db_path.as_posix()}"


@pytest.fixture
def lancedb_path(tmp_path: Path) -> Path:
    return tmp_path / "lancedb"


@pytest_asyncio.fixture
async def sessionmaker(db_url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = make_engine(db_url)
    await init_db(engine)
    sm = make_sessionmaker(engine)
    try:
        yield sm
    finally:
        await engine.dispose()


@pytest.fixture
def vector_store(lancedb_path: Path, cipher: MemoryCipher) -> LanceVectorStore:
    return LanceVectorStore(lancedb_path, StubEmbedder(), cipher)


@pytest.fixture
def manager(
    sessionmaker: async_sessionmaker[AsyncSession],
    vector_store: LanceVectorStore,
    cipher: MemoryCipher,
) -> MemoryManager:
    return MemoryManager(sessionmaker, vector_store, cipher)
