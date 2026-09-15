"""High-level facade over structured + vector memory.

Call sites should never import models/db/vector directly — they go through
`MemoryManager`. This keeps encryption, hashing, and dual-write (SQL + vector)
consistent in one place.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import session_scope
from jarvis_core.memory.models import AuditLog, Fact, Session, ToolCall, Turn
from jarvis_core.memory.vector import LanceVectorStore, VectorHit

if TYPE_CHECKING:
    from jarvis_core.memory.episodic import EpisodicMemory


@dataclass(frozen=True)
class RecallHit:
    """Hydrated recall result combining vector hit + (optional) SQL row."""

    turn_id: str
    session_id: str
    role: str
    text: str
    created_at: str
    distance: float


def _sha256_hex(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


class MemoryManager:
    """Facade for the rest of the codebase."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        vector_store: LanceVectorStore,
        cipher: MemoryCipher,
        *,
        episodic: EpisodicMemory | None = None,
    ) -> None:
        self._sm = sessionmaker
        self._vec = vector_store
        self._cipher = cipher
        self.episodic = episodic
        self.history_disabled = False
        from jarvis_core.memory.preferences import PreferenceStore

        self.preferences = PreferenceStore(sessionmaker, cipher)

    # ── Sessions ────────────────────────────────────────────────────
    async def start_session(self, source: str = "cli", label: str | None = None) -> Session:
        async with session_scope(self._sm) as s:
            row = Session(source=source, label=label)
            s.add(row)
            await s.flush()
            await s.refresh(row)
            return row

    async def end_session(self, session_id: str) -> None:
        async with session_scope(self._sm) as s:
            row = await s.get(Session, session_id)
            if row is not None:
                row.ended_at = datetime.now(UTC)

    # ── Turns ───────────────────────────────────────────────────────
    async def add_turn(
        self,
        *,
        session_id: str,
        role: str,
        content: str,
        token_count: int | None = None,
    ) -> Turn:
        """Encrypt + persist + index. Returns the SQL row (content stays encrypted)."""
        encrypted = self._cipher.encrypt(content)
        async with session_scope(self._sm) as s:
            row = Turn(
                session_id=session_id,
                role=role,
                content_encrypted=encrypted,
                token_count=token_count,
            )
            s.add(row)
            await s.flush()
            await s.refresh(row)
            turn_id = row.id
            created_at_iso = row.created_at.isoformat()

        # Preference operations have their own authoritative store; never index
        # old values or confirmations that could resurrect an updated/forgotten fact.
        if role.startswith("memory_"):
            return row

        if self.history_disabled:
            return row
        if self.episodic is not None:
            self.episodic.notify()
        else:
            # Legacy/test store; a derived index outage must not lose a SQL turn.
            try:
                await self._vec.add(
                    id=turn_id,
                    text=content,
                    session_id=session_id,
                    role=role,
                    created_at=created_at_iso,
                )
            except Exception as exc:
                logging.getLogger(__name__).warning(
                    "Legacy indexing failed (%s); turn persisted in SQL",
                    type(exc).__name__,
                )
        return row

    def decrypt_turn(self, turn: Turn) -> str:
        """Decrypt a turn's content. Raises on tamper / wrong key."""
        return self._cipher.decrypt(turn.content_encrypted)

    async def get_context_slice(
        self, session_id: str, *, max_turns: int = 20
    ) -> list[tuple[Turn, str]]:
        """Return the last `max_turns` of a session, oldest-first, with decrypted text."""
        async with session_scope(self._sm) as s:
            stmt = (
                select(Turn)
                .where(
                    Turn.session_id == session_id,
                    Turn.role.in_(["user", "assistant", "tool", "system"]),
                )
                .order_by(Turn.created_at.desc())
                .limit(max_turns)
            )
            res = await s.execute(stmt)
            rows = list(res.scalars().all())
        rows.reverse()
        return [(t, self._cipher.decrypt(t.content_encrypted)) for t in rows]

    # ── Recall (vector) ────────────────────────────────────────────
    async def recall(self, query: str, k: int = 5) -> list[RecallHit]:
        if self.history_disabled:
            return []
        if self.episodic is not None:
            rows = await self.episodic.search(query, k=k)
            return [
                RecallHit(
                    **{
                        key: row[key]
                        for key in (
                            "turn_id",
                            "session_id",
                            "role",
                            "text",
                            "created_at",
                            "distance",
                        )
                    }
                )
                for row in rows
            ]
        hits: list[VectorHit] = await self._vec.search(query, k=k)
        return [
            RecallHit(
                turn_id=h.id,
                session_id=h.session_id,
                role=h.role,
                text=h.text,
                created_at=h.created_at,
                distance=h.distance,
            )
            for h in hits
            if not h.role.startswith("memory_")
        ]

    async def history_context(
        self,
        query: str,
        exclude_ids: set[str],
        timezone: str | None = None,
    ) -> str:
        if self.episodic is None:
            return ""
        return await self.episodic.context(query, exclude_ids, timezone)

    # ── Facts ──────────────────────────────────────────────────────
    async def upsert_fact(
        self, key: str, value: str, *, scope: str = "user", source: str | None = None
    ) -> Fact:
        encrypted = self._cipher.encrypt(value)
        async with session_scope(self._sm) as s:
            stmt = select(Fact).where(Fact.key == key, Fact.scope == scope)
            existing = (await s.execute(stmt)).scalar_one_or_none()
            if existing is None:
                row = Fact(key=key, value_encrypted=encrypted, scope=scope, source=source)
                s.add(row)
                await s.flush()
                await s.refresh(row)
                return row
            existing.value_encrypted = encrypted
            if source is not None:
                existing.source = source
            await s.flush()
            await s.refresh(existing)
            return existing

    async def get_fact(self, key: str, *, scope: str = "user") -> str | None:
        async with session_scope(self._sm) as s:
            stmt = select(Fact).where(Fact.key == key, Fact.scope == scope)
            row = (await s.execute(stmt)).scalar_one_or_none()
            if row is None:
                return None
            return self._cipher.decrypt(row.value_encrypted)

    # ── Audit ──────────────────────────────────────────────────────
    async def audit(
        self,
        *,
        kind: str,
        provider: str | None = None,
        sensitivity: str | None = None,
        consent: str | None = None,
        payload: str | None = None,
        response: str | None = None,
        detail: str | None = None,
    ) -> AuditLog:
        """Append an audit record. We store hashes of payload/response, not content."""
        async with session_scope(self._sm) as s:
            row = AuditLog(
                kind=kind,
                provider=provider,
                sensitivity=sensitivity,
                consent=consent,
                payload_hash=_sha256_hex(payload) if payload is not None else None,
                response_hash=_sha256_hex(response) if response is not None else None,
                detail=detail,
            )
            s.add(row)
            await s.flush()
            await s.refresh(row)
            return row

    # ── Tool calls ─────────────────────────────────────────────────
    async def record_tool_call(
        self,
        *,
        tool_name: str,
        args_json: str,
        result_json: str | None = None,
        status: str = "ok",
        session_id: str | None = None,
        duration_ms: int | None = None,
    ) -> ToolCall:
        async with session_scope(self._sm) as s:
            row = ToolCall(
                session_id=session_id,
                tool_name=tool_name,
                args_json=args_json,
                result_json=result_json,
                status=status,
                duration_ms=duration_ms,
            )
            s.add(row)
            await s.flush()
            await s.refresh(row)
            return row
