# Session handoff — Phase 0 / Foundations

## Date
2026-04-27 .. 2026-04-28

## Phase / sub-phase
Phase 0 — Foundations (single session, complete).

## Goal of this session
Align on vision, close architecture decisions D1–D11, and scaffold the repo so Phase 1 can be pure code.

## What was done

- Discussed vision, scope, and constraints across two chat turns.
- Closed 11 architecture decisions (D1–D11), all documented as ADRs in `docs/decisions/`.
- Scaffolded monorepo structure: `apps/`, `packages/`, `docs/`, `scripts/`.
- Wrote `docs/architecture.md` — the design source of truth.
- Wrote `CLAUDE.md` — instructions for future Claude Code sessions on this repo.
- Wrote `README.md` (bilingual), `LICENSE` (MIT), `.gitignore` (privacy-aware), `.env.example`.
- Wrote `docs/handoff-template.md` and this first handoff.
- Saved project memory in Claude Code's user-level memory store: user profile, project overview, decisions, working preferences.

## Decisions taken in this session
All cataloged in `docs/decisions/` (`0001`–`0011`). Highlights:
- Python core, TS clients (Tauri for USB-extender, PWA for mobile).
- Ollama-based local stack tuned for GTX 1650 Super 4GB.
- Cloud provider tier order: Local → NIM → OpenRouter/DeepSeek → Anthropic.
- Privacy: defensive-pragmatic. Personal data prefers local; cloud allowed under redaction + zero-retention + consent.
- Anti-prompt-injection promoted to a cross-cutting concern (ADR 0011).
- Open source MIT, with strict separation of code (public) and data (local-only).

## What is NOT done (carry-over)

- `git init` and first commit — pending at end of writing this handoff (will be done at session close).
- Push to GitHub: not done. Needs `gh` auth verification + decision on repo visibility (public/private) at creation time.
- No code yet: `apps/` and `packages/` only have `.gitkeep`.
- No `pyproject.toml` / `package.json` yet (Phase 1 sub-phase 1).
- The pre-commit secret scanner (`scripts/check-no-secrets.sh`) is referenced in ADR 0010 but not written.
- Final project name still placeholder `jarvis`.

## How to retake (start of Phase 1)

Phase 1 = "Brain core". Sub-phases planned:

1. **1.1 — Python project bootstrap.** Create `apps/core/` with `pyproject.toml`, ruff/mypy config, FastAPI skeleton, Pydantic config loader from `.env`, `/healthz` endpoint. Run smoke test.
2. **1.2 — Memory store.** SQLite schema (sessions, audit, tasks, etc.) via SQLAlchemy. LanceDB embedded for vectors. Encryption helper for sensitive fields.
3. **1.3 — LLM provider abstraction.** `LLMProvider` interface; adapters for Ollama and one OpenAI-compatible provider (start with NIM or OpenRouter). Provider registry from YAML.
4. **1.4 — Classifier + router.** Pull a 3B model in Ollama; write the difficulty + sensitivity classifier; router policy implementing ADR 0003 + 0004.
5. **1.5 — Tool dispatcher (skeleton).** Tool interface with sensitivity class. Two starter tools: `get_time`, `read_memory`. Confirmation flow stubbed.
6. **1.6 — CLI loop.** `jarvis "<text>"` end-to-end: STT-bypass (text in), classifier, router, LLM call, response, memory write.

Each sub-phase should fit one Claude Code session. End with a handoff in `docs/sessions/`.

## Risks / surprises

- 4GB VRAM is tight: classifier + 7B executor will require careful model swapping. May need to drop the 7B to 4B if Q4 still doesn't fit comfortably with STT loaded. Re-benchmark in 1.1.
- Ollama performance on the 1650 Super hasn't been measured by us yet. Tokens/sec may surprise us either way.
- NVIDIA NIM free tier quotas — need to read the current limits in 1.3.
- DeepSeek model versioning is fast-moving; pin a model name only at provider config time.

## Tests / validation status

- N/A — Phase 0 produced no executable code.
- Manual: re-read `docs/architecture.md` end-to-end after writing it. Found and corrected: nothing material.

## Token / time budget used

Single chat session, ~3 substantive turns. Roughly half the 4-hour Claude Code window. Good ratio: most of the value is captured in versioned docs that survive the reset.
