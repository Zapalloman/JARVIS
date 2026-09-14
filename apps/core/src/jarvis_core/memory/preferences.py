"""Explicit, encrypted owner preferences over the existing Fact store.

Only the conversation boundary writes this namespace. LLM/external tool output
is never an authority. SQLite serializes writes before reads; the partial unique
index also protects concurrent clients. Payload format v1 preserves provenance.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import session_scope
from jarvis_core.memory.models import Fact

MAX_PREFERENCES = 20  # per scope; at most 40 bounded values in a prompt


@dataclass(frozen=True)
class Preference:
    id: str
    label: str
    value: str
    scope: str
    source_turn_id: str | None
    updated_at: str
    version: int


class PreferenceStore:
    def __init__(self, sm: async_sessionmaker[AsyncSession], cipher: MemoryCipher) -> None:
        self._sm, self._cipher = sm, cipher

    @staticmethod
    def _scope(session_id: str | None) -> str:
        return "preference:user" if session_id is None else f"preference:session:{session_id}"

    def _payload(self, row: Fact) -> dict[str, Any]:
        payload = json.loads(self._cipher.decrypt(row.value_encrypted))
        if payload.get("schema") != 1:
            raise ValueError("Unsupported preference schema; refusing to overwrite")
        return cast(dict[str, Any], payload)

    def _view(self, row: Fact) -> Preference | None:
        payload = self._payload(row)
        if not payload["active"]:
            return None
        return Preference(
            row.id,
            payload["label"],
            payload["value"],
            row.scope,
            row.source,
            row.updated_at.isoformat(),
            payload["version"],
        )

    async def list(self, session_id: str) -> list[Preference]:
        async with session_scope(self._sm) as s:
            rows = (
                await s.scalars(
                    select(Fact)
                    .where(Fact.scope.in_([self._scope(None), self._scope(session_id)]))
                    .order_by(Fact.updated_at, Fact.id)
                )
            ).all()
            return [view for row in rows if (view := self._view(row)) is not None]

    async def remember(
        self,
        *,
        label: str,
        value: str,
        source_turn_id: str,
        session_id: str | None = None,
        preference_id: str | None = None,
    ) -> Preference:
        label, value = label.strip(), value.strip()
        if not 1 <= len(label) <= 80 or not 1 <= len(value) <= 500:
            raise ValueError("Use a label of 1-80 characters and a preference of 1-500 characters")
        scope = self._scope(session_id)
        normalized = " ".join(unicodedata.normalize("NFKC", label).casefold().split())
        key = hashlib.sha256(normalized.encode()).hexdigest()
        async with session_scope(self._sm) as s:
            await s.execute(text("BEGIN IMMEDIATE"))
            if preference_id:
                row = await s.get(Fact, preference_id)
                if row is None or row.scope != scope or self._view(row) is None:
                    raise ValueError("The preference is no longer active in this scope")
                # Keep the original identity/label when correcting a preference.
                label = self._payload(row)["label"]
            else:
                row = await s.scalar(select(Fact).where(Fact.key == key, Fact.scope == scope))
            version = self._payload(row)["version"] + 1 if row else 1
            if row is None or self._view(row) is None:
                rows = (await s.scalars(select(Fact).where(Fact.scope == scope))).all()
                if sum(self._view(f) is not None for f in rows) >= MAX_PREFERENCES:
                    raise ValueError("Preference limit reached; update or forget an existing one")
            if row is None:
                row = Fact(key=key, scope=scope)
                s.add(row)
            row.value_encrypted = self._cipher.encrypt(
                json.dumps(
                    {
                        "schema": 1,
                        "active": True,
                        "label": label,
                        "value": value,
                        "version": version,
                    },
                    ensure_ascii=False,
                )
            )
            row.source = source_turn_id
            row.updated_at = datetime.now(UTC)
            await s.flush()
            view = self._view(row)
            assert view is not None
            return view

    async def forget(self, preference_id: str, *, session_id: str) -> None:
        async with session_scope(self._sm) as s:
            await s.execute(text("BEGIN IMMEDIATE"))
            row = await s.get(Fact, preference_id)
            if row is None or row.scope not in (self._scope(None), self._scope(session_id)):
                raise ValueError("Unknown preference")
            payload = self._payload(row)
            row.value_encrypted = self._cipher.encrypt(
                json.dumps(
                    {
                        "schema": 1,
                        "active": False,
                        "version": payload["version"] + 1,
                    }
                )
            )
            row.source = None
            row.updated_at = datetime.now(UTC)

    async def context(self, session_id: str) -> str:
        preferences = await self.list(session_id)
        if not preferences:
            return ""
        # JSON escapes strings; it is embedded as a separate data message, never
        # interpolated into persona instructions. No tool permission is implied.
        return json.dumps([asdict(p) for p in preferences], ensure_ascii=False)
