# Session Handoff — 2026-05-12 — KI-02 Voice→TUI + Phase 3c Code Sandbox

## Last commit
`5c19e33 feat(tui,host): KI-02 — voice→TUI pipeline (wake-word + STT + TTS)`

Previous commits this session:
- `86eed0a feat(core,tui): model override + coding-agent CLI tools` (Phase KI-01/KI-08, prior session)
- `Phase 3c` (Docker sandbox) was also completed earlier in this same session chain — see below.

## What was completed

### Phase 3c — Code execution Docker sandbox

- `apps/core/src/jarvis_core/tools/builtins/code_run/runner.py` — `DockerCodeRunner`:
  - Supports `python`, `bash`, `javascript` via per-language image+command config.
  - Security flags: `--rm --network none --memory 256m --cpus 0.5 --pids-limit 64 -i`.
  - Code fed via stdin; stdout+stderr merged; output truncated to 4000 chars.
  - `asyncio.timeout(run_timeout)` for timeout; `contextlib.suppress(ProcessLookupError)` on kill.
- `apps/core/src/jarvis_core/tools/builtins/code_run/tool.py` — `CodeRunTool`:
  - Sensitivity: `confirm` (requires human approval before execution).
  - `run_timeout` param (ASYNC109 safe — not named `timeout`).
- Registered in `tools/builtins/__init__.py` and dispatcher.
- Tests: unit tests for runner and tool.

### KI-02 — Voice→TUI pipeline

**Architecture:** VoiceLoop runs as an asyncio task inside the TUI event loop.
The `text_sink` seam forwards STT transcripts to the TUI's message queue instead of calling
the orchestrator directly.  The TUI handles LLM streaming and then fires TTS playback as a
background task.

**Changes:**

- `apps/host-client/src/jarvis_host/loop.py`:
  - Added `text_sink: Callable[[str], Awaitable[None]] | None` parameter to VoiceLoop.
  - Made `tts`, `verifier`, `orchestrator` optional (default `None`).
  - When `text_sink` is set: after STT, forward transcript and return — skip orchestrator/TTS.
  - Added guard: if no orchestrator and no text_sink, log warning and drop utterance.

- `apps/tui/src/jarvis_tui/voice.py` (new):
  - `VoiceState(StrEnum)`: `OFF / LISTENING / CAPTURING / PROCESSING / SPEAKING`.
  - `VoiceController`: lazy-loads all voice components at `start()` time.
    - STT required; wake-word optional (falls back to PTT-only mode); TTS optional.
    - `text_queue: asyncio.Queue[str]` exposes transcripts to TUI.
    - `ptt_pressed / ptt_released: asyncio.Event` exposed for TUI keybindings.
    - `stop()` cancels the background asyncio task.
    - `play_response(text, language)` synthesises TTS + plays; no-op if TTS absent.

- `apps/tui/src/jarvis_tui/app.py`:
  - `VoiceIndicator` widget with Rich markup labels per `VoiceState`.
  - `_boot_voice()` worker: tries `vc.start()`, shows status in header.
  - `_start_voice_watcher()` worker: drains `text_queue`, waits for `_idle` event (avoids
    ASYNC110 busy-wait), then queues the next voice message.
  - `_idle: asyncio.Event` (set=idle, clear=processing) — `_send_message` clears at start,
    sets in finally.
  - TTS fire-and-forget: `asyncio.ensure_future` result stored in `_bg_tasks` set with
    `add_done_callback(discard)` to satisfy RUF006.
  - New keybindings: `Ctrl+V` (toggle voice), `Ctrl+Space` (PTT toggle).

- `apps/tui/pyproject.toml`: added `jarvis-host` as editable dependency.
- `.pre-commit-config.yaml`: raised large-file limit to `--maxkb=1024` (uv.lock is ~667KB).

**Tests:**
- `apps/tui/tests/test_voice.py` — 8 tests: VoiceState values, not-running initial state,
  start failure on missing jarvis-host, start creates background task, stop cancels task,
  play_response no-op without TTS, play_response calls TTS+player, exception graceful.
- `apps/host-client/tests/test_loop.py` — new `test_text_sink_receives_transcript_and_skips_orchestrator`.
  Also fixed all 13 pre-existing ruff violations (SIM105, RUF003, RUF005).

## Decisions taken in this session

**Same-process asyncio for voice:** VoiceLoop runs as a task in the Textual event loop.
Simpler than IPC; avoids latency from inter-process queues. Downside: a crashing voice
loop could affect the TUI, but VoiceController wraps exceptions and the task is restartable.

**Lazy imports for all voice components:** `jarvis_host` imports sounddevice, which links
to PortAudio.  If absent on a machine, the TUI still starts cleanly.  The voice toggle
just shows an error in the header bar.

**Wake-word fallback to PTT-only:** If `openwakeword` is not installed, a `_NeverFires`
stub is used. Wake-word detection never fires; user must press Ctrl+Space to trigger capture.

## What is NOT done (carry-over)

- **Phase 3d — Productivity connectors** (Calendar/Gmail/Drive via MCP). Not started.
- **Phase 4.1** — Server mode + Tailscale tunnel. Not started.
- **Phase 4.2** — Mobile PWA. Not started.
- **Phase 4.4** — USB extender (Tauri). Not started.
- **Phase 4.3** — Raspberry Pi node. User deferred to last.
- **Phase 5** — Self-improvement loop.
- Voice has not been smoke-tested end-to-end (requires physical mic + wake-word models).
  Unit tests cover the controller logic; integration depends on installed models.

## How to retake

1. Run `/retake` — reads this file.
2. Next sub-phase is **Phase 3d (Productivity connectors)** per user's stated order.
3. MCP servers for Gmail/Calendar/Drive are already available as tools in the environment
   (`mcp__claude_ai_Gmail__authenticate`, etc.).  The work is wiring them as `jarvis_core`
   tools with `confirm` sensitivity and a consent UX.
4. Estimate: M (~1.5h).  Present a design before coding.

## Risks / surprises

- `uv.lock` for host-client is 667KB — above the old 512KB pre-commit limit.
  Raised to 1024KB.  If lock files grow further, may need to exclude them from the check.
- ruff `--unsafe-fixes` was used to batch-apply SIM105 fixes in `test_loop.py`.
  All 12 automated fixes were correct mechanical transformations (try/except → contextlib.suppress).

## Tests / validation status

- `apps/tui` unit tests: passed (pytest, no sounddevice/etc. needed).
- `apps/host-client` unit tests: passed.
- `apps/core` unit tests: 420+ passed (from prior session, no regression expected).
- pre-commit hooks: all passed on final commit.
- Voice end-to-end: NOT tested (requires physical mic + installed wake-word/STT models).

## Token / time budget used

Two full context windows (~4h active work across two sessions):
session 1 covered Phase 3c + KI-01/KI-08 carry-over;
session 2 (this handoff) covered KI-02.
