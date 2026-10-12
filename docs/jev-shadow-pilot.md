# Jev routing pilot (shadow mode)

Owner-approved pilot (2026-10-11) to evaluate [TypeSafe Jev](https://docs.typesafe.ai/models)
as a single replacement for today's stacked intent layers (rule classifier, kNN
classifiers, modality cues, `TurnIntent`). Jev **never acts** during the pilot.

## What is sent
`POST https://api.typesafe.ai/v1/systemone`, model pinned to `jev-1.13.0`:

- `owner_request`: the owner's current utterance after local PII redaction.
- `browser_page_open`, `item_selected`: booleans.
- Four questions: `operation` (choice over the labels in `router/jev_advisor.py`),
  `negated`, `reference`, `personal` (noul).

Never sent: page text, email bodies, memories, history, tool output. Biometric
turns are skipped. TypeSafe does not train on inputs; zero data retention is
enterprise-only (checked 2026-10-11), so this is a conscious exception to
strict-local for the utterance only.

## Keys
Either `TYPESAFE_API_KEY` (direct, model `jev-1.13.0`) or `OPENROUTER_API_KEY`
(OpenRouter's `/api/v1/systemone`, model `typesafe/jev-1.13`, same price; it
forwards to TypeSafe). TypeSafe wins when both are set.

## Two ways to run it
1. **Offline comparison** on 100 synthetic ES/EN requests with gold labels
   (`scripts/fixtures/routing_eval.jsonl`):
   `apps/core/.venv/bin/python scripts/jev_routing_eval.py --report docs/evaluations/<date>-routing.json`
   (`--hybrid` uses the kNN classifier the Hub runs; needs its embedding model).
2. **Live shadow**: set `JARVIS_JEV_SHADOW=true` and a key in `.env`,
   restart Jarvis. Each turn appends `{text, current, jev}` to
   `data/jev_shadow.jsonl` (0600, git-ignored). The call runs in the background
   with a 2 s timeout and cannot delay or change a reply.

## Baseline (rules only, cloud container, 2026-10-11)
Operation accuracy 63.7% (negated turns excluded), negation 98%, personal 50%.
See `docs/evaluations/2026-10-11-routing-baseline-rules.json`. The hybrid kNN
classifier used on the Hub was not measured here.

## Decision rule
Promote Jev to the real router only if, on held-out cases, it beats the current
pipeline on operation accuracy without losing negation accuracy, with p95
latency acceptable from Chile, and with a local fallback when Jev errors,
times out or reports low confidence. Keep in-page item selection out of scope:
Jev's own limitations page lists dates-as-text and first-option bias.
