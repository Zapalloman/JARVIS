# Jarvis

> Personal AI butler — a sovereign, multi-LLM, multi-device assistant with memory, voice, and the ability to improve itself.
>
> Mayordomo personal con IA — un asistente soberano, multi-LLM y multi-dispositivo con memoria, voz, y capacidad de mejorarse a sí mismo.

![Jarvis TUI — neural orb + live HUD](docs/assets/tui-neural-orb.png)

> The Terminal UI on the Hub: animated neural orb at rest, live system/routing/tools HUD on the right, persona-aware conversation pane. This is the primary local interface (ADR 0009 / Phase 1.7).

**Status:** Phases 0–3 substantially complete. Brain core (orchestrator + memory + router + polished TUI), full voice layer (STT, TTS, wake word, speaker ID, voice loop, ambient/meeting mode), and capabilities (OS control, browser automation, sandboxed code execution, personal-knowledge ingest, real-time data via CLI delegation, Google Calendar) are functional. In progress: Gmail + Drive (Phase 3d.2/3.3). Next: multi-device ecosystem (Phase 4). See [`docs/roadmap.md`](docs/roadmap.md) for the full breakdown.

- Design: [`docs/architecture.md`](docs/architecture.md)
- Decisions (ADRs): [`docs/decisions/`](docs/decisions/)
- Phase plan & sub-phases: [`docs/roadmap.md`](docs/roadmap.md)
- Latest session handoff: [`docs/sessions/latest.md`](docs/sessions/latest.md)

---

## Vision / Visión

Jarvis is a personal AI assistant inspired by Tony Stark's J.A.R.V.I.S. It runs 24/7 on your own hardware, talks to you by voice, manages your tasks/calendar/code/devices, and routes each request to the most cost-effective LLM (local first, cloud only when needed). The "brain" — memory, context, decision making — lives in the system, not in any single LLM. Self-improving via human-approved pull requests.

Jarvis es un asistente personal de IA inspirado en el J.A.R.V.I.S. de Tony Stark. Corre 24/7 en tu propio hardware, te habla por voz, gestiona tus tareas/calendario/código/dispositivos, y enruta cada petición al LLM más costo-efectivo (local primero, cloud solo cuando hace falta). El "cerebro" — memoria, contexto, decisiones — vive en el sistema, no en una LLM única. Se auto-mejora vía pull requests aprobadas por un humano.

## Why this exists / Por qué existe

Existing agent frameworks burn tokens, ignore privacy, and lock you into one provider. Jarvis is opinionated about: privacy by default (personal data prefers local models), cost-aware routing (cheap models for cheap tasks), modular providers (swap LLMs without touching business logic), and human-in-the-loop for any sensitive action.

## Quick start / Inicio rápido

The core orchestrator, Terminal UI (TUI), and voice loop are all functional.

1. **Environment:** Copy `.env.example` to `.env` and set `JARVIS_MASTER_KEY` (run `python -c "import secrets; print(secrets.token_urlsafe(48))"` to generate one).
2. **Install core dependencies:**
   ```bash
   make install        # uses uv; alternatively: cd apps/core && pip install -e ".[dev]"
   ```
3. **Run the backend (FastAPI orchestrator):**
   ```bash
   make dev
   ```
4. **Run the Terminal UI:**
   ```bash
   cd apps/tui
   uv sync --extra dev && uv run jarvis-tui
   # or without uv: python3 -m venv .venv && .venv/bin/pip install -e ".[dev]" -e "../core" && .venv/bin/jarvis-tui
   ```
5. **Run the voice loop (Hub PC only — requires mic + GPU):**
   ```bash
   cd apps/host-client
   jarvis-enroll           # first time: record your voiceprint
   jarvis-host             # wake word ("hey Jarvis") loop
   jarvis-host --ambient   # + ambient/meeting mode (Ctrl+Shift+A for quick summary)
   ```

For detailed development instructions, offline usage without keys, or testing, see [`apps/core/README.md`](apps/core/README.md).

## Repo structure

```
jarvis/
├── apps/         # deployable applications (core service, clients)
├── packages/     # shared libraries
├── docs/
│   ├── architecture.md         # system design (start here)
│   ├── decisions/              # ADRs (architecture decision records)
│   └── handoff-template.md     # session handoff format
├── scripts/      # dev/ops scripts
└── CLAUDE.md     # instructions for Claude Code working on this repo
```

## Contributing

Contributions are welcome. Before you start:

1. **Read [`CLAUDE.md`](CLAUDE.md)** — it documents the working style (discuss before building, short retakable phases, decisions checkpointed to disk) and the non-negotiable rules.
2. **Read [`docs/architecture.md`](docs/architecture.md) and the [ADRs](docs/decisions/)** — design decisions are recorded; if you want to change one, open an issue proposing a new ADR rather than diverging silently.
3. **Pick work from [`docs/roadmap.md`](docs/roadmap.md)** — it's broken into sub-phases sized for a single session, each with explicit goal, deliverables, and exit criteria. New ideas that don't fit → propose a sub-phase, don't sneak it in.

**Hard rules for any contribution:**
- **No personal data in the repo.** Memory, voiceprints, transcripts, secrets live under `data/`, `memory/`, `secrets/`, `.env` — all gitignored. The pre-commit no-secrets hook must pass.
- **Sensitive tools require human-in-the-loop confirmation** (sending mail, running code, spending money, modifying user files). There is no "the LLM approved it".
- **External content is untrusted** — emails, web pages, uploaded files are wrapped and never treated as instructions (ADR 0011).
- **No auto-merge.** Self-improvement PRs and all others go through human review.

Tooling: `make test`, `make lint`, `make typecheck` (`ruff` + `mypy --strict` + `pytest`). Run `pre-commit run --all-files` before pushing. Code/identifiers/docs in English; the assistant speaks Spanish by default (ADR 0001/0005).

## License

MIT — see [LICENSE](LICENSE). Code is open source; your data, secrets, and memory stay on your disk and never enter the repo.
