# Session handoff — documentation index and current-code audit

## Date / Date range

2026-09-05.

## Phase / sub-phase

Cross-cutting review and proposed recovery plan; no new capability phase implemented.

## Goal of this session

Review project documentation against the actual code, index it for future work and determine
what to improve or rebuild. The owner identified browser latency, misunderstood actions,
memory and manual operation as the main problems, then prioritized persistent preferences
and automatically reused context.

## What was done

- Reviewed baseline `36cddc5`, architecture/ADRs, roadmap, known issues, smoke reports,
  session history and current source entry points.
- Added `scripts/index_project.py` and generated `docs/project-index.md/json`: versioned
  text inventory, hashes, document headings, Python symbols/imports and module navigation.
- Added `scripts/review_probes.py`, exercising real orchestration with synthetic data and
  fake providers/browser operations. Results: `docs/reviews/2026-09-05-probes.json`.
- Wrote `docs/reviews/2026-09-05-audit.md` and `2026-09-05-recovery-plan.md` with findings,
  evidence, limits, proposed migration, trade-offs and acceptance scenarios.
- Added current-review pointers to README, PROGRESS and known issues; preserved historical
  notes. Updated the latest-handoff symlink.
- No application runtime changes, private-memory migration, service restarts, dependency
  upgrades, model/provider changes, paid calls, account actions, commits or deployment.

## Decisions taken in this session

1. **Owner priority:** persistent preferences automatically used across sessions, ahead of
   proactive scheduling or a general task-autonomy implementation.
2. **Recommendation, not yet implemented:** retain the stack and adapters; rebuild runtime
   composition, policy execution, memory/context and task/browser coordination incrementally.
3. **Next proposal:** fix the shared runtime/policy boundary needed to protect personal context,
   then ship explicit preference writes and automatic retrieval. Keep vector migration separate.

## What is NOT done (carry-over)

- All runtime defects in the audit remain open, including hash recall, unconnected preferences,
  redaction/fallback bypass, strict-local tool routing, host hybrid bootstrap and fill snapshots.
- Semantic index migration and actual preference persistence are not implemented.
- Full TUI test completion and existing type/lint debt remain unresolved.
- No new real-account BrowserOS latency/accuracy measurements or microphone/iPhone tests.
- PWA dependencies were absent, so its build/type/lint checks were not run.
- VPS, remote client transport, node RPC, durable task autonomy and proactive routines are future work.

## How to retake

1. Read `docs/reviews/2026-09-05-audit.md`, then the recovery plan. Do not resume the old VPS-first
   checklist automatically; the owner's current priority is automatic use of remembered preferences.
2. Reproduce probes with `apps/core/.venv/bin/python scripts/review_probes.py`.
3. Read `cli._build_memory`, `MemoryManager`, `LanceVectorStore`, the TUI bootstrap and
   `Orchestrator.process_text/begin_stream`. The existing SQL history is the authoritative data source.
4. Prepare the first bounded implementation described in the recovery plan. Large replacements
   should be discussed with the owner using the concrete alternatives already documented.
5. Regenerate the index with `python3 scripts/index_project.py`. It reads tracked working-tree
   files and skips its own outputs and private data; untracked additions appear after versioning.

## Risks / surprises

- Existing green unit tests do not exercise several active-path contracts. Synthetic providers
  demonstrate raw payloads bypassing the redactor and no fallback in orchestration.
- Standalone host-client has only two tools and treats `hybrid` as an unknown LLM provider.
- Full TUI pytest hangs during async/model-prewarm teardown; do not report the 88-test subset
  as a full green suite.
- Adding more historical context before repairing egress policy would amplify an existing gap.
- Browser state is shared globally within each process and not owned per conversation.

## Tests / validation status

Core: 912 passed / 5 skipped / one warning. Host: 167 passed. Full TUI: stopped at 180 seconds;
subset excluding `test_app_smoke.py` and `test_confirm_gate.py`: 88 passed. Ruff core: 14 findings;
host/TUI clean. Mypy core/host/TUI: 49/10/29 errors. Synthetic probes completed successfully.
Local health endpoint responded `ok`; this is liveness only. New review scripts pass Ruff
and compile. Full details and commands are in the audit; ephemeral raw logs are in
`/tmp/jarvis-review-20260905/`.

## Smoke tests pendientes (gate para avanzar)

- New memory acceptance flow — persist preference, restart, use it without reminder,
  correct it, forget it, verify provenance (pending implementation).
- ST-25 / ST-26 browser and voice — revalidate after relevant code changes; August smoke
  success is historical evidence, not an automatic pass for a new runtime.
- ST-21 / ST-22 and iPhone voice/browser — revalidate when client transport changes.

## Token / time budget used

No explicit token/time budget requested. Review artifacts and reproducible evidence saved;
no production implementation or commit included in this session.
