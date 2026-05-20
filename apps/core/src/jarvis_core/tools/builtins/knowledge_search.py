"""KnowledgeSearchTool — semantic search over ingested documents.

Queries the KnowledgeStore (separate LanceDB table) and returns the top-k
matching chunks with source attribution. sensitivity = "safe".
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.memory.knowledge import KnowledgeStore
from jarvis_core.tools.base import Tool, ToolContext, ToolError


class KnowledgeSearchArgs(BaseModel):
    query: str = Field(..., min_length=1, description="Natural-language query.")
    k: int = Field(default=5, ge=1, le=20, description="Number of chunks to return.")


class KnowledgeSearchTool(Tool[KnowledgeSearchArgs, list[dict[str, Any]]]):
    """Search ingested documents for chunks relevant to the query.

    Returns up to k results with text, source path, and relevance distance.
    """

    name = "knowledge_search"
    description = (
        "READ-ONLY semantic search over documents, notes, and PDFs that the "
        "user has previously ingested with `jarvis ingest`. Returns matching "
        "text chunks with source attribution. This tool ONLY READS — it does "
        "NOT write, save, or create anything. To save or write a new note, "
        "use `file_write` instead."
    )
    args_schema = KnowledgeSearchArgs
    sensitivity = "safe"

    def __init__(self, store: KnowledgeStore) -> None:
        self._store = store

    async def execute(self, args: KnowledgeSearchArgs, ctx: ToolContext) -> list[dict[str, Any]]:
        del ctx
        try:
            hits = await self._store.search(args.query, k=args.k)
        except Exception as exc:
            raise ToolError(f"Knowledge search failed: {exc}") from exc

        return [
            {
                "text": h.text,
                "source": h.source_path,
                "chunk_index": h.chunk_index,
                "doc_id": h.doc_id,
                "distance": h.distance,
            }
            for h in hits
        ]
