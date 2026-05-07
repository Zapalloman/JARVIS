"""Vector store wrapper around LanceDB + a pluggable embedder.

The real embedder will come online in phase 1.3 (Ollama or hosted). For 1.2
we ship a deterministic stub so tests don't depend on a model server. The
`Embedder` Protocol lets us swap in a real one without touching call sites.

Privacy: raw text is encrypted before being written to the on-disk LanceDB
table, mirroring the SQLite policy. The vector itself remains in plaintext —
that's intrinsic to similarity search and the security model accounts for it
(ADR 0004 treats embeddings as biometric-adjacent only for voiceprints).
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import lancedb
import pyarrow as pa

from jarvis_core.memory.crypto import MemoryCipher

EMBED_DIM = 32
TABLE_NAME = "memory_chunks"


class Embedder(Protocol):
    """Anything that maps text → fixed-dim float vector."""

    @property
    def dim(self) -> int: ...

    def embed(self, text: str) -> list[float]: ...


class StubEmbedder:
    """Deterministic hash-based embedder. Same text → same vector, always.

    Not semantically meaningful — two synonyms produce unrelated vectors. Useful
    for shape tests and for end-to-end wiring before the real embedder lands.
    """

    def __init__(self, dim: int = EMBED_DIM) -> None:
        if dim <= 0 or dim > 64:
            raise ValueError("StubEmbedder dim must be in (0, 64]")
        self._dim = dim

    @property
    def dim(self) -> int:
        return self._dim

    def embed(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()  # 32 bytes
        # Repeat digest if dim > 32 so we can support up to 64.
        if self._dim > len(digest):
            digest = (digest + hashlib.sha256(digest).digest())[: self._dim]
        else:
            digest = digest[: self._dim]
        # Map bytes 0..255 → floats in [-1, 1).
        return [(b / 127.5) - 1.0 for b in digest]


def _schema(dim: int) -> pa.Schema:
    return pa.schema(
        [
            pa.field("id", pa.string()),
            pa.field("vector", pa.list_(pa.float32(), dim)),
            pa.field("payload_encrypted", pa.string()),
            pa.field("session_id", pa.string()),
            pa.field("role", pa.string()),
            pa.field("created_at", pa.string()),  # ISO 8601
        ]
    )


@dataclass(frozen=True)
class VectorHit:
    """One result from a vector search. `text` is already decrypted."""

    id: str
    text: str
    session_id: str
    role: str
    created_at: str
    distance: float


class LanceVectorStore:
    """Thin async wrapper over LanceDB.

    LanceDB itself is synchronous; we offload via `asyncio.to_thread` so we
    don't block the event loop. Keep the wrapper minimal — phase 1.2 only
    needs add + search.
    """

    def __init__(self, path: Path, embedder: Embedder, cipher: MemoryCipher) -> None:
        self._path = path
        self._embedder = embedder
        self._cipher = cipher
        self._schema = _schema(embedder.dim)
        self._table_cache: Any | None = None
        self._table_lock = asyncio.Lock()

    def _open_or_create_sync(self) -> Any:
        self._path.mkdir(parents=True, exist_ok=True)
        db = lancedb.connect(self._path)
        existing = db.list_tables()
        table_names: list[str] = getattr(existing, "tables", existing)
        if TABLE_NAME in table_names:
            return db.open_table(TABLE_NAME)
        return db.create_table(TABLE_NAME, schema=self._schema)

    async def _table(self) -> Any:
        # Cache the table handle: reopening on every call races when concurrent
        # add()s both observe `list_tables()` returning empty and then both try
        # to create. The lock guards first-time initialisation.
        if self._table_cache is not None:
            return self._table_cache
        async with self._table_lock:
            if self._table_cache is None:
                self._table_cache = await asyncio.to_thread(self._open_or_create_sync)
        return self._table_cache

    async def add(
        self,
        *,
        id: str,
        text: str,
        session_id: str,
        role: str,
        created_at: str,
    ) -> None:
        vec = self._embedder.embed(text)
        row = {
            "id": id,
            "vector": vec,
            "payload_encrypted": self._cipher.encrypt(text),
            "session_id": session_id,
            "role": role,
            "created_at": created_at,
        }
        tbl = await self._table()
        await asyncio.to_thread(tbl.add, [row])

    async def search(self, query: str, k: int = 5) -> list[VectorHit]:
        vec = self._embedder.embed(query)
        tbl = await self._table()
        rows = await asyncio.to_thread(lambda: tbl.search(vec).limit(k).to_list())
        hits: list[VectorHit] = []
        for r in rows:
            hits.append(
                VectorHit(
                    id=str(r["id"]),
                    text=self._cipher.decrypt(str(r["payload_encrypted"])),
                    session_id=str(r["session_id"]),
                    role=str(r["role"]),
                    created_at=str(r["created_at"]),
                    distance=float(r.get("_distance", 0.0)),
                )
            )
        return hits

    async def count(self) -> int:
        tbl = await self._table()
        return int(await asyncio.to_thread(tbl.count_rows))
