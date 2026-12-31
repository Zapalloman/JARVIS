# ADR 0012 — Terminal client (TUI v2) in Python + Textual

- **Date:** 2026-12-31
- **Status:** Accepted
- **Deciders:** Javier (owner) + Claude Code

## Context

The first TUI (`apps/tui`) ran the whole orchestrator and six voice engines in-process, so it
diverged from the service and was hard to test. The owner asked for a full rework of much higher
quality. He also could not open the PWA on his Mac because it asks for a pairing code, and asked
whether the TUI was the better way in. ADR 0001 says clients are TypeScript.

## Decision

- New package `apps/terminal` (`jarvis_terminal`): a **thin client** of `com.jarvis.core` over the
  authenticated WebSocket `/v1/chat`. No orchestrator, models or voice in the process.
- **Python + Textual 8.x**, tested with Textual's pilot and `pytest-textual-snapshot`. This is a
  scoped exception to ADR 0001: the terminal runs on the Hub next to the Python core.
- **Zero-touch pairing on the Hub:** the terminal issues a pairing code through the same
  `PairingCodes` file `jarvis pair` uses and redeems it over loopback, then keeps the token
  owner-only in `data_dir/terminal_token`. It grants nothing new (whoever can write `data_dir`
  can already run `jarvis pair`) and is refused for non-loopback Hubs.
- Opt in to the hidden mood/state events (`"mood": true`); mood drives animation only and is never
  rendered as text.
- `apps/tui` stays until the new terminal reaches parity, then it is deleted.

## Alternatives considered

- **Ink (TypeScript).** Keeps ADR 0001, but terminal animation is coarser and visual tests are weak.
- **Repair the old TUI.** Rejected: its in-process design is the root problem.

## Consequences

- Two terminal packages exist for a while.
- The core's WS protocol is now consumed by two clients (PWA and terminal); changes to it need both.
