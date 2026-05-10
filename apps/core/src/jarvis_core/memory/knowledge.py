"""KnowledgeStore — LanceDB table for ingested document chunks.

Separate from the conversation-memory LanceVectorStore so that:
  1. The embedder dimension can differ (384 for SentenceTransformer vs 32 stub).
  2. Knowledge chunks carry document-specific metadata (source path, chunk index).
  3. Conversation memory and knowledge retrieval can be scaled independently.

If the on-disk table was created with a different dimension than the current
embedder, `_open_or_create_sync` raises `ValueError` with a clear message.
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import lancedb
import pyarrow as pa

from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.vector import Embedder

_TABLE_NAME = "knowledge_chunks"


def _schema(dim: int) -> pa.Schema:
    return pa.schema(
        [
            pa.field("id", pa.string()),
            pa.field("vector", pa.list_(pa.float32(), dim)),
            pa.field("text_encrypted", pa.string()),
            pa.field("source_path", pa.string()),
            pa.field("doc_id", pa.string()),
            pa.field("chunk_index", pa.int32()),
            pa.field("ingested_at", pa.string()),
        ]
    )


@dataclass(frozen=True)
class KnowledgeHit:
    id: str
    text: str
    source_path: str
    doc_id: str
    chunk_index: int
    ingested_at: str
    distance: float


class KnowledgeStore:
    """Async wrapper over a LanceDB table for document chunks.

    Call `add_chunk` for each chunk from the ingest pipeline.
    Call `search` to retrieve top-k semantically similar chunks.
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
        if _TABLE_NAME in table_names:
            tbl = db.open_table(_TABLE_NAME)
            # Validate dim matches (avoids silent bad results)
            actual_dim = tbl.schema.field("vector").type.list_size
            expected_dim = self._embedder.dim
            if actual_dim != expected_dim:
                raise ValueError(
                    f"KnowledgeStore table was created with vector dim={actual_dim} "
                    f"but current embedder has dim={expected_dim}. "
                    f"Delete {self._path / _TABLE_NAME!s} to re-index with the new model."
                )
            return tbl
        return db.create_table(_TABLE_NAME, schema=self._schema)

    async def _table(self) -> Any:
        if self._table_cache is not None:
            return self._table_cache
        async with self._table_lock:
            if self._table_cache is None:
                self._table_cache = await asyncio.to_thread(self._open_or_create_sync)
        return self._table_cache

    @staticmethod
    def _chunk_id(doc_id: str, chunk_index: int) -> str:
        digest = hashlib.sha256(f"{doc_id}:{chunk_index}".encode()).hexdigest()[:16]
        return f"kc_{digest}"

    async def add_chunk(
        self,
        *,
        text: str,
        source_path: str,
        doc_id: str,
        chunk_index: int,
    ) -> str:
        chunk_id = self._chunk_id(doc_id, chunk_index)
        vec = self._embedder.embed(text)
        now = datetime.now(UTC).isoformat()
        row = {
            "id": chunk_id,
            "vector": vec,
            "text_encrypted": self._cipher.encrypt(text),
            "source_path": source_path,
            "doc_id": doc_id,
            "chunk_index": chunk_index,
            "ingested_at": now,
        }
        tbl = await self._table()
        await asyncio.to_thread(tbl.add, [row])
        return chunk_id

    async def search(self, query: str, k: int = 5) -> list[KnowledgeHit]:
        vec = self._embedder.embed(query)
        tbl = await self._table()
        rows = await asyncio.to_thread(lambda: tbl.search(vec).limit(k).to_list())
        hits: list[KnowledgeHit] = []
        for r in rows:
            hits.append(
                KnowledgeHit(
                    id=str(r["id"]),
                    text=self._cipher.decrypt(str(r["text_encrypted"])),
                    source_path=str(r["source_path"]),
                    doc_id=str(r["doc_id"]),
                    chunk_index=int(r["chunk_index"]),
                    ingested_at=str(r["ingested_at"]),
                    distance=float(r.get("_distance", 0.0)),
                )
            )
        return hits

    async def count(self) -> int:
        tbl = await self._table()
        return int(await asyncio.to_thread(tbl.count_rows))

    async def delete_doc(self, doc_id: str) -> None:
        tbl = await self._table()
        await asyncio.to_thread(tbl.delete, f"doc_id = '{doc_id}'")
