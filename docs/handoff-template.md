# Session handoff — `<phase>` / `<sub-phase>`

> Copy this template to `docs/sessions/YYYY-MM-DD-<slug>.md` at the END of every Claude Code session. Also update `docs/sessions/latest.md` to point at this file. Future sessions read `latest.md` first to retake context.

## Date / Date range
`YYYY-MM-DD` (single session) or `YYYY-MM-DD .. YYYY-MM-DD`

## Phase / sub-phase
e.g. `Phase 1.2 — Memory store bootstrap`

## Goal of this session
One paragraph. What we set out to do.

## What was done
- Bullet list of concrete changes (files added/modified, decisions taken).
- Reference commits: `abc1234 — short message`.
- Reference ADRs created/updated: `docs/decisions/00XX-...md`.

## Decisions taken in this session
For each decision: what, why, alternatives considered. If significant, also create an ADR.

## What is NOT done (carry-over)
- Open items, half-done work, parking-lot tasks.
- Be precise: file paths, function names, the specific blocker.

## How to retake
Concrete next steps a future session can pick up cold:
1. ...
2. ...
3. ...

## Risks / surprises
Anything unexpected: a library that didn't behave, a model that's slower than expected, a constraint we discovered. Future-you will thank present-you.

## Tests / validation status
- Unit: pass / fail / not run
- Integration: pass / fail / not run
- Manual smoke: what was tried and what happened

## Smoke tests pendientes (gate para avanzar)
List the ST-XX entries from `docs/smoke-test-diary.md` that must pass before the next phase
starts. Format: `- ST-XX — <title> (⬜ pending / ✅ passed YYYY-MM-DD)`

> If any smoke test is listed here as ⬜, the next phase does NOT start until it is green.

## Token / time budget used
Rough estimate. Helps calibrate how much fits in a session.
