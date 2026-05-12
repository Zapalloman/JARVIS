# Session Handoff — 2026-05-12 — Model Override + Coding Agent

## Last commit
`86eed0a feat(core,tui): model override + coding-agent CLI tools`

## What was completed

### KI-08 + KI-01 (carry-over from previous session)
- **KI-08**: Fixed mypy `no-any-return` in `embedder.py` — added `cast(list[float], ...)`.
- **KI-01**: Implemented tool-call loop in `Orchestrator._run_tool_loop()` — LLM → dispatch → inject results → re-call, up to `max_tool_rounds=5`.  Added `tool_to_openai_schema()`, extended `ChatMessage`/`ChatResponse` with tool_calls fields, and wired `_serialize_message()` in the OpenAI-compatible provider.

### Routing override (NL + @prefix)
- New module `jarvis_core/router/override.py`:
  - `MODEL_ALIASES` dict maps short names (kimi, haiku, sonnet, opus, deepseek, gemini…) to `(provider, model_id)` pairs.
  - `CLI_ALIASES` dict maps phrases ("claude code", "opencode", "kimi code"…) to backend keys.
  - `extract_override(text)` → `RoutingOverride` — detects both `@alias: message` prefix form and natural-language triggers ("usa kimi para X", "hazlo con claude code").
  - `RoutingOverride` is a frozen dataclass with `model_override`, `provider_override`, `cli_backend`, `cleaned_text`, and properties `has_model`, `has_cli`, `active`.
- Applied in both `process_text()` and `begin_stream()`: original text stored in memory, `cleaned_text` sent to LLM, override applied after classification.
- TUI MetaBar shows yellow `↑alias` badge when an override is active.

### Coding-agent tool suite
Three new tools registered in `cli.py` and `tools/builtins/__init__.py`:

| Tool | Sensitivity | Purpose |
|------|-------------|---------|
| `coding_agent` | confirm | Launch claude/opencode CLI in asyncio background task |
| `coding_agent_status` | safe | Poll CodingJob from module-level job store |
| `list_coding_backends` | safe | Check availability of registered CLI backends |

Architecture:
- `CodingJob` dataclass in `jobs.py` — `status` (running/done/error), `output` (streamed), `returncode`, `started_at`, `ended_at`, `_bg_task`.
- `CodingBackend` ABC in `backends.py` — `build_command()` + `check_available()` + `run()`.
- `ClaudeCodeBackend`: `claude --model haiku-4-5-20251001 --dangerously-skip-permissions -p task`.  Default model is haiku (cheap).
- `OpenCodeBackend`: `opencode run [--model M] task`.
- `run()` uses `asyncio.timeout(600)` — no blocking, output captured into `job.output` as subprocess runs.
- `asyncio.ensure_future()` keeps the CLI task concurrent with the main conversation loop.

### Tests added
- `tests/tools/test_coding_agent.py` — 12 tests (job store, backends, tool execute, status, list).
- `tests/router/test_override.py` — 21 tests (@prefix, NL model override, NL CLI override, false-positive guards, RoutingOverride properties).
- `tests/test_tool_loop.py` — 8 tests for the tool-call loop.
- Suite: **420 passed, 3 skipped**.  Mypy: clean.

## Working tree state
Clean — all changes committed.  `latest.md` updated below.

## Known issues (remaining)
See `docs/known-issues.md` for the full checklist.  After this session:
- **KI-02**: VoiceLoop not yet connected to TUI (voice sends STT but TUI ignores it).
- **KI-03 / Phase 3d**: Productivity connectors (Calendar, Gmail, Drive MCP) not started.
- **Phase 3c.1**: Docker sandbox for small scripts not started (future work).
- opencode not configured with Kimi K2.6 yet (user needs to set API key + opencode provider config).

## Next sub-phase (Phase 3d — Productivity connectors)
Per roadmap, next up is:
- Calendar / Gmail / Drive connectors via MCP.
- User already has MCP servers available (`mcp__claude_ai_Gmail__authenticate` etc. visible in tool context).
- Estimated size: ~3h (auth flow + read tools + write tools with confirm sensitivity).

Or alternatively, could pivot to:
- **KI-02** (voice → TUI connection) — smaller, ~1h, high user value (voice-first goal).
- **Phase 3c.1** (Docker sandbox) — medium, ~2h, enables safe script execution.

Recommend starting next session with `/retake` and confirming which to tackle.
