# ADR 0007 — Hub-and-Nodes topology

- **Date:** 2026-04-28
- **Status:** Accepted

## Context

Jarvis must be reachable from: the host PC, the user's phone, a Raspberry Pi (kitchen / bedroom), and a USB-extender that plugs into any third-party PC. Each device should expose its local capabilities (mic, speaker, screen, files, browser) without splitting the orchestrator.

## Decision

**Single Hub, multiple Nodes.**

- **Hub:** the user's PC. Hosts the orchestrator, memory, LLM pool, and the gateway. Always-on (systemd).
- **Nodes:** anything else. A Node is a process that:
  - Authenticates to the Hub (paired keypair).
  - Advertises its **capabilities** (mic, speaker, screen, file-access, browser, OS-shell).
  - Streams audio in/out, receives TTS, displays UI events.
  - Optionally exposes **local tools** that the Hub can RPC into.

- **Tool dispatch:** every tool registers a *location*: `local` (runs on the Hub) or `node:<id>` (runs on a specific node). The orchestrator picks based on request context (e.g., "open Chrome here" while plugged into a foreign PC dispatches to that node, not the Hub).

- **Capability gating:** tool execution on a node requires per-session user consent. The USB-extender, when plugged into a foreign machine, defaults to `mic + speaker only`. To enable file access or shell on the foreign PC, the user grants it explicitly per session.

- **Transport:** WebSocket over TLS for normal traffic. Tunnel (Tailscale by default) when nodes are off the LAN.

## Alternatives considered

- **Mesh / peer-to-peer.** Rejected: the user is the only operator; a single source of truth is simpler and matches the privacy story.
- **Multiple orchestrators (one per device) with sync.** Rejected: distributed memory consistency is a nightmare and offers no benefit here.

## Consequences

- Nodes are dumb-ish I/O + capability holders. The Hub is the brain.
- Adding a new device type = writing a Node client that speaks the protocol. The protocol is defined in `packages/protocol/` (Phase 1 sub-phase).
- If the Hub is down, nodes have no fallback (acceptable: 24/7 availability is a Phase 6 concern).
