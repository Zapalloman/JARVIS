# ADR 0010 — Open source MIT, data stays local

- **Date:** 2026-04-28
- **Status:** Accepted

## Context

User wants the project to be open source from day one (public GitHub repo) but is concerned that doing so leaks personal data. He's seen projects (e.g., similar agent frameworks) that conflate code and data and end up either burning tokens or leaking privacy.

## Decision

**Code is open. Data is private. Strict separation enforced by `.gitignore`.**

- License: **MIT** — permissive, low friction for forks and contributions.
- Repo contents:
  - All source code (orchestrator, adapters, clients, scripts).
  - All documentation (architecture, ADRs, handoffs *with PII scrubbed*).
  - Configuration **examples** (`*.example.yaml`, `.env.example`).
  - Schemas and protocols.
- Repo MUST NOT contain:
  - `.env`, secrets, API keys, tokens.
  - User memory, recordings, voiceprints, transcripts.
  - Personal calendar/email/file contents.
  - Real configuration files (only examples).
- Anyone can fork, fill in their own `.env` and `config.local.yaml`, and run their own Jarvis with their own data.

Pre-commit safeguard: a script (`scripts/check-no-secrets.sh`) greps the staged diff for common secret patterns and PII; runs as a pre-commit hook (Phase 1).

## Alternatives considered

- **Private repo.** Rejected: user wants open source; visibility forces hygiene.
- **AGPL.** Rejected for v1: friction for fork-and-extend, doesn't match "use it however you want" intent. Reconsider if the project grows commercial users.
- **Source-available with custom license.** Rejected: opaque, low community trust.

## Consequences

- All commit messages and diffs must assume "this will be public". No "fix for Javier's calendar" — describe the bug, not the personal context.
- A `CONTRIBUTING.md` (Phase 6) describes how external forks should configure their own data.
- Issues / PRs may come from strangers. Not a concern in the near term, but informs the README tone.
