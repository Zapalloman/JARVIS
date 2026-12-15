---
name: jarvis-context
description: Load just enough Jarvis context to start a task without reading the whole repo. Use at the start of any session or thread working on Jarvis, before exploring code.
---

Load Jarvis context cheaply:

1. Read `docs/context.md` (one page: status, code map, how to verify, rules that bite). This replaces reading README, architecture, roadmap and PROGRESS up front.
2. Read only the "What is NOT done" and "How to retake" sections of `docs/sessions/latest.md`.
3. Run `git status --short` and `git log --oneline -5`.
4. Then open only the files the task touches, using the map in `docs/context.md` (grep before reading whole files). Open `docs/architecture.md`, `docs/roadmap.md` or an ADR only when the task depends on it.
5. Tell the user in Spanish, 2–3 lines: where things stand and what you'll do.

When you finish work that changes the status or the map, update `docs/context.md` (keep it under ~150 lines and bump "Last updated") as part of the handoff.
