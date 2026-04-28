# Session handoff — Phase 1.1 / Python project bootstrap

## Date
2026-04-28

## Phase / sub-phase
Phase 1.1 — Python project bootstrap (S, completed in same session as roadmap creation).

## Goal of this session
Make `apps/core/` a real Python project that lints, types, tests, and serves a `/healthz` endpoint. Set up pre-commit + secret scanner.

## What was done

- Added `docs/roadmap.md` with phase-by-sub-phase breakdown (committed `77555ef`).
- Bootstrapped `apps/core/` Python package using the src-layout:
  - `pyproject.toml` (hatchling build backend; managed by `uv`).
  - `src/jarvis_core/`: `config.py` (Pydantic Settings reading repo-root `.env`), `app.py` (FastAPI factory), `health.py` (`/healthz`), `main.py` (entrypoint), `__init__.py`, `py.typed`.
  - `tests/`: `conftest.py` (TestClient fixture), `test_health.py` (2 tests).
  - `.python-version` pinned to `3.12` (avoids 3.14 wheel-coverage issues for downstream ML libs).
  - `README.md` for the app.
- Tooling configured in `pyproject.toml`: ruff (E/W/F/I/B/UP/RUF/C4/N/PT/SIM/ASYNC), mypy `strict = true` with `pydantic.mypy` plugin, pytest with asyncio auto-mode.
- Root `.pre-commit-config.yaml` — std hooks + ruff + ruff-format + local `check-no-secrets`.
- `scripts/check-no-secrets.sh` — refuses commits containing common secret patterns (generic API keys, AWS, GitHub, Anthropic, OpenAI, Google, JWT-like, private key blocks).
- `Makefile` at repo root with `install`, `dev`, `test`, `lint`, `format`, `typecheck`, `check`, `pre-commit-install`, `clean`.
- Installed `uv` (0.11.8) and `pre-commit` (4.6.0) via pipx.
- Synced deps with `uv sync --extra dev` — created `.venv` with Python 3.12.13.
- Removed the now-redundant `apps/.gitkeep`.

## Decisions taken in this session

- **Deviation from roadmap:** mypy moved out of pre-commit into `make typecheck`. Reason: mypy hooks are slow (re-resolve env on every run); CI in Phase 6 will catch missed runs. Documented in `.pre-commit-config.yaml`.
- **Build backend:** hatchling (works natively with uv; lighter than poetry-core).
- **`.env` discovery:** `config.py` resolves `parents[4]` from itself to find repo root deterministically — no `cwd`-dependent surprises.
- **`Settings` class:** uses explicit `validation_alias=` per field instead of `env_prefix`, because `.env.example` mixes prefixed (`JARVIS_*`) and unprefixed (`ANTHROPIC_API_KEY`, etc.) names.

## Verification — all green

- `uv run pytest` → 2 passed.
- `uv run ruff check .` → All checks passed.
- `uv run mypy` → Success: no issues found in 8 source files.
- `uv run jarvis-core` → server up on `127.0.0.1:8765`.
- `curl /healthz` → `{"status":"ok","version":"0.1.0"}`.
- `pre-commit run --all-files` → all hooks pass.

## What is NOT done (carry-over)

- This sub-phase did not yet exercise the `.env` loader against a real `.env` (no real `.env` exists in the working copy — only `.env.example`). First task in 1.2 should validate by setting `JARVIS_MASTER_KEY` etc.
- No CI yet (deferred to Phase 6).
- No structured logging yet (using uvicorn defaults). Will add in Phase 6 observability.

## How to retake (start of Phase 1.2)

Phase 1.2 is **Memory store** (M, ≤90 min). Roadmap entry in `docs/roadmap.md`. Outline:
1. Add deps: `sqlalchemy>=2`, `aiosqlite`, `cryptography`, `lancedb`, plus a small embedding library (or leave embedding stubbed and decide in 1.3).
2. `src/jarvis_core/memory/`: `db.py`, `models.py` (Session, Turn, Fact, AuditLog, ToolCall, Device), `vector.py`, `crypto.py`, `manager.py`.
3. Migrations: keep simple — `Base.metadata.create_all()` on first run for now (Alembic later when schema stabilizes).
4. Tests: encryption round-trip, write/read, vector recall hit.

Before starting, copy `.env.example` to `.env` and generate `JARVIS_MASTER_KEY` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).

## Risks / surprises

- System Python is 3.14.4 (very fresh); pinning project to 3.12 is the right call until ML deps catch up. uv handled the version download silently.
- `uv` 0.11.8 is fast — install was sub-second after first sync.
- Pre-commit first run is slow (env install for each repo); subsequent runs are quick.

## Tests / validation status

- Unit: 2/2 pass.
- Integration: N/A this sub-phase.
- Manual smoke: server start + curl /healthz: pass.
- Pre-commit: pass.

## Token / time budget used

Modest. Most of the session went into the roadmap document; the Python bootstrap itself was mechanical once the design was agreed. Plenty of headroom for the rest of Phase 1 in upcoming sessions.
