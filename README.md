<p align="center">
  <img src="docs/assets/jarvis-banner.png" alt="Jarvis — personal AI butler, open source" width="100%">
</p>

# Jarvis

**LET TECH BE ACCESSIBLE FOR EVERYONE**

> Personal AI butler — a sovereign, multi-LLM, multi-device assistant with memory, voice, and the ability to improve itself.
>
> Mayordomo personal con IA — un asistente soberano, multi-LLM y multi-dispositivo con memoria, voz, y capacidad de mejorarse a sí mismo.

## What it does today

- **Talks and listens** — Spanish/English voice loop with wake word, local speaker recognition (it only obeys its owner) and local or cloud speech-to-text.
- **Remembers** — encrypted local memory: preferences, semantic conversation history and a personal knowledge base.
- **Routes every request** — picks a local model (Ollama) or a cloud model per task; personal data follows a privacy policy with PII redaction.
- **Acts on the web** — drives a real browser (BrowserOS) for mail, calendar and other accounts, and asks before anything that sends, submits or pays.
- **Runs on your devices** — a Python core on your own machine (the "Hub"), a Terminal UI, and a PWA for the phone, including guided sign-in to the services you use (Conexiones) and reminders.

**Status:** early and personal. It runs on its author's Mac and has more than 1,100 automated tests and a scenario battery, but it has not been validated on other machines or with many real accounts yet. See [`docs/roadmap.md`](docs/roadmap.md) and [`PROGRESS.md`](PROGRESS.md) for the detail.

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
