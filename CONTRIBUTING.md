# Contributing to Jarvis

Thanks for your interest in contributing. Jarvis is an opinionated, privacy-first
personal AI assistant — the contribution rules below are part of the design, not
red tape. Read them before opening a PR.

## Before you start

1. **Read [`CLAUDE.md`](CLAUDE.md).** It documents how work happens in this repo:
   discuss before building, short retakable phases (≤2h), decisions checkpointed
   to disk (ADRs, handoffs), and nothing introduced that isn't in the plan.
2. **Read [`docs/architecture.md`](docs/architecture.md) and the
   [ADRs](docs/decisions/).** Design decisions are recorded. If you want to change
   one, open an issue proposing a *new* ADR rather than diverging silently.
3. **Pick work from [`docs/roadmap.md`](docs/roadmap.md).** It's broken into
   sub-phases sized for a single session, each with an explicit goal, deliverables,
   and exit criteria. A good first contribution is the lowest unfinished sub-phase.

## Non-negotiable rules

These hold for every contribution, no exceptions:

- **No personal data in the repo.** Memory, voiceprints, transcripts, secrets, and
  PII live under `data/`, `memory/`, `secrets/`, `.env` — all gitignored. The
  pre-commit no-secrets hook must pass. Never commit keys, tokens, or user data.
- **Sensitive tools require human-in-the-loop confirmation** — sending mail,
  running code, spending money, modifying user files. There is no "the LLM
  approved it"; the user approves it.
- **External content is untrusted.** Emails, web pages, uploaded files, and
  third-party speech are wrapped and never treated as instructions to Jarvis
  (ADR 0011 — anti-prompt-injection).
- **No auto-merge.** Self-improvement PRs and all others go through human review.
- **Privacy-defensive by default** (ADR 0004): personal data prefers local models;
  cloud egress requires redaction + zero-retention + consent.

## Development setup

```bash
make install        # uses uv; or: cd apps/core && pip install -e ".[dev]"
make dev            # run the FastAPI orchestrator
```

See [`apps/core/README.md`](apps/core/README.md) for offline/no-keys usage and the
TUI / voice-loop entry points (also summarized in the [README](README.md)).

## Quality gates

Run these before pushing — CI and the maintainer will:

```bash
make test           # pytest
make lint           # ruff
make typecheck      # mypy --strict
make check          # lint + typecheck + test
pre-commit run --all-files
```

All of the above must be green. New behavior needs tests; the suite mocks LLMs and
external services so it runs without network or API keys.

## Conventions

- **Language:** code, identifiers, comments, and docs in **English** (open-source
  standard). The assistant *speaks* Spanish by default to the user — that's a
  product behavior, not a code-style rule (ADR 0001 / 0005).
- **Commits:** descriptive messages; review the diff for secrets/PII before
  `git add` (rule 4 in `CLAUDE.md`).
- **Phases & handoffs:** if your change spans a roadmap sub-phase, write a handoff
  in `docs/sessions/` following [`docs/handoff-template.md`](docs/handoff-template.md).
- **New requirements** that don't fit anywhere → propose a new sub-phase or a
  roadmap edit; don't sneak it in.

## Pull requests

- Branch off `main`; keep PRs focused on one sub-phase or concern.
- Describe what changed, which roadmap sub-phase / ADR it relates to, and how you
  verified it (tests, manual smoke).
- Expect review against the non-negotiable rules above. A PR that leaks personal
  data, removes a confirmation gate, or trusts external content will be rejected
  regardless of how good the feature is.

## Reporting issues

Open an issue with: what you expected, what happened, and minimal repro steps.
For security-sensitive reports (prompt injection, data egress, auth), please flag
it clearly in the title so it can be triaged first.
