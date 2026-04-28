# ADR 0001 — Core in Python, clients in TypeScript

- **Date:** 2026-04-28
- **Status:** Accepted
- **Deciders:** Javier (owner) + Claude Code

## Context

Jarvis needs to handle audio (STT/TTS), call multiple LLM providers, manage memory and embeddings, run agent loops, and serve clients on mobile / Raspberry / USB-extender.

## Decision

- **Core orchestrator, memory, audio pipeline, LLM adapters, tools** → **Python 3.11+**.
- **Mobile client (PWA)** → **TypeScript** (Next.js or Vite + React).
- **USB-extender (portable)** → **TypeScript + Tauri** (small binary, multi-platform).
- **Raspberry Pi client** → **Python** (lightweight, reuses core libs).

## Alternatives considered

- **TypeScript everywhere.** Rejected: ML/audio ecosystem in TS is thinner; Whisper, Piper, faster-whisper, openWakeWord, llama-cpp-python, Anthropic SDK, NeMo are first-class in Python.
- **Rust core.** Rejected for v1: forces us to wrap most ML libs and would slow down iteration. Reconsider in Phase 6 if hot paths need it.
- **Python everywhere (including USB).** Rejected: a Python runtime on a USB stick is heavy and slow to start; Tauri produces a ~10 MB binary with sub-second cold start.

## Consequences

- We maintain two language toolchains (Python + TS). Acceptable cost for the ecosystem fit.
- Shared types between core and clients require generation: we'll emit JSON Schemas from Pydantic models and generate TS types in `packages/shared-types/`.
- Linting/formatting: `ruff` + `mypy` (Python), `eslint` + `prettier` + `tsc --strict` (TS).
