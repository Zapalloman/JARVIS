# Session handoff — semantic conversation history

## Date / Date range
2026-09-14 (America/Santiago; some logs are UTC 2026-09-15).

## Phase / sub-phase
Owner-approved recovery delivery 1B (automatic episodic context) and 1C (semantic index).

## Goal of this session
After delivering persistent preferences, the owner chose the next memory block:
reuse context from historical conversations without having to repeat it. Implement,
validate and prepare the local dataset, keeping the prior encrypted records intact.

## What was done
- New `memory/episodic.py`: pinned multilingual CPU embedder, separate versioned
  Lance table/schema metadata, SQL-hydrated excerpts, automatic bounded retrieval.
- Encrypted online SQLite snapshot; in-memory restore validates integrity and
  decryptability before indexing. Atomic 0600 artifact under ignored runtime storage.
- Additive `episodic_receipts`: missing receipts form the durable queue, with
  idempotent chunk upserts, bounded batches, process locking and count validation.
- SQL writes survive unavailable indexing. Startup/notifications/30-second polling
  repair pending records. Cleanup drains native operations before releasing resources.
- Both orchestrator paths inject escaped history as personal data, preserve current
  request priority, and retain guidance through chat-only prompt rebuilding.
- A narrow generic “what did we discuss yesterday” path uses local date boundaries.
- `recall` tool excerpts are also escaped untrusted data. Configuration rollback
  disables automatic recall and hash fallback without deleting SQL/preferences.
- Added repeatable semantic/lifecycle/local-LLM smoke and resumable admin reindex script.
- Updated feature docs, progress, recovery plan, known issues, environment example
  and project navigation index.

## Decisions taken in this session
Reuse sentence-transformers/SQLite/Lance rather than change the storage stack or
introduce cloud embeddings. The installed English-oriented model failed the initial
cross-language/distractor probes. The pinned multilingual candidate passes 21
calibration cases at cosine 0.45; stricter 0.50/0.55 floors missed useful paraphrases.
This small set is calibration evidence, not a general retrieval accuracy claim.

Index 320-character overlapping excerpts. Token-dense text uses multiple token windows
and normalized mean pooling, avoiding silent truncation. Provenance and strong current
request/preference priority remain necessary because semantic similarity is not proof
that an old statement is true or still applicable.

The source database was migrated locally after synthetic validation: **103 eligible
turns, 103 completed receipts**, index `episodic_v1_34aa419dc3475931`, validated backup.
Existing `memory_chunks` and knowledge-document indexes were left untouched. No
service restart, cloud conversation transfer, account action or deployment was done.

## What is NOT done (carry-over)
- Contextual BrowserOS target resolution, per-task tab ownership, verified outcomes,
  bounded recovery/cancellation and representative speed/success evaluation.
- Durable autonomous tasks and fully unified/distributed clients.
- Arbitrary temporal requests, whole-day summaries, exhaustive recall, full historical
  erasure or conversion of historical observations into stable preferences.
- A dedicated UI indicator for history health; current degradation is prompt status
  and content-free logs. The installed processes still need reload.
- Existing static debt and absent PWA build remain outside this slice.

## How to retake
1. Read [history contract](../memory-history.md) and [recovery plan](../reviews/2026-09-05-recovery-plan.md).
2. `make test-all`; `apps/core/.venv/bin/python scripts/smoke_history.py --llm`.
3. For another machine, add `--download` once to prepare public local model weights.
4. Reindex/resume via `apps/core/.venv/bin/python scripts/history_memory.py --timeout 600`.
5. Roll back retrieval with `JARVIS_HISTORY_RECALL_ENABLED=false` and restart; preserve
   SQL and snapshots. This avoids losing turns recorded since the original snapshot.
6. Next implementation: BrowserOS task context and verified completion, as already
   discussed with the owner. Rerun ST-25/ST-26 for the new browser behavior.

## Risks / surprises
- One ad-hoc synthetic probe initially constructed `Settings` with field names;
  validation aliases caused those paths to be ignored. Its two synthetic sessions
  were removed using the probe's unique encryption key, exact content allowlist and
  single-turn-session checks. No pre-existing owner turns were changed. Committed
  smoke scripts use `model_copy(update=...)` and assert isolated resolved paths.
- Lance can reject incompatible schemas before our explicit metadata check; the
  regression checks rejection rather than a dependency-specific exact error string.
- Native inference cannot be forcibly interrupted by asyncio. Response waiting is
  bounded to 0.8 seconds and one in-flight search; shutdown waits for native cleanup.
- A pending batch can skip automatic recall temporarily. Cold start needs model warmup;
  missing weights leave encrypted SQL and preferences usable, with retries and no hash fallback.
- The one-time encrypted backup is not a recurring backup service. Very large databases
  require more RAM for the current in-memory snapshot/restore implementation.

## Tests / validation status
- All three app suites pass: **core 961 passed / 5 skipped, host 167 passed, TUI 111
  passed** (1,239 total). One pre-existing timeout-mock coroutine warning remains.
- Core mypy: unchanged **49 errors / 19 files**; focused new memory/runtime/tests pass.
- Changed code Ruff clean; prior unrelated lint/type debt preserved.
- Real model: **21/21** calibration queries; restart, separate-process retrieval and
  real local LLM reuse all pass. No general tools or cloud permitted in the smoke.
- Real source migration: encrypted backup/restore validation and counts pass.

## Smoke tests pendientes (gate para avanzar)
- ST-28 — semantic history lifecycle: passed 2026-09-14.
- ST-25/ST-26 must be rerun when the browser redesign is implemented.

## Token / time budget used
No explicit token budget requested.
