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

## What is NOT done (carry-over)
- **Cua Driver is not installed.** Installing it needs the owner's explicit OK, because it downloads and runs a remote script. The plan:
  ```bash
  CUA_DRIVER_NO_CONNECT=1 CUA_DRIVER_NO_SKILLS=1 CUA_DRIVER_NO_TEST=1 CUA_DRIVER_RS_NO_MODIFY_PATH=1 /bin/bash -c "$(curl -fsSL https://cua.ai/driver/install.sh)" -- --no-connect --no-modify-path --no-test
  ```
  Afterwards run `cua-driver telemetry disable`. The owner then grants CuaDriver.app Accessibility and Screen Recording.
- The parsers (`parse_apps`, `parse_window_id`) target the documented JSON shape and a plain-line fallback. Check them against real output, and check that `get_window_state` accepts the arguments used.
- The 5 live cases have not run: open apps, a synthetic note, Finder on a temp folder, a blocked app, a missing app. Latency, typical tree size in tokens, and apps with poor accessibility are not measured either.
- Decisions for the owner are listed at the end of the research doc.

## How to retake
1. Get the owner's OK and install as above, then have him grant the permissions.
2. Run `cua-driver list-tools` and `cua-driver list_apps '{}'`, fix the parsers, then run the 5 cases with `JARVIS_DESKTOP_ENABLED=true` in a scratch run (do not restart `com.jarvis.core`).
3. Record latency and token sizes here.

## Risks / surprises
- The Cua installer turns telemetry on by default and, unless you pass `--no-connect`, runs `cua-driver connect`, which edits the Claude Code, Codex and Cursor configs.
- It is unknown whether Cua tools declare `readOnlyHint`, hence the opt-out.
- `main` was missing the Canvas work, including `mcp_client/`. The client was brought over without Canvas.

## Tests / validation status
- Unit: core suite 1240 passed, 5 skipped.
- Integration (live Cua): not run, blocked on install.
- Manual smoke: none.

## Smoke tests pendientes (gate para avanzar)
- Live desktop cases 1–5 (⬜ pending).

## Token / time budget used
About 1 h.
