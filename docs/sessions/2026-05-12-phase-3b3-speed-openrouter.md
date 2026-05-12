# Handoff — Phase 3b.3: Speed & Cloud Routing

**Date:** 2026-05-12
**Branch:** main
**Commit:** e7bdddf

---

## What was done

### 1. RuleBasedClassifier (classifier.py)
Zero-latency keyword classifier — no LLM call, no API round-trip.
- `_HARD_KEYWORDS`: coding/technical terms (EN + ES)
- `_PERSONAL_KEYWORDS`: multi-word personal data phrases (EN + ES)
- Logic: personal → `standard + personal-sensitive`; technical → `hard + technical-public`; default → `standard + technical-public` (routes to deepseek-flash)
- `config/router.yaml` now has `classifier.provider: rule_based`
- `cli.py` instantiates `RuleBasedClassifier` when provider is `rule_based`
- `router.py` type annotation: `classifier: Classifier | RuleBasedClassifier`
- `loader.py` validator: allows `"rule_based"` as special provider name (skips presence check)

### 2. Lazy embedder import (embedder.py)
`SentenceTransformerEmbedder.__init__` previously imported sentence_transformers at construction time — pulling in torch and costing **3.19s** on startup.

Fix: `make_embedder()` now uses `importlib.util.find_spec("sentence_transformers")` to check availability (~0ms). Actual import deferred to first `embed()` call via `_load()`.

### 3. OpenRouter providers (config/providers.yaml + config/router.yaml)
Switched from local Ollama + NIM to OpenRouter as unified API gateway:
- `deepseek-flash` → `deepseek/deepseek-v4-flash` (standard/trivial tasks, ~$0)
- `kimi-k2` → `moonshotai/kimi-k2.6` (hard/coding tasks)
- `ollama-local` → `qwen2.5:3b` (biometric only, stays local)

Requires `OPENROUTER_API_KEY` in `.env`.

### 4. CLI usability fix (cli.py)
`main()` now patches `sys.argv` so `uv run jarvis "texto"` works without the explicit `chat` subcommand.

---

## Performance results

| Scenario | Before | After |
|---|---|---|
| Embedder startup | 3.19s | ~0ms |
| Classifier | ~3s (LLM API call) | ~0ms (rules) |
| End-to-end `jarvis "hola"` | ~17s (Ollama) | ~8s (DeepSeek Flash) |

Python startup + imports (~2.7s) + OpenRouter API (~5s) = ~8s total. The next bottleneck is Python startup and the LLM round-trip itself.

---

## Tests
- 379 passed, 3 skipped (spaCy models absent) — same as before
- No regressions

---

## What's next

**Immediate candidates (Phase 3c or infra):**

1. **Tool-call loop in orchestrator** — the biggest missing piece. LLMs cannot currently invoke tools; the orchestrator has the dispatcher wired but the `process_text` loop doesn't parse tool calls from LLM responses and re-invoke. Without this, `KnowledgeSearchTool`, `WebSearchTool`, etc. are dead weight in production.

2. **Phase 3c — Code execution** — Docker sandbox, generate-then-run.

3. **Phase 3d — Productivity** — Calendar/Gmail/Drive via MCP.

4. **TUI client (Phase 1.7)** — a proper terminal UI instead of raw CLI for everyday use.

**To resume:**
1. Read `docs/sessions/latest.md` (this file)
2. Run `uv run pytest -q` in `apps/core/` to confirm green
3. Test with `uv run jarvis "hola"` — should answer in ~8s via DeepSeek Flash
4. Discuss with user what to tackle next (tool-call loop is the highest-value unlock)
