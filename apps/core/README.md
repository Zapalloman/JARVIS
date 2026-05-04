# jarvis-core

Orchestrator: the brain of Jarvis. FastAPI service that classifies requests, routes to LLM providers, dispatches tools, and manages memory.

**Status:** Phase 1.5 complete (2026-05-03). Memory + LLM providers + router + async bridge + tool dispatcher all green (109 tests). The end-to-end CLI loop (Phase 1.6) is the next sub-phase. See `docs/sessions/latest.md`.

## Setup

Requires Python 3.11–3.13 (pin in `.python-version`). Install [uv](https://docs.astral.sh/uv/):

```bash
pipx install uv
```

Then from this directory:

```bash
uv sync --extra dev   # install runtime + dev deps in .venv
```

## Run

From repo root:

```bash
make dev              # uvicorn with reload
# or directly:
cd apps/core && uv run jarvis-core
```

Then:

```bash
curl http://127.0.0.1:8765/healthz
```

## Test / lint / type-check

From repo root:

```bash
make test       # pytest
make lint       # ruff
make typecheck  # mypy --strict
make check      # all three
```

## Developing without API keys / on a less powerful machine

The whole codebase is tested with mocks — `make check` is fully self-contained
and needs **no `.env`, no Ollama, no network**. Useful when working from a
laptop or before keys are in place.

What works without anything external:
- All 109 unit tests (router, classifier, policy, bridge, tools, memory, LLM
  adapters with mocked HTTP via `respx`).
- `make dev` boots FastAPI; `/healthz` returns ok.
- `import jarvis_core.tools`, `jarvis_core.router`, `jarvis_core.memory` all
  work; you can unit-test new components against the existing fakes.

What needs external dependencies:
- `jarvis-llm-smoke` and `jarvis-router-smoke --call` (real provider calls).
  The router smoke without `--call` only does classify+decide and still needs
  a reachable classifier provider — start Ollama with `qwen2.5:3b` *or* point
  it at an OpenAI-compatible endpoint via `config/router.yaml` overrides.
- Real cloud egress (NIM / DeepSeek / OpenRouter) requires the matching
  `*_API_KEY` in `.env` (see `.env.example`).
- `JARVIS_MASTER_KEY` must be set for the memory layer to encrypt at rest;
  generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

Minimal `.env` for laptop dev:
```bash
JARVIS_MASTER_KEY=<generated>
JARVIS_STRICT_LOCAL_FOR_PERSONAL=true
# everything else can stay empty
```

That's enough for `make dev`, `make check`, and writing/extending modules
that don't make outbound calls.

## Layout

```
apps/core/
├── pyproject.toml
├── .python-version
├── src/jarvis_core/
│   ├── app.py        # FastAPI factory
│   ├── config.py     # Pydantic Settings, loads ../../.env
│   ├── health.py     # /healthz route
│   ├── main.py       # entrypoint (uvicorn)
│   ├── memory/       # SQLite + LanceDB + Fernet encryption
│   ├── llm/          # provider ABC + Ollama / OpenAI-compatible adapters
│   ├── router/       # classifier + policy + sync route() + async bridge
│   └── tools/        # Tool ABC + dispatcher + safe builtins (get_time, recall)
└── tests/
```
