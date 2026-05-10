# Session handoff — Phase 3e — Personal knowledge ingest

## Date / Date range
`2026-05-10`

## Phase / sub-phase
`Phase 3e — Personal knowledge ingest (jarvis ingest, KnowledgeSearchTool)`

## Goal of this session
Give JARVIS the ability to read the user's notes, PDFs, and text files and
answer questions based on them. Implemented as an ingest pipeline that chunks
files and stores them in a separate LanceDB table, with a semantic search tool
that retrieves relevant chunks at query time.

## What was done
- `7b8cf6d feat(core): phase 3e — personal knowledge ingest pipeline`
- Created `apps/core/src/jarvis_core/ingest/` package:
  - `loader.py` — `load_file()` for .txt/.md/.pdf; `walk_directory()` for trees.
    PDF via `pypdf.PdfReader` (lazy import).
  - `chunker.py` — `chunk_text(text, chunk_size=400, overlap=80)`: sliding-window
    split at paragraph/sentence boundaries for cleaner context chunks.
  - `pipeline.py` — `IngestPipeline(store, chunk_size, overlap)`:
    walks path, loads, chunks, calls `delete_doc()` then `add_chunk()` (idempotent re-index).
    Path resolution via `asyncio.to_thread` (ASYNC240 compliant).
- Created `apps/core/src/jarvis_core/memory/embedder.py`:
  - `SentenceTransformerEmbedder(model)` — lazy-loads model on first `embed()` call.
    Raises `ImportError` with clear message if torch/sentence-transformers missing.
  - `make_embedder(model)` — returns `SentenceTransformerEmbedder` if available,
    `StubEmbedder()` (32 dims) otherwise with a WARNING log.
- Created `apps/core/src/jarvis_core/memory/knowledge.py` — `KnowledgeStore`:
  - Separate LanceDB table `knowledge_chunks` (schema: id, vector, text_encrypted,
    source_path, doc_id, chunk_index, ingested_at).
  - Validates dim on open — clear error if embedder changed (user must re-index).
  - `add_chunk`, `search`, `count`, `delete_doc`.
- Created `apps/core/src/jarvis_core/tools/builtins/knowledge_search.py` —
  `KnowledgeSearchTool(store)`, sensitivity="safe", args: `query`, `k` (1-20).
- Updated `apps/core/src/jarvis_core/config.py`:
  - `JARVIS_EMBED_MODEL` (default `all-MiniLM-L6-v2`)
  - `JARVIS_CHUNK_SIZE` (default 400)
  - `JARVIS_CHUNK_OVERLAP` (default 80)
- Updated `apps/core/src/jarvis_core/cli.py`:
  - `_build_knowledge_store(settings)` helper.
  - `_build_dispatcher` registers `KnowledgeSearchTool`.
  - New `jarvis ingest <path>` Typer subcommand.
- 23 new tests; all subprocess/IO mocked. PDF loader mocks `pypdf.PdfReader`.
  Full suite: 354 passed, 3 skipped.
- Added ST-13 to `docs/smoke-test-diary.md`. Updated `docs/roadmap.md`.

## Decisions taken in this session
- **Separate LanceDB table** (not reusing conversation memory table): avoids dim
  incompatibility between StubEmbedder (32) and SentenceTransformer (384), and keeps
  knowledge and conversational memory independently scalable.
- **Idempotent re-index**: pipeline calls `delete_doc()` before adding chunks so
  running `jarvis ingest <file>` twice is safe and reflects updated content.
- **Lazy embedder load**: model downloads ~400 MB from HuggingFace on first use.
  Deferring to first `embed()` call avoids blocking startup.
- **Fallback to StubEmbedder on torch absence**: graceful degradation — ingest and
  search still work on notebook without torch; search results are not semantic.
- **StubEmbedder fallback uses dim=32**: note this means that if the knowledge store
  was created with StubEmbedder (32 dims) and then you install torch later (384 dims),
  you'll get a dim mismatch error and need to re-index. This is intentional and
  documented in the error message.

## What is NOT done (carry-over)
- **3b.2 Playwright browser automation**: deferred (install Chromium on Hub PC).
- **3c Code execution sandbox**: deferred (Docker not on notebook).
- **3d Productivity** (Calendar, mail, drive): next realistic phase for notebook.
- **Orchestrator prompt**: does not yet instruct the LLM about `<untrusted>` tags
  from WebFetchTool or how to use `knowledge_search` vs `recall`. Needs a prompt
  hardening pass.
- **Periodic re-index**: `jarvis ingest` is manual. A cron/watcher for auto-reindex
  when files change is a future enhancement.

## How to retake
1. `git log -3 --oneline` — confirm at commit `7b8cf6d`.
2. Next option A: **3d — Productivity** (Google Calendar/Gmail integrations).
   Start by checking `docs/roadmap.md` §3d and the MCP connector setup.
3. Next option B: **3b.2 — Playwright automation** on Hub PC.
4. Hub PC: run ST-13 — install `sentence-transformers`, test real semantic search.

## Risks / surprises
- `sentence-transformers>=3.0` + `torch` is ~700 MB on disk. On notebook, disk
  quota issues caused the install to fail (OSError Errno 122). Works with TMPDIR=/home/...
  but the package itself needs torch at runtime.
- Hub PC dim mismatch warning: if knowledge store was created on notebook with
  StubEmbedder (32 dims) and then opened on Hub PC with SentenceTransformer (384 dims),
  user must delete `data/lancedb/knowledge_chunks/` and re-run `jarvis ingest`.

## Tests / validation status
- Unit: **354 passed, 3 skipped** (`python3 -m pytest apps/core/tests/ -q`)
- Ruff: clean
- mypy: clean (`--ignore-missing-imports`)
- Integration / smoke: deferred to Hub PC (ST-13 in smoke-test-diary.md)

## Token / time budget used
Single context window continuation. Phase 3e fit in ~1.5 active hours.
