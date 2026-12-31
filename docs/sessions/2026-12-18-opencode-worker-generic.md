# Session handoff — dev tooling / opencode-worker skill

## Date / Date range
`2026-12-18`

## Phase / sub-phase
Dev tooling (outside the roadmap): Claude leads, OpenCode Go models write the code.

## Goal of this session
Turn the Jarvis-only `opencode-worker` draft (branch `claude/project-thread-czeibk`, never merged into `main`) into a skill that works on any git repo, so the owner can use it as a user-level skill and save Claude tokens.

## What was done
- `scripts/opencode_worker.py`: target repo is the one of the current dir (or `--repo`); per-repo `.opencode-worker.json` (`setup`, `check_dir`, `shell`), with setup guessed from lock files when absent; the target repo and `~/JARVIS` are always blocked by the sandbox; jobs live in `~/.cache/opencode-workers`.
- Allowance guard: `run` and `fix` refuse to start when the rolling (5 h) Go usage is over 65 % (`--force` to override). The usage response shape is parsed best effort; unknown shapes only warn.
- `fix --model X` switches model (new session, same copy).
- API key from `OPENCODE_API_KEY` or `~/JARVIS/.env` only (portability rule).
- `.opencode-worker.json` for Jarvis (uv sync in `apps/core`, checks from there).
- Skill rewritten for any repo, with a brief template; same text proposed as a user-level skill.
- Tests: `apps/core/tests/test_opencode_worker.py` (14 pass). Not run end to end here: the container has no `opencode` nor macOS `sandbox-exec`.

## Decisions taken in this session
- Generic over Jarvis-only, because the owner asked for a skill to code with, not a Jarvis feature. The script stays in this repo; the user-level skill calls `~/JARVIS/scripts/opencode_worker.py`.

## What is NOT done (carry-over)
- First real run on the Mac after merge (confirms the usage JSON shape for the 65 % guard).
- The Canvas commits on `claude/project-thread-czeibk` are still unmerged; this branch does not include them.

## How to retake
1. Merge the PR, `git pull` in `~/JARVIS`.
2. In any repo: write a brief, `python3 ~/JARVIS/scripts/opencode_worker.py run demo --brief b.md --allow 'x/*' --check '...'`.
3. If the guard warns "unknown usage format", look at `usage` output and add its key to `rolling_percent`.
