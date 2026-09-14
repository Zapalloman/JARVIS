# Session handoff — persistent preferences and execution boundary

## Date / Date range
2026-09-05–2026-09-14.

## Phase / sub-phase
Owner-approved recovery plan: delivery 0 prerequisites, 1A and structured 1B;
small `browser_fill` contract repair from delivery 2.

## Goal of this session
After reviewing the actual code and documenting the gaps, implement the owner's
first priority: remember explicit preferences and use them in later conversations
without repeating context. The owner approved proceeding and then asked to continue.

## What was done
- `memory/preferences.py`: encrypted, scoped, versioned preferences over `Fact`;
  additive partial unique index; serialized SQLite updates; deletion tombstones.
- `memory/conversation.py`: explicit owner memory flow; LLM identifies subjects/IDs,
  while values come directly from the current owner's text. Controlled confirmations
  follow committed writes. Inspection reads SQL without model inference.
- Both orchestrator paths load active preference data automatically, including empty
  state and sensitivity metadata. Dedicated memory turns are excluded from ordinary
  history/recall so explicit corrections and forgetting do not resurrect old values.
- `router/execution.py`: actual chat/stream/tool/override/bridge requests enforce
  context sensitivity, strict-local, configured retention, consent, redaction and
  fallback. Tool results survive inference retries; emitted native streams do not retry.
- Redaction preserves tool protocol metadata and JSON arguments, and uses one stable
  mapping across history/current messages/reasoning. Redacted streams are buffered.
- `runtime.py`: shared memory/classifier factories for CLI, host, gateway and TUI;
  symbolic `hybrid` is no longer looked up as a provider by standalone voice.
  TUI now owns memory/provider cleanup. Pilot tests do not initialize real ML/services.
- `browser_fill` returns the already-created page snapshot with the untrusted wrapper.
  Pruning includes fill observations and directs the model to the latest useful refs.
- `make test-all` / `scripts/check_apps.py`: all three Python test suites with temporary
  data, offline ML downloads, logs and timeouts. `scripts/smoke_preferences.py`: local
  inference only, temporary encrypted DB, save/reopen/use/correct/forget acceptance.
- Audit, recovery plan, reproducible probes and navigation index from the preceding
  review are retained; the review is explicitly a pre-implementation baseline.

## Decisions taken in this session
Keep SQLite, encryption, existing facts and useful adapters. Do not replace the whole
project or activate Google API tools. Scope the delivery to explicit preference memory;
semantic history migration remains a separate reversible change.

Live local inference initially copied an old value during a correction and later
emitted an extra `value` argument despite the schema. The application now derives the
saved value directly from the current owner statement, ignoring generated value fields.
This fixes the authority problem without trusting a second LLM interpretation.

Saved preferences and conversation history are personal context. Strict-local must
apply to the actual tool/model destination, even if that changes which model answers.
No privacy settings or provider configuration were weakened. The old personal-context
CLI delegation paths are blocked pending a separate execution-policy contract.

## What is NOT done (carry-over)
- `StubEmbedder` still powers episodic recall. No live vector data was reindexed;
  no automatic historical facts are injected into prompts.
- Full dispatcher parity/runtime ownership, TTS factory parity and distributed clients
  are not complete. Shared factories do not synchronize separate databases.
- Browser target resolution, tab/task ownership, pending-effect confirmation, success
  verification and cancellation need the next browser execution slice.
- No installed service/client was restarted; no user preference data or accounts were
  used in verification. Running processes must reload the new code.
- Existing lint/type debt remains (baseline below). PWA build was not run; its source
  was not modified and dependencies were absent during the audit.

## How to retake
1. Read [the feature contract](../memory-preferences.md) and
   [recovery plan](../reviews/2026-09-05-recovery-plan.md).
2. Run `make test-all`. For the local model acceptance scenario run
   `apps/core/.venv/bin/python scripts/smoke_preferences.py`.
3. Next memory work: versioned semantic index, backup/restore on a temporary copy,
   resumable reindex from encrypted SQL, record-count/relevance validation and rollback.
4. Next browser work: contextual intent and an actor with verified postconditions;
   reproduce “open that email” across turns before adding more routing keywords.
5. Regenerate the navigation index after staging new project files with
   `python3 scripts/index_project.py` (it indexes Git-known text files, not private data).

## Risks / surprises
Preference subject resolution remains model-dependent. Explicit unsupported/ambiguous
phrasing can be refused without changing memory; one preference per request is supported.
Bounds are 20 active preferences per scope, 500 characters/value and 80/label. Forgetting
removes active preference state, not all historical mentions or backup copies.

Redacted streams trade token-by-token display for reliable placeholder reversal. Each
inference has a 45-second attempt and 90-second total limit; these are not whole-task
deadlines. Browser repair is validated by contract tests, not a live account-speed claim.

## Tests / validation status
- **Core: 945 passed, 5 skipped**, one existing CLI timeout-mock warning (2026-09-14).
- **Host: 167 passed. TUI: 111 passed**, including previously hanging pilot suites.
- Initial live local smoke passed all five stages; rerun 2026-09-14 also passed.
  Latest observed times: save 2.87s, automatic use 2.63s, correction 0.95s, forget 0.92s.
  This small synthetic sample ran alongside the test suites, not as a benchmark.
- Real encrypted SQL + separate Python process verifies persistence; concurrency,
  scope, legacy migration, forged model values, privacy gates, metadata redaction,
  streaming failure and fresh browser refs have regression coverage.
- Static-check baseline: core Ruff 14 existing findings; host/TUI Ruff clean.
  Mypy core 49 errors/19 files; host 10/2; TUI 29/4. New code introduces no additional
  errors. No broad cleanup of unrelated historical test/type debt was bundled.
- `git diff --check` and changed-file Ruff checks passed.

## Smoke tests pendientes (gate para avanzar)
- ST-27 — explicit preference lifecycle with local inference: passed 2026-09-14.
- Before promoting the browser redesign, rerun ST-25/ST-26 for that redesign; the
  historical account/voice results are not treated as verification of this patch.

## Token / time budget used
No explicit token budget requested. Work includes the initial audit plus this
implementation and validation across the two dates above.
