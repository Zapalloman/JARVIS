"""Tests for Phase 3e: ingest pipeline, knowledge store, KnowledgeSearchTool.

All tests use StubEmbedder so no sentence-transformers / torch is needed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from jarvis_core.ingest.chunker import chunk_text
from jarvis_core.ingest.loader import load_file, walk_directory
from jarvis_core.ingest.pipeline import IngestPipeline, IngestResult
from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.embedder import make_embedder
from jarvis_core.memory.knowledge import KnowledgeStore
from jarvis_core.memory.vector import StubEmbedder
from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins.knowledge_search import KnowledgeSearchTool

_KEY = "test-key-32-chars-padded-xxxxxxxx"
CTX = ToolContext()


# ── helpers ────────────────────────────────────────────────────────────────────


def _make_store(tmp_path: Path) -> KnowledgeStore:
    cipher = MemoryCipher(_KEY)
    embedder = StubEmbedder(dim=32)
    return KnowledgeStore(path=tmp_path / "lancedb", embedder=embedder, cipher=cipher)


# ── chunker ────────────────────────────────────────────────────────────────────


def test_chunk_text_splits_long_text() -> None:
    text = "word " * 300  # 1500 chars
    chunks = chunk_text(text, chunk_size=200, overlap=40)
    assert len(chunks) > 1
    for c in chunks:
        assert len(c) <= 300  # some slack for word boundary


def test_chunk_text_short_text_one_chunk() -> None:
    text = "Hello world."
    chunks = chunk_text(text, chunk_size=200, overlap=40)
    assert len(chunks) == 1
    assert chunks[0] == "Hello world."


def test_chunk_text_empty_returns_empty() -> None:
    assert chunk_text("", chunk_size=200, overlap=40) == []


def test_chunk_text_overlap_carries_context() -> None:
    # Words are short; overlap should include some from previous chunk
    text = " ".join(f"w{i}" for i in range(200))
    chunks = chunk_text(text, chunk_size=100, overlap=30)
    # Second chunk should start somewhat back into the first
    assert len(chunks) >= 2
    # Last token of chunk[0] should appear somewhere in chunk[1]
    first_last_word = chunks[0].split()[-1]
    assert first_last_word in chunks[1]


def test_chunk_text_invalid_args_raise() -> None:
    with pytest.raises(ValueError, match="chunk_size must be"):
        chunk_text("hello", chunk_size=0, overlap=0)
    with pytest.raises(ValueError, match="overlap must be"):
        chunk_text("hello", chunk_size=100, overlap=100)


# ── loader ─────────────────────────────────────────────────────────────────────


def test_load_file_txt(tmp_path: Path) -> None:
    f = tmp_path / "hello.txt"
    f.write_text("¡hola mundo!", encoding="utf-8")
    assert load_file(f) == "¡hola mundo!"


def test_load_file_md(tmp_path: Path) -> None:
    f = tmp_path / "note.md"
    f.write_text("# Title\n\nParagraph.", encoding="utf-8")
    assert "Title" in load_file(f)


def test_load_file_unsupported_raises(tmp_path: Path) -> None:
    f = tmp_path / "data.csv"
    f.write_text("a,b,c")
    with pytest.raises(ToolError, match="Unsupported file type"):
        load_file(f)


def test_load_file_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="not found"):
        load_file(tmp_path / "ghost.txt")


def test_load_file_pdf(tmp_path: Path) -> None:
    # Create a minimal PDF-like structure (pypdf will fail on fake content;
    # we mock PdfReader to avoid needing a real PDF file in tests).
    pdf_path = tmp_path / "doc.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 fake")

    class _FakePage:
        def extract_text(self) -> str:
            return "PDF content here."

    class _FakeReader:
        def __init__(self, *a: Any, **kw: Any) -> None:
            self.pages = [_FakePage()]

    with patch("pypdf.PdfReader", _FakeReader):
        text = load_file(pdf_path)
    assert text == "PDF content here."


def test_walk_directory(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.md").write_text("b")
    (tmp_path / "c.csv").write_text("c")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "d.txt").write_text("d")

    files = walk_directory(tmp_path)
    names = {f.name for f in files}
    assert "a.txt" in names
    assert "b.md" in names
    assert "d.txt" in names
    assert "c.csv" not in names  # not a supported extension


# ── KnowledgeStore ─────────────────────────────────────────────────────────────


async def test_knowledge_store_add_and_count(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    await store.add_chunk(
        text="Python is a programming language.",
        source_path="/notes/python.md",
        doc_id="doc1",
        chunk_index=0,
    )
    assert await store.count() == 1


async def test_knowledge_store_search_returns_hits(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    await store.add_chunk(
        text="Asyncio is the async runtime for Python.",
        source_path="/notes/async.md",
        doc_id="doc2",
        chunk_index=0,
    )
    hits = await store.search("Python async", k=1)
    assert len(hits) == 1
    assert hits[0].text == "Asyncio is the async runtime for Python."
    assert hits[0].source_path == "/notes/async.md"


async def test_knowledge_store_delete_doc(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    await store.add_chunk(text="a", source_path="/a.txt", doc_id="docA", chunk_index=0)
    await store.add_chunk(text="b", source_path="/b.txt", doc_id="docB", chunk_index=0)
    assert await store.count() == 2
    await store.delete_doc("docA")
    assert await store.count() == 1


async def test_knowledge_store_dim_mismatch_raises(tmp_path: Path) -> None:
    # Create store with 32-dim embedder
    store32 = _make_store(tmp_path)
    await store32.add_chunk(text="hello", source_path="/f", doc_id="d", chunk_index=0)

    # Now try to open same path with 64-dim embedder
    cipher = MemoryCipher(_KEY)
    emb64 = StubEmbedder(dim=64)
    store64 = KnowledgeStore(path=tmp_path / "lancedb", embedder=emb64, cipher=cipher)
    with pytest.raises(ValueError, match="vector dim"):
        await store64._table()


# ── IngestPipeline ─────────────────────────────────────────────────────────────


async def test_pipeline_single_file(tmp_path: Path) -> None:
    f = tmp_path / "doc.txt"
    f.write_text("This is a document about machine learning and neural networks.")
    store = _make_store(tmp_path)
    pipeline = IngestPipeline(store=store, chunk_size=100, overlap=20)
    result = await pipeline.run(f)
    assert result.files_processed == 1
    assert result.chunks_stored >= 1
    assert result.errors == []


async def test_pipeline_directory(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.txt").write_text("Content of document A. " * 10)
    (docs / "b.md").write_text("# Header\n\nContent of document B. " * 10)
    (docs / "ignore.csv").write_text("col1,col2\n1,2")

    store = _make_store(tmp_path)
    pipeline = IngestPipeline(store=store, chunk_size=100, overlap=20)
    result = await pipeline.run(docs)
    assert result.files_processed == 2  # .csv ignored
    assert result.chunks_stored >= 2
    assert result.errors == []


async def test_pipeline_reindex_replaces_old_chunks(tmp_path: Path) -> None:
    f = tmp_path / "evolving.txt"
    f.write_text("Original content here.")
    store = _make_store(tmp_path)
    pipeline = IngestPipeline(store=store, chunk_size=200, overlap=40)

    await pipeline.run(f)
    count_after_first = await store.count()

    # Update file and re-ingest — old chunks should be replaced
    f.write_text("Completely new content after update.")
    await pipeline.run(f)
    count_after_second = await store.count()

    # Should be same count (replaced, not doubled)
    assert count_after_second == count_after_first


async def test_pipeline_missing_path_raises(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    pipeline = IngestPipeline(store=store)
    with pytest.raises(ToolError, match="does not exist"):
        await pipeline.run(tmp_path / "ghost_dir")


# ── KnowledgeSearchTool ────────────────────────────────────────────────────────


async def test_knowledge_search_tool(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    await store.add_chunk(
        text="FastAPI is a modern web framework for Python.",
        source_path="/notes/fastapi.md",
        doc_id="docFAPI",
        chunk_index=0,
    )
    tool = KnowledgeSearchTool(store=store)
    results = await tool.execute(KnowledgeSearchTool.args_schema(query="web framework"), CTX)
    assert len(results) == 1
    assert "FastAPI" in results[0]["text"]
    assert results[0]["source"] == "/notes/fastapi.md"


async def test_knowledge_search_tool_empty_store(tmp_path: Path) -> None:
    store = _make_store(tmp_path)
    tool = KnowledgeSearchTool(store=store)
    results = await tool.execute(KnowledgeSearchTool.args_schema(query="anything"), CTX)
    assert results == []


async def test_knowledge_search_registered_in_dispatcher(tmp_path: Path) -> None:
    from jarvis_core.tools.dispatcher import ToolDispatcher

    store = _make_store(tmp_path)
    await store.add_chunk(
        text="LanceDB is a vector database.",
        source_path="/db.md",
        doc_id="docDB",
        chunk_index=0,
    )
    d = ToolDispatcher()
    d.register(KnowledgeSearchTool(store=store))
    result: list[dict[str, Any]] = await d.dispatch(
        "knowledge_search", {"query": "vector database"}, ToolContext()
    )
    assert any("LanceDB" in r["text"] for r in result)


# ── make_embedder ──────────────────────────────────────────────────────────────


def test_make_embedder_falls_back_to_stub_when_torch_missing() -> None:
    # Simulate torch not being installed
    import sys

    saved = sys.modules.get("sentence_transformers")
    sys.modules["sentence_transformers"] = None  # type: ignore[assignment]
    try:
        emb = make_embedder("any-model")
        assert isinstance(emb, StubEmbedder)
    finally:
        if saved is None:
            sys.modules.pop("sentence_transformers", None)
        else:
            sys.modules["sentence_transformers"] = saved
