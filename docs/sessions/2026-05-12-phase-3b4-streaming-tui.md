# Handoff — Phase 3b.4: Streaming + TUI fix

**Date:** 2026-05-12
**Branch:** main
**Commit:** edc6058

---

## What was done

### 1. LLM streaming layer (llm/base.py + openai_compatible_provider.py)

Added `chat_stream()` to the `LLMProvider` ABC:
- Default implementation: calls `chat()` and yields full content as one chunk (fallback for Ollama)
- `OpenAICompatibleProvider` override: real `stream=True` via openai AsyncStream, yields delta chunks as they arrive

### 2. Router streaming support (router/router.py)

Added two methods to `Router`:
- `classify_and_route(messages, *, consent_granted)` → `(RoutingDecision, ProviderChoice)`: does classification + routing decision without calling the LLM. Used by streaming consumers.
- `get_provider_for_choice(choice)` → `LLMProvider`: exposes internal provider lookup for streaming consumers.

### 3. Orchestrator streaming (orchestrator.py)

Added `StreamHandle` class:
- `session_id` and `decision` resolved before any streaming starts
- Implements async iterator protocol: `async for chunk in handle` yields text chunks
- `handle.collected` → full text after iteration completes
- `handle._buffer` accumulates chunks automatically

Added two methods to `Orchestrator`:
- `begin_stream(text, *, session_id, ...)` → `StreamHandle`: resolves session, loads context, persists user turn, classifies, routes — then returns a `StreamHandle` whose iteration calls the streaming LLM API
- `persist_stream(handle)`: writes the full collected response to memory; call after iteration completes

### 4. TUI fix and upgrade (tui/app.py)

Fixed `_boot_orchestrator`:
- Now checks `matrix.classifier_provider == "rule_based"` and instantiates `RuleBasedClassifier` (no LLM call for classification)
- Otherwise falls back to `Classifier` with LLM provider

Updated `_send_message`:
- Replaced `process_text()` + `chunked_render()` (fake word-by-word animation) with `begin_stream()` + real token streaming
- `thinking` indicator shows during routing phase (~0ms with rule_based)
- Text appears token by token as DeepSeek streams the response (~1-2s TTFT)
- Header now shows `◈  JARVIS   rule_based` to indicate active classifier

---

## Speed profile (Hub PC, DeepSeek Flash via OpenRouter)

| Phase | Time |
|---|---|
| Python startup (paid once, TUI stays alive) | ~2.5s |
| Classification (rule_based) | ~0ms |
| First token visible | ~1-2s |
| Full response (streaming) | tokens visible immediately |
| Per-turn cost after startup | ~1-2s to first token |

---

## How to run the TUI

```bash
cd apps/tui
uv run jarvis-tui --timezone America/Santiago

# Keybindings:
# Enter — send message
# ctrl+r — toggle log drawer (shows provider, classification)
# ctrl+l — clear context (new session)
# ctrl+y — copy last response
# ctrl+c — quit
```

---

## Tests
- Core: 379 passed, 3 skipped — no regressions
- TUI: 12 passed — no regressions
- mypy core: 1 pre-existing error in embedder.py (numpy Any return) — not introduced here

---

## What's next

1. **Tool-call loop in orchestrator** — highest-value unlock. LLMs currently can't invoke tools (orchestrator has dispatcher wired but doesn't parse tool calls from LLM response). Without this, web search, shell, browser tools are non-functional from LLM-driven flows.

2. **Phase 3c — Code execution** — Docker sandbox, generate-then-run.

3. **Phase 3d — Productivity** — Calendar/Gmail/Drive via MCP.

4. **Alias / systemd service** — `jarvis-tui` should launch on terminal open or via a keybinding, not `uv run jarvis-tui`.
