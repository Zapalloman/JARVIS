# Jarvis

> Personal AI butler — a sovereign, multi-LLM, multi-device assistant with memory, voice, and the ability to improve itself.
>
> Mayordomo personal con IA — un asistente soberano, multi-LLM y multi-dispositivo con memoria, voz, y capacidad de mejorarse a sí mismo.

**Status:** Phase 0 complete (2026-04-28). Phase 1 (brain core) starting. Not functional yet.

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

## Quick start

Not yet. Phase 1 will bootstrap a minimal CLI; Phase 2 brings voice. See `docs/architecture.md` and `docs/decisions/` first.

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

## License

MIT — see [LICENSE](LICENSE). Code is open source; your data, secrets, and memory stay on your disk and never enter the repo.
