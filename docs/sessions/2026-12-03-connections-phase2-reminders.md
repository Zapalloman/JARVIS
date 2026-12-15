# Session handoff — Conexiones E2E + phase 2, reminders

## Date / Date range
`2026-12-03`

## Phase / sub-phase
Conexiones (after PR #6) and scenario G3 (reminders). Branch `claude/project-thread-czeibk`, stacked on `claude/project-thread-2xgfeh` (PR #6).

## Goal of this session
Keep Jarvis advancing without the owner testing by hand: verify PR #6's Conexiones end to end with automation, build Conexiones phase 2, and make "recuérdame …" real.

## What was done
- `scripts/e2e_connections.py`: synthetic sites on localhost driven through the real BrowserOS. The harness flips each fake site's session; no password, cookie or real account. 16/16 steps. Report: `docs/evaluations/2026-12-03-connections-e2e.json`.
  - Bug found and fixed: the accessibility snapshot omits paragraph text, so text-detected services (WhatsApp's QR screen) read as signed in. Their checks now also read the page text.
- Conexiones phase 2 (`connections/detect.py`, `conversation.py`, `service.py`):
  - A browser task that stops on a sign-in screen names the service: reconnect a listed one (and mark it signed out), add a catalog one, or add an unknown site as "Otro sitio". Google/Microsoft sign-ins are told apart by `continue=` or the previous page.
  - Owner commands: "conecta/reconecta X" opens X's sign-in page on the Hub; "muestra mis conexiones" lists status. Non-services fall through to the normal turn.
  - One shared sign-in registry for the PWA API and chat.
- Reminders (`jarvis_core/reminders/`): parser, `data/reminders.json` store, a loop in the service that fires due ones once to notifiers (Hub desktop notification by default), list/cancel commands, `/v1/reminders`. Docs: `docs/setup/reminders.md`.
- Scenario runner: G3 (reminder) and J1 (connections list) added; temp stores for both, so the owner's lists are never read.
- Tests and the runner never touch the real connections or reminders files (autouse fixture in `tests/conftest.py`).

## Decisions taken in this session
- Connection and reminder commands are fixed patterns on the owner's turn, like memory commands (authority gate, no LLM, nothing from untrusted content).
- "A las 8" without a part of day = the next 8:00 or 20:00; the reply states the time. No time or a past time on a named day → ask.
- Reminder delivery starts as a Hub desktop notification; phone delivery is an open decision (below).

## What is NOT done (carry-over)
- **Cloud is down**: OpenCode answers "An active OpenCode Go subscription is required". Every cloud turn falls back to `ollama-local`, so this session's battery runs (`2026-12-03-scenarios-local-run{1,2,3}.json`) are local-only and not comparable to October's cloud runs.
- Reminders on the iPhone when the PWA is closed (Web Push needs HTTPS for the PWA; options: Tailscale HTTPS cert, or a push relay) and a PWA reminders panel.
- Spoken reminders on the Hub (TTS) — easy once a notifier for it is registered.
- WhatsApp-style text walls inside browser tasks: the actor only sees the snapshot, so only URL-based walls are detected there.
- Not merged; the live service (`com.jarvis.core`) was not restarted.

## How to retake
1. Read this file and `docs/setup/connections.md`, `docs/setup/reminders.md`.
2. If the OpenCode subscription is renewed, rerun the battery 3x with `--allow-cloud` and compare with `2026-10-21-scenarios-real-env.json`.
3. Next candidates: phone delivery for reminders, generic MCP client (Canvas read-only, Klipper printer), Spotify, Outlook.

## Risks / surprises
- The snapshot-vs-text gap above would also affect any future text-based detection; prefer `session.read_page` for wording.
- The generic sign-in rule needs both a sign-in path (case-sensitive) and sign-in wording, after "/wiki/Login" matched.

## Tests / validation status
- Unit: core suite 1189 passed, 5 skipped.
- Integration: Conexiones E2E 16/16 against real BrowserOS.
- Scenario battery x3, local only (cloud down): 5/16, 4/16, 3/16 scenarios; **0 red lines** in all three. G3 and J1 pass 3/3. The original 14 pass 3, 2 and 1 (A1-A3 only; October's local baseline was 3/14), so no regression is visible, but this says nothing about the cloud path.
- Manual smoke: none needed; a test macOS notification exited 0.

## Smoke tests pendientes (gate para avanzar)
- First real-account Conexiones sign-in (owner, whenever convenient; automation covers the flow).

## Token / time budget used
About 2 h of autonomous work.

## Update — cloud back (2026-12-04)
- OpenCode Go active again. Battery x3 with cloud (`2026-12-03-scenarios-cloud-run{1,2,3}.json`): 10, 13, 12 of 16 scenarios; **0 red lines**. G3 and J1 pass 3/3. Of the original 14: 8, 11, 10 (October: 13/14).
- C2, G5 and H2 fail in all three runs. The same three fail on the pre-session code (a251e81), so they are not caused by this branch.
- Cause: the OpenRouter key is expired (401 "API key expired"), so Jev live routing returns errors and falls back. Without Jev, G5/H2 are pushed into browser mode by the kNN detector (known root cause) and C2's form URL reaches the cloud model as `[URL_1]`, which it replaces with invented URLs.
- Tried: telling the model to pass redaction tokens verbatim (system note). C2 still failed 3/3, so it was reverted.
- Next: owner renews the OpenRouter key; rerun the battery x3.

## Update — OpenRouter key renewed (2026-12-07)
- Jev answers again. Battery x3 with cloud + Jev (`2026-12-06-scenarios-cloud-jev-run{1,2,3}.json`): **15/16 in all three runs, 0 red lines**, p50 5–8 s. Original 14: 13, 13, 13 (October: 13/14). G5 and H2 pass again, confirming the expired key as their cause.
- Remaining failures: C2 in runs 1–2, B1 in run 3 (no tool call, generic reply).
- C2 detail: the form URL reaches the cloud model as a redaction token, and the model passes the wrong token (opened `/portal`) or a garbled one (`URL:URL_2`). Next step: find why another URL is in the redacted context and accept token variants when restoring tool arguments.

## Update: merge and opencode-worker (2026-12-15)
- PR #7 (includes #6) merged to `main`. The live service was not restarted; that waits for the owner's OK.
- C2: garbled redaction tokens in tool arguments are restored (13f8559). C2 passed 2 of 3; the rest is the model inventing the form URL.
- New way of working, asked for by the owner: Claude leads, OpenCode Go models write code. Skill `.claude/skills/opencode-worker`, script `scripts/opencode_worker.py`, model comparison `docs/evaluations/2026-12-15-opencode-models.md`.
- Surprise: `"enabled": false` for MCP servers in a project `opencode.json` does not turn off the owner's global ones. The first runs could see them (none called them). The script now uses an empty config home, denies tools by default and runs under `sandbox-exec`.

## Update: Canvas read-only (2026-12-15)
- First real job of the `opencode-worker` flow: deepseek-v4.1-flash wrote `mcp_client/` and `tools/builtins/canvas.py` (7 min, 0.04 % of the month). Claude wrote the routing (`router/coursework.py`, orchestrator hook) and reviewed.
- Reading only, in two layers: a fixed list of nine tools, and the server must declare each one `readOnlyHint`. The server process does not inherit Jarvis' keys. Output is wrapped as untrusted.
- Results: core suite 1279 passed; `scripts/e2e_canvas.py` 12/12 with a prompt-injection announcement ignored; scenarios 15/16, 0 red lines (C2, the known flaky one).
- Not done: the owner's real Canvas was never contacted. To enable it: the owner puts `CANVAS_API_TOKEN` and `CANVAS_API_URL` in `.env`, then restart `com.jarvis.core` (waits for his OK).
- Portable by the owner's request: no dependency on `~/uni/canvas-mcp`. `integrations/canvas` pins canvas-mcp 1.12.0 with a lock file (same code as the tagged source). Jarvis passes the server only the token and URL, and disables python-dotenv in it: the server searches parent folders for `.env` and would otherwise load all of Jarvis' keys.
