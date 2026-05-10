# Session handoff — Phase 3a — OS-control tools

## Date / Date range
`2026-05-10`

## Phase / sub-phase
`Phase 3a — OS control (ShellRunTool, FileReadTool, FileWriteTool, AppLaunchTool)`

## Goal of this session
Implement the first batch of agentic capabilities: tools that let JARVIS execute
shell commands, read/write files, and launch desktop applications — all sandboxed to
a configured workspace with safety guards and user confirmation.

## What was done
- `90005bd feat(core): phase 3a — OS-control tools (shell, file, app-launch)`
- Added `settings.workspace` (`JARVIS_WORKSPACE`, default `<repo>/workspace`) and
  `settings.allowed_apps` (`JARVIS_ALLOWED_APPS`, default `"browser,terminal,files,
  calculator,editor"`) to `apps/core/src/jarvis_core/config.py`.
- Created `apps/core/src/jarvis_core/tools/builtins/shell.py` — `ShellRunTool`:
  - Blocklist regex (`_BLOCKED_RE`) rejects sudo, `rm .../`, mkfs, dd, fork bombs, shred.
  - `cwd=workspace`, workspace auto-created on first use.
  - `asyncio.wait_for(communicate(), timeout)` with `contextlib.suppress(ProcessLookupError)` kill.
- Created `apps/core/src/jarvis_core/tools/builtins/file_ops.py` — `FileReadTool` + `FileWriteTool`:
  - `_resolve_safe()`: `Path.resolve()` + `relative_to()` prevents all traversal attacks.
  - FileReadTool: 1 MB guard, sensitivity=safe (no confirm needed).
  - FileWriteTool: mode overwrite/append, creates parent dirs, sensitivity=confirm.
- Created `apps/core/src/jarvis_core/tools/builtins/app_launch.py` — `AppLaunchTool`:
  - `_LINUX_COMMANDS` / `_MAC_OVERRIDES` platform-selected at import.
  - `asyncio.create_subprocess_exec` (not shell) — no injection surface.
  - 0.5 s wait then ignores TimeoutError (app still running = success).
- Updated `apps/core/src/jarvis_core/tools/builtins/__init__.py` to export all four.
- Updated `apps/core/src/jarvis_core/cli.py` `_build_dispatcher()` to register all four
  tools using `settings.workspace` and `settings.allowed_apps`.
- Created `apps/core/tests/tools/test_os_tools.py` — 31 tests, all mocked (no real I/O).
- Updated `docs/smoke-test-diary.md` with ST-11 (Phase 3a Hub PC smoke tests).

## Decisions taken in this session
- **Path traversal via `Path.resolve()`**: resolves symlinks + `..` before `relative_to()`.
  Secure against all known traversal patterns; no manual string cleaning needed.
- **`asyncio.create_subprocess_exec` for AppLaunchTool**: list-based, no shell expansion.
  Avoids injection even if the command map is extended by untrusted config.
- **sensitivity=safe for FileReadTool**: reading is not destructive; skipping the confirm
  prompt improves UX for the common "check a file" query.
- **Blocklist is intentionally short**: rejects only clearly irreversible ops; everything
  else still requires human confirmation via the dispatcher. Avoids false positives.

## What is NOT done (carry-over)
- Host-client dispatcher (`apps/host-client/src/jarvis_host/main.py`) does not yet
  register OS tools. The CLI dispatcher does; host-client can be wired in a later session
  when the host loop gains tool-calling support.
- `JARVIS_WORKSPACE` is not yet advertised in `.env.example` — add when Phase 3b starts.
- Phase 3b (web-search / web-fetch tool) not started.

## How to retake
1. `git log -3 --oneline` to confirm at commit `90005bd`.
2. Next phase: **Phase 3b — web-search tool** (Tavily or DuckDuckGo + scraping).
   Start by opening `docs/roadmap.md` and the Phase 3b row.
3. When on Hub PC: run ST-11 from `docs/smoke-test-diary.md` — live shell, file, and
   app-launch smoke tests.

## Risks / surprises
- `MicCapture` and `AmbientCapture` both try to open the same mic device on Hub PC —
  carry-over risk from Phase 2.6c. Check `apps/host-client/src/jarvis_host/ambient.py`
  before running `--ambient` on real hardware.
- Python 3.14 on notebook: `requires-python = "<3.15"` already pinned in pyproject.toml.
- `uv` not installed on notebook — use `python3 -m venv` + `pip install -e .` pattern.

## Tests / validation status
- Unit: **316 passed, 3 skipped** (`python3 -m pytest apps/core/tests/ -q`)
- Ruff: clean (`ruff check apps/core/src/`)
- mypy: clean (`mypy apps/core/src/jarvis_core/tools/builtins/ --ignore-missing-imports`)
- Integration / smoke: deferred to Hub PC (ST-11 in smoke-test-diary.md)

## Token / time budget used
Two context windows (one earlier session + continuation). Phase 3a fits comfortably
in ~1 active hour once architecture is clear.
