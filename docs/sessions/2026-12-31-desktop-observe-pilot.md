# Session handoff: desktop observation pilot (read-only) and research

## Date / Date range
`2026-12-31`

## Phase / sub-phase
Computer use, L0 (observe only), plus research on affect and the TUI rework.

## Goal of this session
Give Jarvis a read-only view of the Mac: list open apps and read one window's accessibility tree as text through Cua Driver (MIT). No clicks, no typing, no screenshots. Also research computer use (OpenAI Sky/Skydive), a hidden emotional profile per reply, and a rework of the TUI.

## What was done
- Branch `claude/desktop-observe-pilot`, based on `main`. Canvas is on hold, so its tools, coursework router and E2E stay on `claude/project-thread-czeibk`. Only the generic `mcp_client/` (and its tests) was carried over, because `desktop_observe` needs it.
- `mcp_client.call_read_only(..., require_read_only_hint=True)`: new opt-out for servers whose tools carry no annotations. The caller must pin the allowlist and fix the risky arguments.
- `tools/builtins/desktop.py`: `desktop_observe` (mode `apps` | `window`, optional `app` and `query`).
  - Allowlist is exactly `list_apps`, `list_windows`, `get_window_state`.
  - The server is started as `cua-driver mcp --legacy-mcp --text-only`.
  - `include_screenshot=False` is forced.
  - A fixed list of blocked apps (password managers, Keychain, System Settings, banks, wallets) is checked before any window is read.
  - Output is wrapped in `<untrusted source="desktop">` and truncated at 8k characters.
  - The orchestrator already tags non-public tool results as personal-sensitive. Cloud models therefore see them only under redaction, zero-retention and consent.
- Config: `JARVIS_DESKTOP_ENABLED` (false), `JARVIS_DESKTOP_DRIVER` (`~/.local/bin/cua-driver`), `JARVIS_DESKTOP_TIMEOUT`, documented in `.env.example`. Registered in `cli.py` only when the flag is on and the binary exists.
- Tests: `tests/mcp_client/test_desktop_tools.py`, plus one client test. Written by the OpenCode worker (deepseek-v4.1-flash, ~$0.01) and reviewed.
- Research and proposal: `docs/research/2026-12-31-computer-use-affect-tui.md`.

## Decisions taken in this session
- Use Cua's legacy tool registry, not the packed `apps`/`computer` tools. The packed `computer` tool mixes observing and acting, and its observation returns a screenshot.
- Three MCP processes per observation (one per call). This is simpler and reuses the existing client. Measure latency before optimising into a single session.

## Live results (Cua Driver 0.90.0, macOS 26.5.2, 2026-12-31)
Install: the downloaded installer was read first, then run with `--no-connect --no-skills --no-permissions --no-test --no-modify-path` and telemetry env set to 0. It installed `/Applications/CuaDriver.app` and the symlink `~/.local/bin/cua-driver`. `~/.zshrc` did not change, no LaunchAgent was added, and no agent configs were touched. `cua-driver telemetry disable` then persisted `telemetry_enabled: false`, with no installation ID created. The owner granted Accessibility and Screen Recording through `cua-driver permissions grant`.

| # | Case | Result | Latency (3 MCP calls) | Size |
|---|---|---|---|---|
| 1 | "¿qué tengo abierto?" (`mode=apps`) | OK, 12 apps, marks the active one | 0.17 s | ~60 tokens |
| 2 | Synthetic note in TextEdit ("Editor de Texto" alias works) | OK, full text read | 0.28 s | ~370 tokens |
| 3 | Finder on a temp folder with 3 synthetic files | OK, all 3 names | 0.33 s | ~2.1k tokens (sidebar is half) |
| 4 | Blocked app (System Settings, by Spanish and English name and as the active window) | Refused before reading | 0.16–0.25 s | n/a |
| 5 | Missing app "Pizzeria Fantasma" | Clear "not open" error | 0.17 s | n/a |

Typical tree for normal windows: 1–3k tokens at `max_elements=300`.

Poor accessibility (element counts only, content not printed):
- Docker Desktop: 10 elements, walk timed out at ~4 s.
- Spotify: 13 elements, ~4 s.
- Zed: 15 elements (GPU UI).
- Claude and Chrome: walks are slow (~2.2 s) and truncated.
- Native Apple apps are fast (Safari 93 ms, Terminal 75 ms, Preview 150 ms).

Fixes found live:
- Over MCP, `list_apps` and `list_windows` return human text plus `structuredContent`. The client now has `structured=True`.
- The frontmost window has the *highest* z_index. Only layer 0 counts, and indicators and popups are skipped.
- Cua tools do declare `readOnlyHint` (`click` is marked destructive). The client's strict check is therefore kept, and the earlier opt-out was removed.
- Spanish aliases were added for Apple apps. A blocked name is refused even when the app isn't running.
- The default `max_elements` went from 150 to 300 (Finder's sidebar used up the budget).

## What is NOT done (carry-over)
- No end-to-end run through the orchestrator yet. The tool result is personal-sensitive, so a turn goes local, or to cloud only with consent. Try "¿qué tengo abierto?" in the PWA after enabling `JARVIS_DESKTOP_ENABLED=true`, which needs a `com.jarvis.core` restart with the owner's OK.
- Terminal and messaging apps are not blocked. Their text can hold secrets or private chats. Redaction covers cloud, but the owner may want WhatsApp or Terminal added to the blocklist.
- L1 (actions), screenshots, affect and the TUI wait for the owner's decisions (see the research doc).
- A synthetic Finder window (`finder-prueba`) may still be open on the Hub; close it by hand.

## How to retake
1. Decide on the blocklist additions (WhatsApp, Terminal?).
2. Enable it on the Hub and run one turn end to end.
3. Then L1, following the research doc.

## Risks / surprises
- The Cua installer turns telemetry on by default and, unless you pass `--no-connect`, runs `cua-driver connect`, which edits agent configs.
- Electron and GPU-drawn apps expose almost nothing. They need screenshots and a vision model, which waits on the owner's decision about screenshots.
- `main` was missing the Canvas work, including `mcp_client/`. The client was brought over without Canvas.

## Tests / validation status
- Unit: core suite 1243 passed, 5 skipped.
- Live: 5/5 cases (table above).

## Smoke tests pendientes (gate para avanzar)
- One end-to-end turn on the Hub with desktop enabled (⬜ pending).

## Token / time budget used
About 1 h.
