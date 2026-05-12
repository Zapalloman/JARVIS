# Session handoff — Phase 3b.2 + ST-13 — Playwright browser automation

## Date / Date range
`2026-05-12`

## Phase / sub-phase
`ST-13 smoke test (knowledge ingest) + Phase 3b.2 — Playwright browser automation`

## Goal of this session
1. Run ST-13 on Hub PC: verify KnowledgeStore with real SentenceTransformer embeddings.
2. Implement 3b.2: Playwright-backed browser tools registered in the dispatcher.

## What was done

### ST-13 — Knowledge ingest smoke test (Hub PC)
- Installed `sentence-transformers 5.4.1` + `torch` via `uv sync` in `apps/core`.
- `jarvis ingest /tmp/test_doc.txt` — 1 chunk, SentenceTransformer loaded lazily. ✅
- Re-ingest with updated content — only the new chunk is stored (idempotent). ✅
- Semantic search: `store.search("Python versión reciente rendimiento")` returns the updated chunk with distance 0.606. ✅
- Updated `docs/smoke-test-diary.md` — ST-13 marked ✅.

### Phase 3b.2 — Playwright browser automation
- Commit: `feat(core): phase 3b.2 — Playwright browser automation`
- Added `playwright>=1.45` to `pyproject.toml` dependencies.
- Created `apps/core/src/jarvis_core/tools/builtins/browser/`:
  - `session.py` — process-level singleton `_BrowserHandles` dataclass; `get_session()`, `close_session()`, `is_session_active()`. `_launch()` is a free function for test patching.
  - `open.py` — `BrowserOpenTool` (sensitivity=`confirm`): navigates to URL, returns title + status_code.
  - `extract.py` — `BrowserExtractTool` (sensitivity=`safe`): extracts inner text from CSS selector, wraps in `<untrusted>` (ADR 0011). Raises `ToolError` if no session.
  - `click.py` — `BrowserClickTool` (sensitivity=`confirm`): clicks a CSS selector.
  - `fill.py` — `BrowserFillTool` (sensitivity=`confirm`): fills an input field.
  - `close.py` — `BrowserCloseTool` (sensitivity=`safe`): shuts down session, returns `already_closed` if none.
  - `__init__.py` — exports all 5 tools.
- Updated `tools/builtins/__init__.py` — exports browser tools.
- Updated `cli.py` — registers all 5 browser tools in `_build_dispatcher`.
- Added `playwright` to mypy ignore overrides in `pyproject.toml`.
- 25 new tests in `tests/browser/test_browser.py` — all Playwright calls mocked via `_launch` patching; no real browser needed for unit tests.
- Installed `playwright install chromium` on Hub PC. Real smoke: opened example.com, extracted title + body text, closed session. ✅
- Full suite: **379 passed, 3 skipped**.
- Ruff: clean (new files). Mypy: clean (new files).
- Updated `docs/roadmap.md` §3b.2 → ✅.
- Added ST-14 to `docs/smoke-test-diary.md` ✅.

## Decisions taken in this session
- **Process-level singleton** for BrowserSession (vs. per-ToolContext): the current architecture does not thread session state to tools, and Jarvis is single-user/single-process. The `get_session` / `close_session` API is the seam to swap in a keyed registry later.
- **`_launch` as a free function**: separating the Playwright startup from `get_session` makes it trivially patchable in tests without needing to import Playwright.
- **`playwright` as main dependency** (not optional extra): the import chain (`tools/builtins/__init__.py`) would break at load time if playwright were optional. Since it's a lightweight Python package (browser binary is separate), making it mandatory is fine.
- **`browser_extract` sensitivity=`safe`**: reading is non-destructive. The `<untrusted>` wrap (ADR 0011) prevents the LLM from treating web content as instructions; data does not leave the system.

## What is NOT done (carry-over)
- **3c — Code execution sandbox**: Docker-based `jarvis run <code>`. Next M-sized phase.
- **3d — Productivity**: Calendar/Gmail/Drive via MCP connectors.
- **Orchestrator prompt hardening**: LLM still not instructed about `<untrusted>` tags, tool selection between `web_fetch` vs `browser_open`, etc. Prompt hardening pass is needed before heavy real-world use.
- **Login flows**: 3b.2 does not implement cookie persistence or session restoration. Logins that require cookies across invocations need a follow-up.
- **Screenshot tool**: useful for debugging; deferred.

## How to retake
1. `git log -3 --oneline` — confirm at `feat(core): phase 3b.2`.
2. Next phase: **3c — Code execution sandbox** (Docker-based; check `docker info` first on Hub PC).
3. Alternatively: **3d — Productivity** (Calendar/Gmail MCP connectors).
4. Also pending: discuss LLM usage changes (user flagged this at session end).

## Risks / surprises
- Playwright reports "OS not officially supported" on Arch Linux — uses Ubuntu fallback build. Works fine in practice.
- Browser session is NOT thread-safe (asyncio only). If the orchestrator ever runs parallel tool calls for the same session, locking is required. Currently single-turn → not an issue.

## Tests / validation status
- Unit: **379 passed, 3 skipped** (`uv run pytest -q`)
- Ruff: clean on new files
- Mypy: clean on new files
- Integration smoke: ✅ example.com title + body extract verified (ST-14)

## Token / time budget used
Single context window. Phase fit in ~1h active work.
