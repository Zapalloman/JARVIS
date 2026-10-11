# Session handoff — Recovery delivery 2 / browser selection close-out

## Date / Date range
`2026-10-10 .. 2026-10-11`

## Phase / sub-phase
Recovery plan delivery 2 (browser) — closing the selection / OpenCode session block left uncommitted in the [2026-10-10 handoff](2026-10-10-jarvis-improvement-handoff.md).

## Goal of this session
Review the whole project after the previous assistant's handoff, decide whether its pending work was worth finishing, and close that block so nothing lives only on the owner's disk.

## What was done
- Pushed the 25 local-only commits (`36cddc5..e60d8e6`) to `origin/main` (fast-forward, no rewrite).
- Committed the 15 pending files from the 2026-10-10 handoff (browser selection contract, compact selection prompt, abstention, OpenCode `x-opencode-session` headers, new tests, extended evaluator).
- Fixed the six new mypy errors in `apps/core/tests/llm/test_openai_compatible_provider.py` (misplaced `type: ignore[arg-type]`).
- Tightened `scripts/evaluate_browser.py`: a negative selection case passes only on a real abstention (`actor.selection_abstained` plus a successful `browser_select(ref="none")`). Provider errors, timeouts and duplicate-label rejections no longer count as hits; each record carries `negative_outcome` (`abstained`, `duplicate_rejected`, `selected_item`, `blocked`, `timeout`, `error`, `other`).
- Added the full project review: [docs/reviews/2026-10-10-claude-review.md](../reviews/2026-10-10-claude-review.md).

## Decisions taken in this session
- Finish the pending block (cheap, tested) but **do not continue the per-phrase rule backlog**. Next lever is model choice for personal tasks plus simplifying the intent pipeline. See the review, sections 3–4.
- Commits in this repo carry no co-author trailers (owner rule).

## What is NOT done (carry-over)
- Browser evaluations (`--selection`, `--llm`, contract) were not re-run: they need BrowserOS and the configured providers on the Hub.
- `make test-all` host/TUI suites not re-run (block does not touch them).
- Real-account / voice validation (handoff §9.B) still open.
- Docs listed in the handoff §9.A.7 (`browser-tasks.md`, known issues, smoke diary, project index) not updated; the review proposes consolidating docs instead.

## How to retake
1. On the Mac: discard the now-committed working-tree copies and pull (`git stash` or `git checkout -- .`, remove `apps/core/tests/browser/test_planning.py`, then `git pull`).
2. Re-run `scripts/evaluate_browser.py --selection` locally and save the report under `docs/evaluations/`.
3. Owner decision P1: stronger local model (recommended) vs. cloud-with-consent for personal browser tasks.

## Risks / surprises
- Production config is `JARVIS_STRICT_LOCAL_FOR_PERSONAL=true` with `ollama-local` → `qwen2.5:3b`; personal browser tasks therefore run on the model that scored 0/6. The 16/16 result was cloud + synthetic fixture.
- GitHub was ~2 months behind the Mac until this session.

## Tests / validation status
- Unit (core, cloud container, Linux): 1,045 passed, 7 skipped, 5 failed. The 5 failures are environment-only: 4 real-embedder tests (model download unavailable in the container) and 1 macOS app-alias test on Linux. Confirm on the Mac.
- mypy core: 38 errors / 18 files (was 44 with the pending block; all remaining are pre-existing).
- Ruff on changed Python: no new findings (pre-existing E501/I001/C420 in `scripts/evaluate_browser.py`).
- Manual smoke: none.

## Smoke tests pendientes (gate para avanzar)
- ST-25 — browser por voz (re-validate after reload) ⬜
- ST-26 — mic real (re-validate after reload) ⬜
