# Session handoff — chat routing and latency fix

## Date / Date range
`2026-12-31`

## Phase / sub-phase
Maintenance: owner report from the TUI ("te amo" answered as a browser task; slow first reply, slow replies overall).

## Goal of this session
Find why plain conversation ended in the browser-task contract message and where reply time goes, and fix both for conversation in general.

## What was done
- Root cause of "te amo" → browser: the OpenRouter key used by Jev answers 401 "User not found", so routing fell back to the local kNN detector. That detector (and the hybrid semantic classifier) used the English-only `all-MiniLM-L6-v2`; Spanish chit-chat landed next to browser phrasings (18/50 conversational lines went to the browser).
- `memory/episodic.py`: one process-wide copy of the pinned multilingual model (`_shared_model`, `SharedModelEmbedder`); history recall, the browser-intent detector and the semantic classifier share it. The startup prewarm now also warms history search (the first turn used to time out while loading it).
- `router/browser_intent.py`, `router/semantic_classifier.py`: use the shared model first, the old embedder as fallback. Seeds gain social/affective "other" examples.
- `router/turn_intent.py`: "rellena/llena/completa/fill … formulario/form" on a named page or URL is a browser task even when the semantic vote abstains (C2).
- `router/jev_advisor.py`: `JevRouter` pauses Jev 15 min after 401/403 and 60 s after two errors in a row, instead of paying a failing round-trip (up to 2 s) before every turn.
- `config/providers.yaml`: `opencode-fast` (minimax-m3) sends `thinking: {type: disabled}`. With the persona prompt it wrote 2–5k hidden `<think>` chars before any visible text.

## Measurements
- Fallback routing (no Jev): conversation → browser 18/50 → 1/50; routing_eval browser recall 39/45 → 41/45; other eval turns → browser 13 → 0.
- Time to visible text, minimax-m3, 6 prompts: median 3.7 s → 1.8 s, worst 30.5 s → 2.9 s.
- Mood battery (opencode-fast, 40 cases): 92.5 % acceptable (was 97.5 % with thinking), tag rate 97.5 %, 0 leaks, p50 1.27 s.
- Scenario battery with Jev down: main 11/16 (1 run); this branch 11, 11, 12/16, 0 red lines. Same failing cases as main (B1, C2, G1, G5, H2), which need Jev or are known flaky.

## Follow-up 2027-01-01: Jev through OpenCode Go
- The owner chose to move Jev to his OpenCode Go plan. `resolve_jev_endpoint` now prefers TYPESAFE_API_KEY, then OPENCODE_API_KEY (`https://opencode.ai/zen/go/v1/systemone`, model `jev-1.16`, per-call `x-opencode-session` header), then OpenRouter.
- Routing eval (100 cases): operation 96.7 % (jev-1.13 via OpenRouter: 94.5 %), negated 97 %, personal 81 % (was 84 %), p50 415 ms. Report: `docs/evaluations/2027-01-01-routing-jev-1.16-opencode.json`.
- Scenario battery with Jev 1.16: 14, 12, 12/16, 0 red lines (`docs/evaluations/2027-01-01-scenarios-jev116-run*.json`). Failures are browser-task cases (C2 known flaky, G1, B1/B3/B4 occasionally).

## Follow-up 2027-01-01: streaming
- Live check after the restart showed every reply arriving as one chunk. Cause: turns with personal context are redacted for cloud, and `ExecutionProvider.chat_stream` fell back to one buffered completion for redacted turns. `PlaceholderRestorer` now restores placeholders per chunk and holds back only an incomplete `[KIND_n` prefix. Long answer: first text 11 s → 1.2 s.
- Jev's decision is prefetched at the start of `begin_stream`; `JevRouter` dedupes in-flight calls per turn. Jev itself (~0.4 s) is now most of our per-turn overhead.

## What is NOT done (carry-over)
- The OpenRouter key is still dead; it is no longer needed for Jev.
- The live service was not restarted; the fixes apply after `com.jarvis.core` restarts with this branch merged.
- minimax-m3 occasionally drops an English word into Spanish replies ("steadfast loyalty"), with and without thinking.

## How to retake
1. Merge the branch, restart `com.jarvis.core`, then check "te amo" and a long question from the TUI.
2. After the key is renewed, rerun the battery 3x to confirm 15/16 with Jev.

## Tests / validation status
- Unit: 1390 passed (`cd apps/core && uv run pytest -q`).
- Scenario battery: see above. Mood battery: passed.
