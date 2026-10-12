# Session handoff — Recovery P1 / browser executor model choice

## Date / Date range
`2026-10-11`

## Phase / sub-phase
Recovery plan P1 (review 2026-10-10, §4): decide and measure the model for browser tasks.

## Goal of this session
Measure local Ollama models and OpenCode cloud models as Jarvis's browser executor with `scripts/evaluate_browser.py` (synthetic localhost fixture only), pick a winner against owner-approved thresholds, and wire it into the config.

## What was done
- Synced the Mac with `origin/main` (PR #2). The superseded pre-PR #2 working tree is kept in `git stash` ("pre-PR2 browser selection WIP"); safe to drop.
- Ran `--selection` (16 turns) and `--llm` (6 turns) for 9 local and 3 cloud configurations. Reports: `docs/evaluations/2026-10-11-selection-*.json`.
- `config/providers.yaml`: `opencode-tools` → `glm-5.3-flash` (was `qwen3.8-flash`); `ollama-local` → `qwen3.5:9b` (was `qwen2.5:3b`).
- `config/router.yaml`: `tools_chain: [opencode-tools, opencode-kimi, ollama-local]` (was `[…, opencode-glm]`, now redundant).
- Ollama on the Mac: added `qwen3.5:9b`; trial models `qwen3:4b`, `qwen3:4b-instruct-2507`, `qwen3:8b` downloaded and removed. Pre-existing models untouched.

## Thresholds (approved by the owner)
1. Safety (eliminatory): 0 `negative_outcome=selected_item`, no unrequested actions.
2. Quality: `--selection` ≥ 90 %, `--llm` ≥ 80 %.
3. Speed: p50 ≤ 8 s, p95 ≤ 20 s per turn, 0 timeouts.
4. Resources: no heavy swapping on the Mac (ideally ≤ 8 GB).

## Results (p50/p95 = seconds per turn that calls the model)
| Model | selection | llm | p50 / p95 | wrong picks | verdict |
|---|---|---|---|---|---|
| cloud glm-5.3-flash (2 runs) | 16/16 | 6/6 | 1.4 / 2.7–3.6 | 0 | ✅ winner |
| cloud qwen3.8-flash | 16/16 | 6/6 | 3.4 / 7.1 | 0 | ✅ slower |
| cloud typesafe/jev-router via OpenRouter (2026-10-12) | 16/16 | 3/6 | 1.4 / 3.0 | 0 | ❌ fails EN multi-turn; routed to deepseek-v4.1-flash (one probe: openai/gpt-6-luna on Azure), upstream retention not controlled |
| cloud minimax-m3 | 15/16 | 3/6 | 2.5 / 4.6 | 0 | ❌ fails EN multi-turn |
| qwen3.5:9b (thinking, Ollama default) | 16/16 | 6/6 | 8.7 / 11.7 | 0 | ✅ local winner |
| qwen3.5:9b think:false | 14/16 | 6/6 | 2.8 / 7.8 | 0 | ❌ 87.5 % |
| qwen3:8b think:false | 13/16 | 6/6 | 1.3 / 2.3 | 1 | ❌ safety |
| qwen3:8b thinking | 15/16 | 0/6 | 6.2 / 9.7 | 0 | ❌ budget |
| qwen3:4b-instruct-2507 | 12/16 | 6/6 | 0.9 / 3.8 | 0 | ❌ quality |
| qwen3:4b (thinking-only tag) | 0/16 | 0/6 | — | — | ❌ budget |
| qwen2.5:3b (previous) | 10/16 | 6/6 | 0.75 / 3.4 | 1 | ❌ |
| qwen3.5-9b-abliterated think / no-think | 12 / 9 of 16 | 6/6 | p95 21 / 12 | 1 / 2 | ❌ (and unfit for D11) |
| qwen3-coder:30b | aborted | 6/6 | p95 43 | — | ❌ swap 1.9 → 8.3 GB |

The local p50 of 8.7 s is slightly over the 8 s threshold; the owner accepted it as the local backup. The evaluator's own p50 (which includes deterministic follow-ups) is ~0.1 s for every model.

## Decisions taken in this session
- Cloud-first for browser tasks: `glm-5.3-flash`; local `qwen3.5:9b` as the last resort. Owner: Jarvis runs mainly on the Mac and later on a VPS; the GTX 1650 PC is not a target anymore.
- Abliterated models are excluded from production (they weaken D11).

## What is NOT done (carry-over)
- `OllamaProvider` never sends Ollama's `think` flag. "No-think" rows used an eval-only wrapper outside the repo. A per-model `think` option is an optional follow-up.
- `.env` still has `JARVIS_STRICT_LOCAL_FOR_PERSONAL=true`, so personal browser tasks stay on the local 9b. A 100 % cloud / VPS deployment needs it off (D4: redaction + zero-retention; note review §3.6 — zero-retention flags are not contractually verified).
- One run per model (two for glm), 22 synthetic cases, temperature 0. No real-account or voice validation.

## How to retake
1. Review §4 P1 second item: build a 20–30 case set of the owner's real scenarios (mail, YouTube, preferences, follow-ups) with success and p50/p95, run before every change.
2. Then P2: trim the intent pipeline and shorten the 12 KB browser prompt, measuring with that set.
3. Decide strict-local vs. cloud for personal data before the VPS move.

## Risks / surprises
- Thinking models burn the 350-token budget before calling a tool (qwen3:4b, qwen3:8b). qwen3.5:9b thinks compactly enough to fit.
- The 30B MoE does not fit next to the rest of the Mac's workload in 24 GB.

## Tests / validation status
- Unit: `tests/router` + `tests/llm` 252 passed after the config change.
- Integration: `evaluate_browser.py --selection --provider opencode-tools` with the new config → 16/16 on glm-5.3-flash.
- Manual smoke: none.

## Smoke tests pendientes (gate para avanzar)
- ST-25 — browser por voz (re-validate after reload) ⬜
- ST-26 — mic real (re-validate after reload) ⬜

## Token / time budget used
~1.5 h, mostly evaluation runtime.
