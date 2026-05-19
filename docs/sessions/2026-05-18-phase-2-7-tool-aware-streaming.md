# Session handoff — Phase 2.7: tool-aware streaming

## Date
`2026-05-18`

## Phase / sub-phase
Phase 2.7 — Tool-aware streaming in `begin_stream()`.

## Goal of this session
Fix the KI from the previous session: `begin_stream()` passed `tools=()` to
`PersonaContext` and never executed tool calls. Any tool registered in the
dispatcher was invisible to the LLM on the streaming path (which is what the
TUI and voice use). This blocked `recall`, `web_search`, `browser_*`, and
every future tool in voice mode.

## What was done

### Core change — `apps/core/src/jarvis_core/orchestrator.py`

- **`begin_stream()` now exposes real tools.** `PersonaContext(tools=())` replaced
  with `PersonaContext(tools=self._dispatcher.list_tools())`. LLM sees all registered
  tools in its system prompt on every streaming turn.

- **Pre-roll pattern introduced.** When tools are registered, `begin_stream()` calls
  `_run_tool_loop()` (same logic as `process_text`) instead of `provider.chat_stream()`.
  `_run_tool_loop` handles 0 to `max_tool_rounds` rounds:
  - 0 rounds (plain answer): response returned directly.
  - N rounds: each tool call is executed via `ToolDispatcher`, result injected, loop
    continues until plain answer.
  The final `ChatResponse` is wrapped in a new `_tool_aware_stream()` async generator
  that appends usage to the sink and yields the response content as a single chunk.

- **No-tools fallback preserved.** If `dispatcher.list_tools()` returns empty,
  `provider.chat_stream()` is used directly — native streaming unchanged for that case.

### Tests — `apps/core/tests/test_orchestrator.py`
5 new tests added:
1. `test_begin_stream_exposes_tools_in_system_prompt` — get_time/recall appear in prompt.
2. `test_begin_stream_no_tools_uses_native_stream` — empty dispatcher → native stream.
3. `test_begin_stream_with_tools_no_tool_call` — tools registered, LLM answers directly.
4. `test_begin_stream_tool_call_is_executed_and_result_used` — LLM calls `get_time`,
   tool executes, second LLM call gets tool result, final response emitted.
5. `test_begin_stream_persist_writes_assistant_turn` — `persist_stream` saves final text.

### Cleanup
- Deleted stale `docs/sessions/2026-05-14-tts-streaming.md` (orphaned file from prior session).

## Decisions taken in this session

- **Pre-roll over delta streaming.** Parsing `tool_calls` deltas from an SSE stream is
  correct but non-trivial (must assemble fragmented JSON arguments, handle interleaved
  content). Pre-roll trades token-by-token streaming for simplicity and correctness now.
  Carries over as Phase 2.7.1.

## What is NOT done (carry-over)

### Phase 2.7.1 — Real streaming with tool call delta parsing
Token-by-token streaming is lost for all turns when tools are registered (even if no tool
call happens). To recover it:
- Add `tools` param to `chat_stream` in `openai_compatible_provider.py`.
- Accumulate `delta.tool_calls` from the stream into a side-channel sink.
- In `_tool_aware_stream`: yield text chunks as they arrive; after stream, if tool calls
  detected, execute them and chain a second `chat_stream` for the final response.
- This way: non-tool turns stream token-by-token; tool turns pause for execution then
  stream the final answer.

### Other pre-existing carry-overs
- `openwakeword` blocked on Python 3.14 → PTT/continuous-VAD mode.
- Hub PC smoke tests (barge-in, clean PortAudio exit, time query via Groq) pending.
- Phase 3c (Docker code sandbox) and Phase 3d (Gmail/Calendar) not started.
- VAD threshold and barge-in multiplier hardcoded in `VoiceLoop`.

## How to retake

1. Read this handoff via `/retake`.
2. Confirm frente to attack:
   - **(A) Phase 2.7.1**: real streaming with delta parsing (see design above).
   - **(B) Phase 3c**: Docker code execution sandbox.
   - **(C) Phase 3d**: Gmail / Calendar / Drive productivity connectors.
3. Hub PC smoke test before any voice changes:
   ```bash
   cd apps/tui && uv run jarvis-tui
   ```
   "¿Qué hora es?" → must answer with Santiago time (no tool-hallucination). Try a `recall` query to verify tool execution works end-to-end.

## Tests / validation status

- `apps/core`: **439 passed, 3 skipped** ✅ (+5 new streaming tests)
- `apps/tui`: **20 passed** ✅
- `apps/host-client`: not re-run (no changes there)
- Hub E2E smoke (voice + tools): **PENDING** — requires Hub PC

## Smoke tests pendientes (gate para avanzar)

- ST-15 — TUI voice mode con Groq + EdgeTTS + barge-in (⬜ Pendiente)
- ST-16 — Tool execution end-to-end en streaming, `recall` + `web_search` (⬜ Pendiente)

> ST-15 y ST-16 deben estar ✅ antes de marcar Phase 2.7 como completada en el Hub.
> Si alguno falla, abrir Claude Code en el Hub y pegar el traceback — se arregla en esa sesión.

## Commits
- `ff23f61` feat(orchestrator): tool-aware streaming via pre-roll pattern (Phase 2.7)
