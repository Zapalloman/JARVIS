# Retake — start here on the next session

> Last updated 2026-05-03 after Phase 1.5. Delete this file once Phase 1.6 is committed; it is a session-bridge artifact, not a permanent doc.

## TL;DR

You are between sub-phases. Phase 1.5 (tool dispatcher) just landed. The next sub-phase is **Phase 1.6 — CLI loop end-to-end (M)**. Everything you need to start it is below.

## Repo state at the moment this was written

- Branch: `main`, clean. Pushed to `origin` (`https://github.com/Zapalloman/JARVIS.git`).
- Last commit: `7654a46 — feat(core): phase 1.5 — tool dispatcher skeleton`.
- Tests: `make check` green (109 passed, ruff clean, mypy strict clean).
- Latest handoff: `docs/sessions/latest.md` → `2026-05-03-phase-1.5-tool-dispatcher.md`.

## First three commands on a fresh machine (laptop / Antigravity / wherever)

```bash
git pull
cd apps/core && uv sync --extra dev    # ~30s if cached, longer first time
make check                              # confirm 109 tests green before changing anything
```

If `make check` is red on a fresh clone, **stop and investigate** — the main branch should always be green. Don't start 1.6 on top of a broken baseline.

## What 1.6 looks like

Goal: a `jarvis "<text>"` CLI that runs the full pipeline (no voice yet): classify → route → call LLM → maybe call tool → write memory → print, with the persona prompt assembled around the response.

Scope (per `docs/roadmap.md` §1.6):

1. `apps/core/src/jarvis_core/cli.py` — Typer CLI, single command for now. `jarvis "qué hora es"` is the smoke target.
2. `apps/core/src/jarvis_core/orchestrator.py` — `Orchestrator(memory, router, dispatcher)` with one method: `async process_text(input_text, session_id) -> Response`. Pipeline:
   - load context (`memory.get_context_slice(session_id)`)
   - assemble messages (system persona + context + new user turn)
   - route (`router.route(...)` or `route_with_bridge(...)`)
   - if response wants tool calls → `dispatcher.dispatch(...)` (this requires either the LLM emitting tool calls, which `LLMProvider.chat` doesn't yet expose, OR a hand-rolled "do you want a tool?" classifier — make a decision and document it in the handoff; the cleanest move is probably to defer real tool-call routing to 1.8 and only wire `recall` as an explicit `/recall` slash command for now).
   - write turns + tool calls to memory
   - return assembled response
3. **Wire `MemoryManager.audit` as the router's audit sink.** The router has been carrying `audit_sink: AuditSink | None = None` since 1.4 with a comment specifically saying "the orchestrator (Phase 1.6) wires it to `MemoryManager.audit`". Do that wiring here.
4. Persona prompt assembly — basic version of ADR 0009 (Chilean butler, light snark, MCU-ish). Keep it short and put it in `jarvis_core/persona.py`. Don't over-engineer; one constant string is enough for v1.
5. `cli_confirm` `ConfirmationProvider` — prompts on stdin for `confirm`/`dangerous` tools. Wire into the dispatcher.
6. End-to-end test: mocks the LLM provider, exercises `Orchestrator.process_text` through router → dispatcher → memory. No real network.
7. Update `apps/core/README.md` "Status" line.

Exit criteria from the roadmap:
- `jarvis "qué hora es"` prints a sensible answer in persona.
- E2E test green.
- Audit log shows: classification, provider chosen, tool calls, latency.

## Things to remember when starting 1.6

- **The bridge pattern is opt-in.** `Router.route_with_bridge` exists (Phase 1.4.1). For v1 of the CLI, the simpler `route()` is fine — the bridge shines in interactive sessions (TUI, Phase 1.7), not in single-shot CLI invocations. Document the choice in the handoff.
- **Tools are NOT auto-registered.** The orchestrator must explicitly `dispatcher.register(GetTimeTool())` etc. The `tools/builtins/__init__.py` only re-exports the classes.
- **Personal-sensitive content + recall.** `recall` returns content that is per-ADR-0004 personal-sensitive. If 1.6 ever feeds `recall` results back into a cloud-bound prompt, make sure the router's `requires_redaction=True` is honored — but the redactor itself (Phase 1.4.2) is still pending, so the safest bet for 1.6 is to keep recall results local-only (router's strict-local-for-personal default already enforces this, just don't override it).
- **Initiator is `"user"` for the CLI.** Phase 2.6 will introduce `"ambient"`. Don't accidentally pass through user input as ambient or vice versa.
- **Audit sink wiring.** When you wire `MemoryManager.audit` as the router's sink, remember the audit signature: `audit(kind, provider?, sensitivity?, consent?, payload?, response?, detail?)`. The router emits `RouterEvent(kind, data)` — you'll need a small adapter that maps event kinds to audit fields. This is a 5-line shim, not a big design — but it's the kind of glue that bites if you forget.
- **`.env` is not committed.** On a fresh machine you'll need at minimum `JARVIS_MASTER_KEY` (see `apps/core/README.md` § "Developing without API keys" — added in this commit). Without it the memory layer refuses to initialize.

## What is NOT in scope for 1.6

- Real LLM tool-calling protocol (provider emits `tool_calls` array, orchestrator dispatches). The `LLMProvider.chat` ABC doesn't expose this yet; adding it is its own sub-phase (informally called 1.8 by previous handoffs but not formally numbered). For 1.6, fake it: either (a) skip tools entirely and only respond in text, or (b) parse `/recall <query>` as a slash command from the user input. Document the choice.
- Streaming responses. Single-shot return is fine.
- The TUI. That is Phase 1.7.
- PII redaction. Phase 1.4.2.

## If you have less than ~15% of weekly Opus quota left

Don't start 1.6. It is M-sized and the handoff alone is significant. Pick something smaller from the carry-over lists in 1.4.1 / 1.5 handoffs (e.g. add a `--bridge` flag to `jarvis-router-smoke`, or write a `cli_confirm` provider as a standalone module so 1.6 can drop it in). Preserve the budget for a clean 1.6 in a fresh session.
