---
name: opencode-worker
description: Claude leads (plans, briefs, reviews) and OpenCode Go models write the code, to save Claude tokens. Use in any git repo for code changes over ~30 lines with a clear spec.
---

Claude decides and reviews; a cheaper OpenCode Go model explores, writes and runs the checks in an isolated copy. Spend your tokens only on decisions, briefs and review. Works in any git repo on the owner's Mac.

`W` below means `python3 ~/JARVIS/scripts/opencode_worker.py` (run it from inside the target repo, or pass `--repo PATH` to `run`).

## Delegate or not
- Delegate: well-specified code, tests, parsers, UI, mechanical refactors.
- Do it yourself: under ~30 lines, unknown root cause, or when the brief would be longer than the change.
- Security-sensitive code (redaction, confirmations, auth, secrets, untrusted content, architecture): design it yourself, delegate only the mechanical parts, read every line.
- Never put personal data or secrets in a brief.

## Loop
1. Split the work into tasks of 1–3 files with no shared files. Up to 3 independent tasks can run in parallel.
2. Commit first: the copy is made from `HEAD`; uncommitted work is not included.
3. Write a short brief to a scratch file (outside the repo). Point to files instead of pasting code; the worker reads them for free.
   ```
   Goal: one sentence.
   Interface: exact names and signatures.
   Rules: each with an edge-case example (input -> output).
   Files you may change: ...
   Done when: the checks below pass; add tests for every rule.
   ```
4. Run it in the background:
   ```bash
   W run NAME --brief /tmp/NAME.md --allow 'src/x/*' --allow 'tests/x/*' \
     --check 'uv run pytest -q tests/x' --check 'uv run ruff check src/x'
   ```
   It refuses to start when the shared Go allowance is over 65 % of the 5 h window (`--force` only if the owner says so). It prints only a JSON summary: checks, changed files, cost, patch path. Don't read the worker's logs unless it failed for no visible reason. If nothing happens for ~3 minutes, `W watch NAME` (the owner can run it too); usually a missing package or a stalled provider.
5. Review: check `out_of_scope_dropped` and the checks, then read `patch.diff` against the brief's rules. Green checks are not proof, since the worker wrote those tests: try one or two edge cases of your own.
6. Problems: write a short review file and `W fix NAME --brief /tmp/NAME-fix.md` (same session and copy). After 2 failed fixes, switch model (`--model`, starts a new session, so the brief must stand alone) or do it yourself.
7. `W apply NAME`, run the project's full checks in the real repo, commit following the repo's rules (for the owner's repos: authored as him, no AI or co-author trailers), then `W clean NAME`.

## Models
Only zero-data-retention models are in the list. Never add free or "contributor" models: they keep prompts or train on them.
- Default `deepseek-v4.1-flash`: correct on both benchmark tasks, ~3 min, ~0.01 % of the month each.
- Overloaded (429, `retries` > 0, timeout): `glm-5.3-flash` or `qwen3.8-flash`.
- Larger tasks or after a failed fix: `step-5` or `hy4`.
- Avoid `glm-5.4`: correct but ~4 % of the month per task.
`W usage` shows the allowance. Benchmark: `~/JARVIS/docs/evaluations/2026-12-15-opencode-models.md`.

## Per-repo setup
Optional `.opencode-worker.json` at the repo root: `setup` (commands run in the copy before the worker, e.g. installing dependencies), `check_dir` (where `--check` runs) and `shell` (extra commands the worker may run, e.g. `"cargo test*"`). Without it, setup is guessed from `uv.lock`, `package-lock.json` or `pnpm-lock.yaml`, and checks run from the root. If setup fails, add the file and `W clean NAME` before retrying.

## Isolation (don't weaken it)
Never run `opencode run` directly. The script makes a copy with no history, `.env` or untracked files; it does not load the owner's OpenCode config (its MCP servers reach real accounts, and `"enabled": false` doesn't stop them); it strips secrets from the environment; it denies all tools except file edits and a short shell allowlist; and macOS `sandbox-exec` blocks the real repo, `~/JARVIS` and personal folders. Network stays open, so this contains mistakes, not malicious code. The API key comes from `OPENCODE_API_KEY`, or else `~/JARVIS/.env`.
