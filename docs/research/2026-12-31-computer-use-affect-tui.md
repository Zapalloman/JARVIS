# Computer use, emotional profile and the TUI rework: research and proposal

_2026-12-31. Status: proposal. Nothing past the read-only pilot is built until the owner decides._

## 1. Computer use (the LLM using the Mac)

### Landscape
- **OpenAI Sky → Skydive.** OpenAI bought Software Applications Inc. (the makers of Sky, a natural-language layer over the Mac) in October 2025. On 2026-12-14 it began rolling out **Skydive** in the ChatGPT Mac app. Skydive watches the screen, clicks and types in other apps, runs on GPT-6.1 Terra, and OpenAI claims it is 17–26× faster than its older computer use. It is limited to Pro and business plans outside the EEA, Switzerland and the UK.
- **Cua Driver** (trycua/cua, MIT). A local macOS driver exposed over MCP. It reads the accessibility (AX) tree as text, can take screenshots, and acts (click, type, keys) in background windows without taking the cursor. It has permission modes (`standard` / `bounded` / `unrestricted`). The optional `cua-perception` extension is AGPL and is **not** used.
- **Jev.** Jarvis already uses it through OpenRouter (`typesafe/jev-1.13`) for routing. It does not show up in `opencode models` for this account, so it is not available through OpenCode Go today. It fits as the fast "System One" that decides whether a turn needs the desktop, not as the model that drives it.

### Plan for Jarvis, in levels
| Level | What | Safety | Status |
|---|---|---|---|
| L0 observe | `desktop_observe`: list apps, read one window's AX tree as text | No actions, no screenshots, blocked apps, `<untrusted>`, result is personal-sensitive (local, or cloud only with redaction + consent) | **Pilot in this branch** |
| L1 act | click / type / select in allowlisted apps | Every action confirmed by the owner (existing human-in-the-loop) | Needs owner decision |
| L2 plans | multi-step `run_steps` with one plan confirmation and live preview in the PWA | Plan shown first; abort button; blocked apps still enforced | Later |
| Vision | screenshots for apps with poor AX trees | Owner must decide whether screenshots may reach the cloud, or only a local VLM sees them | Open question |

The AX tree is cheap (text, roughly 1–3k tokens per window) and works well in native apps. Screenshots are only needed for apps with poor accessibility (Electron apps, games, canvas-heavy UIs).

## 2. Emotional profile for every reply (hidden, drives the UI)

Goal: each reply carries machine-readable affect that is never shown as text. The PWA and the TUI animate from it (orb colour, pulse, speed).

### Shape
```json
"affect": {"label": "pleased", "valence": 0.6, "arousal": 0.3, "intensity": 0.5, "source": "rules+classifier"}
```
- Small fixed label set that matches the MCU butler (D9): `neutral, pleased, amused, concerned, apologetic, focused, alert, proud`.
- `valence` −1..1, `arousal` 0..1 (the standard circumplex model, easy to map to animation).
- Sent as its own event in the `/v1/chat` stream (`event: affect`) after the text, and kept in the turn's metadata.

### How to produce it: options
| Option | How | Pros | Cons |
|---|---|---|---|
| A. Model tags itself | Persona asks for a trailing `<affect …/>` tag, then it is stripped | Most "genuine" | Breaks with some providers and tool loops; tag could leak into speech; costs tokens on every model |
| B. Small local classifier | Classify the final reply text (and the user turn) locally | Same for every provider, no extra cloud data, ~10–50 ms | Reads tone from text only |
| C. Deterministic signals | Tool error → apologetic; confirmation pending → alert; task done → pleased; reminder fired → alert | Free, predictable, testable | Coarse |

**Recommendation: C first, then B on top** (C overrides B when a hard signal exists). A only if B+C feel flat. The persona keeps intensity low: the butler is calm, and dry wit maps to `amused` at low arousal.

## 3. TUI rework

### What is wrong now (from reading `apps/tui`)
- `app.py` is 1164 lines that mix layout, the voice pipeline, orchestration and confirmations.
- The TUI **builds its own `Orchestrator` in-process**. That is a second copy of the core running next to the launchd service: memory and models load twice, there can be lock conflicts, and its behaviour drifts from what the PWA sees.
- Voice (585 lines) duplicates what `stt/`, `tts/` and `wakeword/` already do in the core.

### Proposal: thin Textual client over the gateway
- Talks to `http://127.0.0.1:8765` with a paired device token, like the PWA. No core code is imported.
- Screens and widgets: streaming markdown transcript; confirmation modal for sensitive tools, using the same API as the PWA; status bar (provider, local/cloud, latency); orb driven by `affect`; side panels for reminders and Conexiones.
- Voice through the core's media endpoints, not a separate pipeline.
- Tests: Textual `Pilot` interaction tests plus SVG snapshot tests (`pytest-textual-snapshot`) against a fake gateway. A PR is not done without them.

### Phases (each under 2 hours)
1. T1: skeleton, pairing and a streaming chat against a fake gateway, with tests.
2. T2: confirmations, status bar, error states.
3. T3: affect event in the core stream and the orb in the TUI and PWA.
4. T4: voice through the core; delete the old TUI.

## Decisions needed from the owner
1. Computer use L1 (actions with per-action confirmation): yes or no, and in which apps first?
2. Screenshots: local only, or cloud allowed under redaction and consent?
3. Affect: approve C+B, and the label set?
4. TUI: approve the thin-client rewrite (the old TUI is deleted in T4)?
