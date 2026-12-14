---
description: Resume work after a session restart — read latest handoff and confirm next step.
---

The user just opened a fresh session. Re-establish context per `CLAUDE.md` § "Cómo retomar después de un reinicio":

1. Read `docs/context.md` (compact map and status), then `docs/sessions/latest.md` (the latest handoff).
2. Skim `docs/architecture.md` and any ADRs in `docs/decisions/` referenced by the latest handoff.
3. Read `docs/roadmap.md` to identify the next unfinished sub-phase.
4. Run `git status` and `git log -5 --oneline` to confirm the working tree state matches what the handoff said.
5. Summarize to the user **in Spanish**, in 4-6 lines:
   - Última sub-fase completada (y commit).
   - Estado del working tree.
   - Próxima sub-fase per roadmap (con tamaño estimado).
   - Pre-requisitos pendientes (e.g. crear `.env`, generar keys, etc.).
6. Ask the user to confirm whether to continue with that sub-phase or pivot. **Do not start coding** until confirmed.
