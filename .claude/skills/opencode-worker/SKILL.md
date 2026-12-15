---
name: opencode-worker
description: Delegate coding in the Jarvis repo to cheaper OpenCode Go models while Claude leads (plans, briefs, reviews, verifies). Use for any code change over ~30 lines with a clear spec: features, tests, refactors, bug fixes whose cause is known.
---

Claude decides and reviews; an OpenCode Go model explores, writes and runs tests in an isolated copy. Goal: spend the lead's tokens only on decisions. If you have no context yet, load `jarvis-context` first.

## Delegate or not
- Delegate: well-specified code, tests, parsers, UI, mechanical refactors.
- Do it yourself: under ~30 lines, unknown root cause, or a brief longer than the change.
- Design yourself, then delegate only the mechanical parts, and read every line: redaction, confirmations, auth, secrets, untrusted content, architecture.
- Never put personal data or secrets in a brief.

## Loop
1. Split the work into tasks of 1–3 files with no shared files. Independent tasks can run in parallel, up to 3.
2. Commit first: the copy is made from `HEAD`, so uncommitted work is not included.
3. Write the brief to a scratch file: goal, exact interface, rules with edge-case examples, files it may change, checks. Don't paste code it can read.
4. Run in the background:
   ```bash
   python3 scripts/opencode_worker.py run NAME --brief brief.md \
     --allow 'apps/core/src/jarvis_core/x/*' --allow 'apps/core/tests/x/*' \
     --check 'uv run pytest -q tests/x' --check 'uv run ruff check src/jarvis_core/x tests/x' --check 'uv run mypy src/jarvis_core/x'
   ```
   `watch` shows every worker live; the owner can run it too. More than ~3 minutes without news: look there, it is usually a missing package or a stalled provider.
   It prints only a summary: checks, changed files, estimated cost, patch path. Don't read the worker's log unless it failed for no visible reason.
5. Review `patch.diff` against the brief's rules. Passing checks are not proof: the worker wrote those tests. Try one or two edge cases of your own.
6. Problems: `fix NAME --brief review.md` (same session). After 2 failed fixes, do it yourself.
7. `apply NAME`, run the full suite in the real repo, commit as Javier without AI trailers, then `clean NAME`.

## Model (one run per task, 2026-12-15: `docs/evaluations/2026-12-15-opencode-models.md`)
- Default `deepseek-v4.1-flash`: correct on both tasks, ~3 min, ~0.01 % of the month each.
- If it is overloaded (429, `retries` > 0, timeout): `glm-5.3-flash` or `qwen3.8-flash`.
- Larger tasks, or after a failed fix: `step-5` or `hy4`. `glm-5.3` also works, but is slow.
- Avoid `glm-5.4`: correct, but ~4 % of the month in one task because its Go limit is $15.
- Only zero-data-retention models are allowed. Don't add free or "contributor" models: they keep or train on prompts.

`python3 scripts/opencode_worker.py usage` shows the allowance. Jarvis uses the same one, so don't launch tasks when `rolling` is over 65 %.

## Isolation (don't weaken)
The copy has no history, `.env` or `data/`. The owner's OpenCode config is not loaded, because its MCP servers reach real accounts and `"enabled": false` does not stop them. macOS `sandbox-exec` blocks the real repo and personal folders. Network stays open, so this contains mistakes, not malicious code.
