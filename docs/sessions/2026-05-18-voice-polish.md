# Session handoff — Phase 3c: full tool suite in TUI + smoke test gate

## Date
`2026-05-18`

## Phase / sub-phase
- Phase 3c — Code execution sandbox + full tool wiring in TUI.
- Bonus: smoke test gate policy added to `docs/smoke-test-diary.md`.

## Goal of this session
1. Establish a gate policy: manual smoke tests must pass before advancing phases.
2. Wire all Phase 3 tools (code exec, browser, web, OS, knowledge) into the TUI
   dispatcher, which previously only had `GetTimeTool` + `RecallTool`.
3. Add a TUI-native confirmation UX for `confirm`/`dangerous` tools.

## What was done

### Smoke test gate policy — `docs/smoke-test-diary.md`
- Added "Política de gate" section at the top: no phase advance until associated
  ST-XX tests pass on Hub PC.
- Added ST-15 (TUI voice + Groq + barge-in), ST-16 (tool execution e2e),
  ST-17 (Docker code sandbox).
- Updated checklist to include "Depende de" column.

### Handoff template — `docs/handoff-template.md`
- Added "Smoke tests pendientes (gate para avanzar)" section so every handoff
  lists the ST-XX tests that must pass before the next phase starts.

### Phase 3c: CodeRunTool (pre-existing, now wired)
`apps/core/src/jarvis_core/tools/builtins/code_run/` already contained:
- `runner.py` — `DockerCodeRunner` (--network none, 256m, 0.5 cpu, pids-limit 64)
- `tool.py` — `CodeRunTool` (sensitivity=confirm, python/bash/javascript)
- Tests in `test_code_run.py` (16 tests, all passing)

The code was complete but NOT registered in the TUI dispatcher.

### TUI full tool wiring — `apps/tui/src/jarvis_tui/app.py`
`_boot_orchestrator` now registers all 18 tools (was: 2):
- `GetTimeTool`, `RecallTool` (existing)
- `ShellRunTool`, `FileReadTool`, `FileWriteTool`, `AppLaunchTool` (Phase 3a)
- `WebFetchTool`, `WebSearchTool` (Phase 3b.1)
- All 5 browser tools: Open/Click/Extract/Fill/Close (Phase 3b.2)
- `KnowledgeSearchTool` (Phase 3e) — with `KnowledgeStore` + `make_embedder`
- `CodeRunTool` (Phase 3c)
- `CodingAgentTool`, `CodingAgentStatusTool`, `ListCodingBackendsTool`

### TUI confirmation provider
- Added `_confirm_pending: asyncio.Future[bool] | None` to `JarvisApp.__init__`
- Added `_tui_confirm()` async method: shows `⚠ system message` in the
  conversation pane with tool name + args, creates a Future, awaits it.
- Modified `handle_submit`: before the `_processing` lock check, intercepts
  `y/n` input when `_confirm_pending` is set — resolves the Future and returns.
  This works even mid-turn (the LLM call is suspended at the confirmation await).
- Added `add_system_message()` to `ConversationPane` (yellow `⚠` style).

## Decisions taken in this session

- **Inline y/n instead of modal dialog.** Textual supports `push_screen()` for
  modals, but an inline confirmation message is simpler and works with voice
  (no mouse needed). The user types y or n — the same input box they always use.
- **KnowledgeStore in TUI boot.** Adds ~100ms to boot (lazy embedder), but makes
  `knowledge_search` available in voice + text without extra setup.

## What is NOT done (carry-over)

- **ST-15, ST-16, ST-17 pending** — must be run on Hub PC before advancing.
- **Phase 3d** — Gmail/Calendar/Drive productivity connectors.
- Confirmation for voice-triggered tools: if the LLM calls a `confirm` tool
  during a voice turn, the TUI shows the y/n prompt and waits. The user must
  speak "y" or type it. The voice loop currently doesn't intercept y/n from voice
  — this is acceptable for now (user can type).

## How to retake

1. Read this handoff via `/retake`.
2. Run ST-15, ST-16, ST-17 on Hub PC (see `docs/smoke-test-diary.md`).
3. If all pass → proceed to Phase 3d (Gmail/Calendar/Drive).
4. If any fail → diagnose and fix before advancing.

Smoke test quick-reference:
```bash
# ST-15/16 (voice + tools):
cd apps/tui && uv run jarvis-tui
# "¿qué hora es?" → hora Santiago, sin mencionar tools
# "busca el precio del Bitcoin" → web_search se ejecuta

# ST-17 (Docker):
docker run --rm hello-world
cd apps/tui && uv run jarvis-tui
# "ejecuta Python: print(2+2)" → pide confirmación → tras y → responde "4"
```

## Tests / validation status

- `apps/core`: **439 passed, 3 skipped** ✅
- `apps/tui`: **20 passed** ✅
- mypy `app.py` + widgets: **0 errors** ✅

## Smoke tests pendientes (gate para avanzar)

- ST-15 — TUI voice mode (Groq + EdgeTTS + barge-in) (⬜ Pendiente)
- ST-16 — Tool execution end-to-end en streaming (⬜ Pendiente)
- ST-17 — Code execution sandbox Docker (⬜ Pendiente)

> Estos tres tests deben pasar en el Hub PC antes de avanzar a Phase 3d.

## Commits
- `e8f4d07` docs: add smoke-test gate policy + ST-15/16/17
- `10e8ce4` feat(tui): register full tool suite + TUI confirmation provider
