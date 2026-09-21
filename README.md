# Jarvis
LET TECH BE ACCESSIBLE FOR EVERYONE
> Personal AI butler — a sovereign, multi-LLM, multi-device assistant with memory, voice, and the ability to improve itself.
>
> Mayordomo personal con IA — un asistente soberano, multi-LLM y multi-dispositivo con memoria, voz, y capacidad de mejorarse a sí mismo.

![Jarvis TUI — neural orb + live HUD](docs/assets/tui-neural-orb.png)

> **2026-09-14 implementation:** [persistent preferences](docs/memory-preferences.md)
> now support explicit save, automatic reuse, correction and forgetting, with a
> shared execution policy. Run `make test-all` for the Python apps. Restart Jarvis
> to load the code changes. [Semantic conversation history](docs/memory-history.md)
> now adds local ES/EN retrieval, validated backup and resumable indexing.
> **2026-09-15:** [conversation-owned browser tasks](docs/browser-tasks.md) add selected
> references, isolated tabs, scoped confirmations and bounded verified execution.
> **2026-09-21:** stronger browser postconditions and direct grounded follow-ups
> pass live fixture checks. The local planner diagnostic still fails; real-account/voice
> validation and durable autonomy remain pending. [Jev routing research](docs/research/2026-09-21-jev-routing.md)
> proposes a shadow pilot; no new provider is active.
>
> **2026-09-05 code audit:** the current implementation has confirmed gaps in conversational
> memory, client parity, routing policy and browser task execution. Start with the
> [audit](docs/reviews/2026-09-05-audit.md), [memory-first recovery plan](docs/reviews/2026-09-05-recovery-plan.md)
> and [project index](docs/project-index.md). The milestone summary below is historical;
> it is not a guarantee that every end-to-end path is currently functional.

> The Terminal UI on the Hub: animated neural orb at rest, live system/routing/tools HUD on the right, persona-aware conversation pane. This is the primary local interface (ADR 0009 / Phase 1.7).

**Status:** Phases 0–3 substantially complete. Brain core (orchestrator + memory + router + polished TUI), full voice layer (STT, TTS, wake word, speaker ID, voice loop, ambient/meeting mode), and capabilities (OS control, browser automation via BrowserOS-MCP, sandboxed code execution, personal-knowledge ingest, real-time data via CLI delegation, Google Calendar + Gmail) are functional — browsing Gmail/YouTube and reading mail by voice are validated live. In progress: voice quality & latency (local neural TTS via Kokoro, turn-taking — Silero VAD + Smart Turn v3 — and fully local STT via Parakeet-TDT/sherpa-onnx; all shipped, pending Hub validation) — see [`docs/research/voice-stack-2026.md`](docs/research/voice-stack-2026.md). Next: multi-device ecosystem (Phase 4). See [`docs/roadmap.md`](docs/roadmap.md) for the full breakdown.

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

Contributions are welcome — see [`CONTRIBUTING.md`](CONTRIBUTING.md) for setup, quality gates, and the non-negotiable rules (no personal data in the repo, human-in-the-loop for sensitive tools, untrusted external content, no auto-merge). Pick work from [`docs/roadmap.md`](docs/roadmap.md); design decisions live in the [ADRs](docs/decisions/).

## License

MIT — see [LICENSE](LICENSE). Code is open source; your data, secrets, and memory stay on your disk and never enter the repo.
