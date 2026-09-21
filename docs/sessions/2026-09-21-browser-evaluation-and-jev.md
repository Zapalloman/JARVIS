# Session handoff — browser evidence, repeatable evaluation and Jev research

## Date / Date range
2026-09-21, America/Santiago.

## Phase / sub-phase
Recovery delivery 2 continuation. Delivery 3 remains gated by model-driven and voice validation.

## Goal of this session
Continue the remaining recovery work and, at the owner's request, investigate
TypeSafe Jev for routing. The owner supplied the official launch article during
implementation. No extra approval was needed for the already-approved browser work.

## What was done
- Extended `TurnIntent` with explicit URL/site and compound postcondition requirements.
  Open/read needs both operations; opening the latest item is not inbox inspection.
- Added `browser/evidence.py`: exact query, expected origin and results path checks;
  reject wrong domains, substring matches, fragments and duplicate query values.
- Actor completion now checks the owner's explicit URL and selected-item navigation.
  A subsequent page operation invalidates previously extracted-body evidence.
- Detected BrowserOS's upstream truncation footer. The live server can return ~5k
  characters plus a saved-file notice, so a short result does not prove full reading.
  Upstream and local truncation prevent complete-read claims.
- Orchestrator opens an explicit initial URL before model planning. Grounded
  open/read references on fresh observations can finish without a response-model call.
  Read output is quoted source text with transport envelopes removed.
- Added repeatable real BrowserOS evaluation, separating scripted contract cases,
  fixture-grounded orchestrator follow-ups and full local-model workflows.
- Preserved negative local-model findings instead of conflating unit/scripted success
  with end-to-end model success. Added regression coverage for the new contracts.
- Researched Jev from its official article, API/model/SDK/limitations/privacy docs
  and evaluation methodology. Added an architecture-specific shadow-pilot proposal.
- Updated progress, feature docs, known issues, smoke diary, recovery plan and index.
- Parent commit: `260b2fd`; this handoff ships with the current implementation commit.

## Decisions taken in this session
Keep exact URL matching, state ownership, approval and completion in code. Jev could
advise bounded semantic choices, but should not become the authority for privacy or
successful execution. Its remote API also cannot replace the current mandatory local
sensitivity classifier directly. No new provider, dependency or privacy-policy setting
was activated. No cloud inference or TypeSafe API request was made.

The browser fixture initially exposed an upstream truncation bug (23/24); the fix
passes all 24 cases. A live local-model diagnostic exposed missing/invalid selections
and repeated calls. Explicit URL preflight and grounded follow-up execution address
unnecessary planning at known boundaries; they do not solve arbitrary initial selection.

## What is NOT done (carry-over)
- Full local `qwen2.5:3b` browser workflow is not reliable: final diagnostic 0/6 turns.
  The configured production cloud tools model was not evaluated in this local-only run.
- Real-account Gmail/YouTube, microphone/TTS and ST-25/ST-26 revalidation. No claim
  of 30% overall speed improvement, representative success rate or completed delivery 2.
- Ordered references, broad compound planning, full business-effect postconditions,
  long-document continuation and independent signed-in identity verification.
- Durable autonomous tasks, proactive routines, unified clients and 24/7 distribution.
- Jev runtime integration, measured Spanish accuracy/latency and verified account-specific
  ZDR. Research supports a synthetic/public shadow pilot, not production activation.
- Running Jarvis processes were not restarted; no owner account actions, push or deployment.

## How to retake
1. Read [browser contract](../browser-tasks.md), [results](../evaluations/2026-09-21-browser.json)
   and [Jev assessment](../research/2026-09-21-jev-routing.md).
2. `make test-all`.
3. `apps/core/.venv/bin/python scripts/evaluate_browser.py --report /tmp/browser-contract.json`.
4. Repeat with `--grounded` to test the real orchestrator after a fixture-selected target.
5. Repeat with `--llm` for the full local planner diagnostic. A nonzero exit is expected
   while its failures remain; do not change assertions merely to mark it green.
6. Improve/evaluate initial target selection and planner choice on held-out bilingual
   tasks, including production routing with the appropriate privacy/consent boundary.
   Then reload the running application and revalidate voice before starting delivery 3.
7. For Jev, prepare a labeled synthetic/public shadow evaluation when access is available.
   Pin `jev-1.13.0`, enforce deadlines/fallback and compare against local rules/kNN.

## Risks / surprises
- Small-model behavior varied between runs; retained final strict diagnostic is 0/6.
  A prior run selected a target but exhausted rounds; that is not a completed turn.
- Full workflow failure does not contradict 4/4 grounded follow-up success: the latter
  deliberately supplies the observed selection and isolates the executor boundary.
- `tool_calls` in reports counts dispatcher invocations, excluding internal preflight
  snapshot calls. Timings include them. Mixed-case latency includes quick rejected turns.
- Jev documents weak English-to-other-language parity, literal/indirect reasoning
  limitations and adversarial-state susceptibility. Typed output can still be wrong.
- TypeSafe offers enterprise ZDR separately. “No training on input” is not equivalent
  to default zero retention under Jarvis's existing provider policy.

## Tests / validation status
- Python suites: **core 1,033 passed / 5 skipped, host 167 passed, TUI 111 passed**
  (**1,311 total**); pre-existing timeout-mock warning remains.
- Changed Python Ruff clean. Focused new evidence/actor/extract/tests mypy passes;
  full core mypy remains **49 errors / 19 files** (pre-existing debt).
- Real BrowserOS: **24/24 scripted checks**; warm mixed-case p50 0.215 s / p95 0.249 s.
- Real orchestrator, seeded target: **4/4 ES/EN follow-ups**, zero response-model calls;
  final mixed open/read p50 0.018 s / p95 0.073 s. Synthetic fixture, not production speed.
- Full local planner diagnostic: **0/6 final turns**. Recorded in the evaluation JSON.
- Jev: documentary research only; no measured API performance or accuracy.

## Smoke tests pendientes (gate para avanzar)
- ST-30 scripted and grounded execution: passed 2026-09-21.
- ST-30 full local-model diagnostic: NOT passed.
- ST-25/ST-26 account/voice revalidation remains pending before delivery 3.

## Token / time budget used
No explicit token budget requested.
