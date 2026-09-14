"""Async SQLAlchemy engine + session factory + bootstrap.

We use the async API (`sqlalchemy.ext.asyncio`) backed by `aiosqlite`.
`init_db` creates missing tables and applies the additive preference namespace
index migration. Existing facts and encrypted turn contents are not rewritten.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from jarvis_core.memory.models import PREFERENCE_INDEX, Base


def _ensure_sqlite_dir(database_url: str) -> None:
    """If the URL points to a SQLite file, create its parent directory."""
    prefix = "sqlite+aiosqlite:///"
    if not database_url.startswith(prefix):
        return
    raw = database_url[len(prefix) :]
    if raw == ":memory:" or raw.startswith(":memory:"):
        return
    Path(raw).parent.mkdir(parents=True, exist_ok=True)


def make_engine(database_url: str, *, echo: bool = False) -> AsyncEngine:
    """Build an async engine. Side effect: creates the SQLite parent dir."""
    _ensure_sqlite_dir(database_url)
    return create_async_engine(database_url, echo=echo, future=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db(engine: AsyncEngine) -> None:
    """Create all tables if they don't exist."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # create_all skips indexes on existing tables. Explicit, idempotent
        # additive migration for databases created before persistent preferences.
        await conn.run_sync(lambda sync: PREFERENCE_INDEX.create(sync, checkfirst=True))


@asynccontextmanager
async def session_scope(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Open a session, commit on success, rollback on error, always close."""
    session = sessionmaker()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()
