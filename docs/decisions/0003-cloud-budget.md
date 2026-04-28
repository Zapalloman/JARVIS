# ADR 0003 — Cloud LLM provider strategy

- **Date:** 2026-04-28
- **Status:** Accepted

## Context

User has access to Claude Code (Anthropic), NVIDIA NIM (free tier with several open-weight models), OpenRouter (cheap aggregator), DeepSeek API (very cheap), and the Anthropic API directly. Budget is flexible but cost-conscious. The router must pick the cheapest viable model.

## Decision

Provider tier order (cheapest → most expensive), used by the router after dificulty + sensitivity classification:

1. **Local (Ollama)** — free, private. First choice for everything that fits.
2. **NVIDIA NIM** — free tier, hosts open-weight models (DeepSeek, GLM family, Gemma, Minimax, etc.). Default for technical-public tasks the local model can't handle.
3. **OpenRouter / DeepSeek API** — cheap pay-as-you-go for medium tasks where NIM isn't enough or hits quota.
4. **Anthropic (Claude)** — premium tier for heavy reasoning, code synthesis, complex agent loops.
5. **Claude Code as a tool** — for tasks where the right answer is "let Claude Code do it" (large code generation, repo-wide refactors). Invoked via subprocess.

All cloud adapters speak **OpenAI-compatible HTTP** except Anthropic (uses native SDK). New providers plug in by adding a config entry, no code changes for compatible APIs.

## Alternatives considered

- **Pin to one provider.** Rejected: locks pricing and quality, defeats the routing premise.
- **Bring-your-own-key only.** Rejected: keys are environment vars regardless; the abstraction is provider-agnostic.

## Consequences

- A `provider_registry.yaml` lists configured providers with priority, cost-per-1M-tokens estimate, capabilities, and quota tracking.
- Daily token spend is logged per provider for visibility.
- The router has a fallback chain: if the chosen provider fails, retry on the next acceptable tier.
