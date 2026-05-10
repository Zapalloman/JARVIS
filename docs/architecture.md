# Jarvis — Architecture

> **Status:** Draft v0.2 — updated 2026-05-10. Phases 0–2 complete. Phase 3 (Capabilities) is next.

This document is the single source of truth for *what* Jarvis is and *how* its parts fit together. Decisions are recorded as ADRs in `docs/decisions/`. If something here disagrees with an ADR, the ADR wins.

## 1. Goals and non-goals

### Goals
- **Sovereign**: runs on the user's hardware; no mandatory cloud dependency for core function.
- **Private by default**: personal data prefers local models; cloud only under explicit conditions.
- **Cost-aware**: a router classifies each request and picks the cheapest viable model.
- **Modular**: LLM providers, STT/TTS engines, and tools are interchangeable.
- **24/7**: starts on boot, survives crashes, observable.
- **Self-improving with humans in the loop**: detects gaps, proposes PRs, never auto-merges.
- **Multi-device ecosystem**: the same Jarvis is reachable from mobile, Raspberry Pi, and a portable USB client.

### Non-goals (for now)
- Multi-tenant / serving other users.
- Real-time video understanding.
- Replacing dedicated specialist tools (IDE, DAW, etc.).
- Acting without explicit user trust on first contact.

## 2. High-level topology

```
┌──────────────────────── CLIENTS / NODES ────────────────────────┐
│  PC (host)   │  Mobile PWA   │  Raspberry Pi  │  USB-extender   │
│   ▲              ▲                  ▲                 ▲         │
│   │ audio/text   │ WebSocket        │ WebSocket       │ tunnel  │
└───┼──────────────┼──────────────────┼─────────────────┼─────────┘
    │              │                  │                 │
    └──────────┬───┴──────────────────┴─────────────────┘
               ▼
┌────────────────────── GATEWAY (FastAPI) ──────────────────────┐
│  Auth · device pairing · WS streaming · REST · audit log     │
└──────────────────────────────┬────────────────────────────────┘
                               ▼
┌──────────────── ORCHESTRATOR (the "brain") ───────────────────┐
│   ┌──────────────────────────────────────────────────────┐   │
│   │  Pipeline: input → STT → classifier → router →       │   │
│   │            tool dispatcher / LLM call → TTS → output │   │
│   └──────────────────────────────────────────────────────┘   │
│   Components:                                                │
│   • Intent & sensitivity classifier (small local LLM)        │
│   • Router (rules + classifier output → provider choice)     │
│   • Memory manager (context slicing per request)             │
│   • Tool dispatcher (local vs remote node execution)         │
│   • Personality / system prompt builder                      │
│   • Safety layer (PII redaction, prompt-injection defenses)  │
└──┬────────────────┬─────────────────┬────────────────────────┘
   ▼                ▼                 ▼
┌────────┐    ┌──────────┐      ┌─────────────────┐
│ MEMORY │    │ LLM POOL │      │ TOOLS / ACTIONS │
│ SQLite │    │ Ollama   │      │ OS, browser,    │
│ +      │    │ Anthropic│      │ code exec,      │
│ Lance  │    │ NIM,     │      │ calendar, mail, │
│ DB     │    │ DeepSeek │      │ files, RPC to   │
│ (vec)  │    │ OpenRtr  │      │ remote nodes    │
└────────┘    └──────────┘      └─────────────────┘
                       │
                       ▼
        ┌──────────────────────────────┐
        │  Event bus + structured logs │
        └──────────────┬───────────────┘
                       ▼
            ┌─────────────────────┐
            │ Self-improvement    │
            │ (Phase 5): detects  │
            │ gaps → opens PRs    │
            └─────────────────────┘
```

## 3. Core components

### 3.1 Gateway
- FastAPI process. Single entry point for all clients.
- WebSocket for streaming audio + bidirectional events. REST for management.
- AuthN: device-paired JWT. Each node has a registered keypair.
- AuthZ: per-node capability set (e.g., USB-extender at café = no file access by default).
- Audit log: every inbound request, every outbound LLM call, every tool execution.

### 3.2 Orchestrator
The pipeline for a typical voice request:

1. **STT** — faster-whisper transcribes the audio (local, GPU).
2. **Speaker verification** — embedding compared to stored voiceprint. If mismatch → polite refusal in character.
3. **Classifier** — small local LLM tags the request along two axes:
   - *Difficulty*: trivial / medium / heavy
   - *Sensitivity*: technical-public / personal-sensitive
4. **Memory retrieval** — vector + structured query returns a context slice scoped to the request. The orchestrator injects only what is needed (cost control).
5. **Router** — combines classifier output with privacy policy and budget to pick a provider:
   - personal + trivial/medium → local model (Ollama).
   - personal + heavy → local first; if local fails (timeout/quality), escalate to cloud under the redaction + consent gate.
   - technical + trivial → local.
   - technical + medium → free cloud (NIM) or cheap (DeepSeek/OpenRouter).
   - technical + heavy → premium cloud (Claude / Claude Code as a tool).
6. **Safety preprocessor** — wraps any external content in `<untrusted>` tags; redacts PII when going to cloud; verifies tool allowlist.
7. **LLM call** — provider adapter speaks OpenAI-compatible HTTP (so any new provider plugs in trivially). Anthropic uses its native SDK.
8. **Tool execution** (if requested) — dispatcher routes to local handler or to a remote node via RPC. Sensitive tools require user confirmation event sent to the originating client.
9. **TTS** — Piper synthesizes the response in character; streams audio back over WebSocket.
10. **Memory write** — relevant facts persisted (with sensitivity tag).

### 3.3 Memory
- **Structured (SQLite + SQLAlchemy):** users, devices, sessions, tool calls, audit log, calendar/tasks, schedule.
- **Vectorial (LanceDB, embedded):** conversational memory, ingested documents, knowledge.
- **Sensitive at-rest encryption (SQLCipher or app-level):** voiceprints, secrets, PII fields.
- **Memory-as-a-service for LLMs:** the orchestrator slices, summarizes, and tags context per request. LLMs do not query memory directly.

### 3.4 LLM pool
- Adapter interface (`LLMProvider`) with a single `chat(messages, tools, ...)` contract.
- Concrete adapters: `OllamaProvider`, `AnthropicProvider`, `OpenAICompatibleProvider` (covers NIM, OpenRouter, DeepSeek, etc.), later `ClaudeCodeProvider` (delegates heavy code tasks to a Claude Code subprocess).
- Health checks + circuit breakers on each adapter.

### 3.5 Tools
- Each tool is a class with: name, description, JSON schema for args, sensitivity level, and `async execute(args, ctx)`.
- Sensitivity levels: `safe` (read-only, idempotent), `confirm` (writes, reversible), `dangerous` (irreversible, money, external sends).
- Dispatcher locates the handler (local or remote node) and enforces the confirmation flow for `confirm`/`dangerous`.

### 3.6 Node topology
- Every device is a **Node** advertising its capabilities (mic, speaker, screen, OS access, browser, etc.).
- The Hub (PC) is the only orchestrator; nodes are I/O + optional local tool runners.
- USB-extender: a Tauri portable app on a USB stick. When plugged into any PC, it pairs with the Hub via Tailscale-or-equivalent tunnel and registers as a temporary node. Tools that touch the host PC require explicit per-session consent.

### 3.7 Self-improvement (Phase 5)
- Failure/gap detector watches structured logs for recurring errors or unmet capability requests.
- Improvement agent (Claude in agent mode) gets a worktree of the repo, reproduces the issue, proposes a fix.
- Validation sandbox runs tests, lint, type-check.
- If green, opens a PR on GitHub. User reviews and merges. **No auto-merge, ever.**

## 4. Cross-cutting concerns

### 4.1 Privacy (D4)
See `docs/decisions/0004-privacy-policy.md`.
- Sensitivity tags propagate through the pipeline.
- PII redactor replaces names/emails/phones with stable placeholders before any cloud call; reverse map applied to the response.
- Voiceprint never leaves the host.
- Cloud providers selected for zero-retention support.

### 4.2 Anti-prompt-injection (D11)
See `docs/decisions/0011-anti-prompt-injection.md`.
- Trust boundaries with explicit delimiters in prompts.
- Spotlighting of external content.
- Role separation: a "reader" LLM summarizes external content; a separate "planner" LLM decides actions on the summary, not the raw text.
- Tool allowlist + human-in-the-loop on `confirm`/`dangerous`.
- Output validation against exfiltration patterns.
- Sandboxed code execution (Docker/Firecracker, no network by default).

### 4.3 Reliability (24/7)
- systemd user unit with `Restart=on-failure`.
- Health endpoint, Prometheus metrics, structured JSON logs.
- Memory + config backed up nightly to a user-chosen location (encrypted).
- Graceful degradation: if cloud is unreachable, the system stays usable with local-only capabilities.

### 4.4 Personality (D9)
- System prompt assembled from: persona description, current memory slice, available tools, current time/locale, user identity.
- Persona codifies the J.A.R.V.I.S. voice + Chilean / English code-switching + the "loyal butler to a spoiled child" tone.
- TTS voice selected to match (Piper Spanish high-quality male voice; English fallback voice from same family).

## 5. Phase plan

| Phase | Status | Goal | Deliverable |
|-------|--------|------|-------------|
| 0 | ✅ done | Foundations | This doc, ADRs, repo scaffolding |
| 1 | ✅ done | Brain core | Orchestrator + memory + router + minimal tools, CLI + TUI |
| 2 | ✅ done | Voice layer | STT + TTS + wake word + speaker ID, voice loop + ambient mode |
| 3 | 🔄 next | Capabilities | OS control, browser, code exec, calendar/mail, knowledge ingest |
| 4 | ⬜ | Ecosystem | Server mode, tunnel, mobile PWA, Raspberry, USB-extender |
| 5 | ⬜ | Self-improvement | Failure detector, PR generator, validation sandbox |
| 6 | ⬜ | Hardening | Observability, backups, security audit, E2E tests |
| 7 | ⬜ | Personalization | Proactive briefings, preference learning, multi-profile |

Each phase is broken into sub-phases sized for a Claude Code session (≤2h active work + handoff doc). **Authoritative breakdown lives in [`docs/roadmap.md`](roadmap.md)** — that document is updated as scope evolves; this table is just an at-a-glance summary.

## 6. Open questions (carried forward)

- Final name (currently "Jarvis" placeholder).
- Exact local model for the classifier (decided in Phase 1 sub-phase).
- Tunnel choice: Tailscale vs WireGuard vs Cloudflare (decided in Phase 4).
- Specific Spanish Piper voice (decided in Phase 2).
