# jarvis-core

Orchestrator: the brain of Jarvis. FastAPI service that classifies requests, routes to LLM providers, dispatches tools, and manages memory.

**Status:** Phase 1.1 — bootstrap. Only `/healthz` works.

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
```

## Layout

```
apps/core/
├── pyproject.toml
├── .python-version
├── src/jarvis_core/
│   ├── app.py        # FastAPI factory
│   ├── config.py     # Pydantic Settings, loads ../../.env
│   ├── health.py     # /healthz route
│   └── main.py       # entrypoint (uvicorn)
└── tests/
```
