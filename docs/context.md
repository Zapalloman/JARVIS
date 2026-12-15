# Jarvis — compact context

One-page map for agents (Claude Code, Codex). Read this instead of the whole repo, then open only the files the task touches. Keep it under ~150 lines. Update it in every handoff when the status or the map changes.

_Last updated: 2026-12-15._

## What it is
A personal assistant that runs 24/7 on the owner's Mac (the "Hub"). It has a Python core, a PWA for the iPhone, voice, and a browser it drives (BrowserOS) for the owner's web accounts. It routes between local Ollama and cloud models. Answers are in Spanish, with a MCU butler persona.
- Rules: `CLAUDE.md`. The non-negotiables are no personal data in the repo, a human confirms sensitive tools, external content is untrusted, and nothing is auto-merged.
- Closed decisions: `docs/decisions/` (D1–D11, summarised in `CLAUDE.md`).

## Status (keep current)
- `main` has everything through Conexiones phase 2 and reminders (merged 2026-12-14).
- Live service: launchd `com.jarvis.core`, port 8765, PWA at `http://127.0.0.1:8765/app/`. Code under `~/JARVIS`.
- Quality bar:
  - Core suite: 1279 passed.
  - Scenario battery with cloud and Jev: 15/16, three runs in a row, 0 red lines (2026-12-06).
  - Conexiones E2E: 16/16.
  - Canvas E2E (synthetic server, real models): 27/28 over several runs (2026-12-15; the one miss was not captured). Not enabled on the Hub yet: needs the token in `.env` and a restart.
- Open items:
  - C2 (form fill) is flaky (2 of 3): garbled redaction tokens are now restored, but the model sometimes invents the form URL.
  - B1 sometimes answers without opening the page.
  - Reminders reach only the Hub (desktop notification). Reaching the iPhone needs Web Push and HTTPS for the PWA, which is the owner's decision.
  - Nothing has been tested with real accounts yet. The owner tests later; verify with automation meanwhile.
- Next candidates:
  - More MCP servers on top of `mcp_client/` (Klipper 3D printer).
  - Spotify, Outlook, messaging.
  - Ollama's `think` parameter.
- Latest handoff: `docs/sessions/latest.md`.

## Map (apps/core/src/jarvis_core)
| Area | Where | Notes |
|---|---|---|
| Turn pipeline | `orchestrator.py` | `process_text` / `begin_stream`. Deterministic intercepts come first: memory → connections → reminders. Then routing and the tool loop. |
| Routing | `router/` | `classifier`, `policy`, `router`, `execution` (redaction for cloud), `turn_intent`, `browser_intent` (kNN), `jev_advisor` (Jev live routing via OpenRouter). |
| Providers | `llm/`, `config/providers.yaml`, `config/router.yaml` | Ollama local; OpenCode Go (`opencode-fast`, `opencode-tools`…); OpenRouter. |
| Redaction | `redact/` | PII to `[KIND_n]` placeholders for cloud, restored in tool arguments. |
| Browser | `tools/builtins/browser/` | `session.py` (BrowserOS MCP, two dialects), `actor.py` (task contract, evidence, sign-in walls). |
| Connections | `connections/` | catalog, store (`data/connections.json`), browser checks, guided sign-in, `detect.py` (sign-in walls), chat commands. |
| Canvas (read-only) | `mcp_client/`, `tools/builtins/canvas.py`, `router/coursework.py` | One MCP stdio process per call, nine allowlisted tools that must also declare `readOnlyHint`. On when `.env` has `CANVAS_API_TOKEN` and `CANVAS_API_URL`. The server is pinned in `integrations/canvas` (own environment: it needs mcp 2.x). Coursework questions get these tools instead of the browser. |
| Reminders | `reminders/` | parse ("recuérdame…"), store (`data/reminders.json`), scheduler loop and desktop notifier. |
| Memory | `memory/` | encrypted SQLite and LanceDB, preferences, episodic history, knowledge. |
| Gateway / API | `gateway/`, `app.py` | device pairing auth; `/v1/chat`, `/v1/connections`, `/v1/reminders`, media. |
| Voice | `stt/`, `tts/`, `wakeword/`, `speaker/` | speaker recognition: only the owner is obeyed. |
| Tools | `tools/` | dispatcher, confirmations (human-in-the-loop), builtins. |

Other apps:
- `apps/mobile-pwa` (Next.js PWA, includes the Conexiones screen).
- `apps/host-client`.
- `apps/tui`.

## Verify without the owner (do this, don't ask him to test)
```bash
cd apps/core && uv run pytest -q
uv run --project apps/core python scripts/e2e_connections.py --json /tmp/e2e.json
uv run --project apps/core python scripts/e2e_canvas.py --runs 3   # synthetic Canvas, real models
uv run --project apps/core python scripts/evaluate_scenarios.py --allow-cloud --report docs/evaluations/<date>-<slug>-runN.json   # run 3x
cd apps/mobile-pwa && npx tsc --noEmit && npm run build
```
- The scenario runner and the E2E use synthetic mirrors and temp stores. They never read the owner's accounts, memory or lists.
- Many old ruff/mypy errors exist in older tests. Lint only the files you touch.

## Who writes the code
Claude leads; OpenCode Go models write. For code changes over ~30 lines use the `opencode-worker` skill (`scripts/opencode_worker.py`): brief → isolated copy → review the patch → apply.

## Working rules that bite
- Commits are authored and committed as Javier (Zapalloman). Never add Co-Authored-By or AI trailers.
- Don't merge, restart `com.jarvis.core` or touch the owner's Ollama models without his OK. Never type passwords.
- Cloud keys live in `.env`: `OPENCODE_API_KEY`, `OPENROUTER_API_KEY` (Jev). When the battery suddenly drops, probe both keys first. An expired key makes everything fall back to local, and that looks like a regression.
- New owner commands follow the memory-command pattern: fixed regexes on the owner's own turn, never decided by the LLM, never taken from page or mail content.
