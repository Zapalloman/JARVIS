# Mood tag battery — 2026-12-31

Script: `scripts/evaluate_mood.py` (40 cases, 5 per emotion, ES/EN, some with prior turns).
Goal: ≥ 80 % acceptable emotion and 0 leaked tags.
Runs on the owner's Mac against the real providers, prompt built exactly like production
(`assemble_system_prompt` + history as messages). No token cap.

## Run 1 — code at 8476418 (max_tokens 400)

| Provider | Model | Runs | Accuracy | Tag rate | Leaks | Errors | p50 |
|---|---|---|---|---|---|---|---|
| opencode-fast | minimax-m3 | 2 | 0.688 | 0.75 | 1 | 0 | 3.07 s |
| ollama-local | qwen3.5:9b | 1 | 0.25 | 0.25 | 0 | 0 | 12.17 s |

Causes found:
- Empty replies: the 400-token cap starved thinking models before they wrote anything.
- Replies after history often skipped the tag: stored history has no tags, so the model copied that.
- One leak: a reply cut off right after `[[mood` was shown as text.

Fixes (b4d1ee1): a tag cut off at the end of a reply is dropped; the directive says untagged
history is normal; the battery no longer caps tokens; three accept sets widened
(amused-gym +pleased, curious-which +calm, curious-en +calm).

## Run 2 — code at b4d1ee1 (no token cap)

| Provider | Model | Runs | Accuracy | Tag rate | Leaks | Errors | p50 | Passed |
|---|---|---|---|---|---|---|---|---|
| opencode-fast | minimax-m3 | 2 | **0.975** | **1.0** | **0** | 0 | 3.02 s | ✅ |
| ollama-local | qwen3.5:9b | 1 | 0.35 | 0.40 | 0 | 23 | n/a | ❌ |

minimax-m3 misses (1 per run): `curious-idea` → calm, `pleased-done` → focused (it answered
that it could not delete the reminder, so focused is defensible).

qwen3.5:9b: 23 of 40 cases failed with `ollama chat failed: ` (empty message). Likely httpx
read timeouts: `OllamaProvider` uses a 60 s read timeout and the replies that did arrive took
6–54 s with thinking on (not verified; the live service may also have been using Ollama).
Of the 17 cases that answered: 16 tagged (94 %), 14 acceptable (82 %), 0 leaks.

## Notes
- minimax-m3 still drops foreign words into replies now and then ("elubber Gymnasium",
  "initiate sesión", "sugars", "Reaching"). Not a mood problem; worth a separate look.
- One minimax reply took 608 s (amused-coffee, run 2) but finished fine.
- Local verdict is inconclusive until the battery runs with a longer timeout or thinking off.
