"""IngestPipeline — orchestrates file loading, chunking, and storing.

Usage:
    pipeline = IngestPipeline(store=knowledge_store, chunk_size=400, overlap=80)
    result = await pipeline.run(Path("~/notes"))   # directory or single file
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from jarvis_core.ingest.chunker import chunk_text
from jarvis_core.ingest.loader import load_file, walk_directory
from jarvis_core.memory.knowledge import KnowledgeStore
from jarvis_core.tools.base import ToolError


@dataclass
class IngestResult:
    """Summary returned by `IngestPipeline.run`."""

    files_processed: int = 0
    chunks_stored: int = 0
    files_skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class IngestPipeline:
    """Walk a path, load each file, split into chunks, and store in KnowledgeStore."""

    def __init__(
        self,
        store: KnowledgeStore,
        chunk_size: int = 400,
        overlap: int = 80,
    ) -> None:
        self._store = store
        self._chunk_size = chunk_size
        self._overlap = overlap

    @staticmethod
    def _doc_id(path: Path) -> str:
        """Stable ID for a file — based on its absolute resolved path."""
        return hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:16]

    async def run(self, path: Path) -> IngestResult:
        """Ingest a file or directory tree. Returns a summary."""
        import asyncio

        resolved = await asyncio.to_thread(lambda: path.expanduser().resolve())
        result = IngestResult()

        is_dir = await asyncio.to_thread(resolved.is_dir)
        is_file = await asyncio.to_thread(resolved.is_file)

        if is_dir:
            files = await asyncio.to_thread(walk_directory, resolved)
        elif is_file:
            files = [resolved]
        else:
            raise ToolError(f"Path does not exist: {resolved}")

        for file_path in files:
            try:
                await self._ingest_file(file_path, result)
            except ToolError as exc:
                result.errors.append(f"{file_path.name}: {exc}")
            except Exception as exc:
                result.errors.append(f"{file_path.name}: unexpected error — {exc}")

        return result

    async def _ingest_file(self, path: Path, result: IngestResult) -> None:
        text = load_file(path)
        chunks = chunk_text(text, chunk_size=self._chunk_size, overlap=self._overlap)

        if not chunks:
            result.files_skipped.append(str(path))
            return

        doc_id = self._doc_id(path)
        source_path = str(path)

        # Delete any previously ingested version of this file before re-indexing.
        await self._store.delete_doc(doc_id)

        for idx, chunk in enumerate(chunks):
            await self._store.add_chunk(
                text=chunk,
                source_path=source_path,
                doc_id=doc_id,
                chunk_index=idx,
            )

        result.files_processed += 1
        result.chunks_stored += len(chunks)
