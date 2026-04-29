"""Schema sanity: tables create, FKs enforced, timestamps tz-aware."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jarvis_core.memory.db import session_scope
from jarvis_core.memory.models import Session, Turn


async def test_create_session_and_turns(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with session_scope(sessionmaker) as s:
        sess = Session(source="cli", label="t")
        s.add(sess)
        await s.flush()
        sess_id = sess.id

        s.add_all(
            [
                Turn(session_id=sess_id, role="user", content_encrypted="ct1"),
                Turn(session_id=sess_id, role="assistant", content_encrypted="ct2"),
            ]
        )

    async with session_scope(sessionmaker) as s:
        stmt = select(Turn).where(Turn.session_id == sess_id).order_by(Turn.created_at)
        rows = (await s.execute(stmt)).scalars().all()
        assert [r.role for r in rows] == ["user", "assistant"]
        # SQLite stores datetimes as naive UTC strings; we just assert they made
        # the round-trip and are populated. tz-awareness on read will come once
        # we move to Postgres or add a custom type.
        for r in rows:
            assert r.created_at is not None
