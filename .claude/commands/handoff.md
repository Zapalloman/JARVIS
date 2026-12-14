---
description: Close the current Jarvis session — write handoff, commit, summarize.
---

Close the current session following the ritual in `CLAUDE.md` § "Cómo cerrar una sesión":

1. Verify the working tree compiles / tests pass (`make check` if applicable).
2. Determine the current sub-phase from context and `docs/roadmap.md`.
3. Write a new handoff at `docs/sessions/<YYYY-MM-DD>-<slug>.md` following `docs/handoff-template.md`. Include:
   - Phase / sub-phase
   - Goal of this session
   - What was done (bullets)
   - Decisions taken (with brief rationale)
   - Verification (commands run + results)
   - What is NOT done (carry-over)
   - How to retake (concrete first task next session)
   - Risks / surprises
   - Tests / validation status
4. Update `docs/sessions/latest.md` to point to the new handoff (symlink or copy), and refresh `docs/context.md` (status, map, "Last updated").
5. Stage relevant changes and commit with a descriptive message. Do NOT push unless the user asks.
6. Summarize to the user in 2-3 lines (Spanish): qué quedó hecho y qué sigue.

Do NOT:
- Commit secrets, `.env`, or anything from `data/`, `memory/`, `recordings/`, `voiceprints/`, `secrets/`.
- Push to remote without explicit user confirmation.
- Skip pre-commit hooks (`--no-verify`).
