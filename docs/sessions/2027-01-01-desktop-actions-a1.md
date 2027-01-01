# Session handoff — desktop actions (A1)

## Date / Date range
`2027-01-01`

## Phase / sub-phase
Computer use — A1, desktop actions over Cua Driver (after the read-only pilot in PR #10/#12/#14).

## Goal of this session
Let Jarvis act on the Mac desktop, not only read it: click, type, keys, scroll, drag, window control and opening apps, in any app except a privacy blocklist, with a human confirmation per step and the privacy limits the owner asked for ("sin límites, solo que no haga cosas de privacidad como manejar claves").

## What was done
- `mcp_client/session.py` (new): one Cua stdio process per action, read tools must declare `readOnlyHint`, action tools must be in an explicit allowlist (`click`, `type_text`, `press_key`, `scroll`, `drag`, `set_window_frame`, `bring_to_front`, `launch_app`), per-call timeout, driver errors surface as `McpCallError`.
- `tools/builtins/desktop_state.py` (new): last observation per session (element rows with index, role, label, actions), `ActionGuard` (step limit per owner turn + stop phrase), secure-field and secret-file detectors.
- `tools/builtins/desktop_actions.py` (new): `desktop_click`, `desktop_type`, `desktop_key`, `desktop_scroll`, `desktop_drag`, `desktop_window` (focus/move/resize/minimize), `desktop_open_app`.
  - Click by element number `[N]` from the last `desktop_observe`; screen x,y as fallback (always "dangerous").
  - Before acting it re-reads the window; if the element is gone or changed, it does nothing and says so.
  - Privacy refusals run before the owner is asked (in `sensitivity_for` → `precheck`): blocked apps (WhatsApp, password managers, Keychain, System Settings, banks/wallets), `AXSecureTextField`, text that looks like a key/token, typing into a terminal (commands go through `shell_run`), windows whose title shows `.env`/`.ssh`/`secrets/`/key files, halted by "Jarvis, para".
  - Dangerous by button text (enviar, borrar, pagar, instalar, vaciar papelera, no guardar, salir…) or shortcut (cmd+q, cmd+delete, cmd+option+esc, Return…).
  - The confirmation carries a summary in words ("Clic en 'Enviar' en Mail", prefixed ⚠️ when dangerous).
  - Action log `data/desktop_actions.jsonl` with masked summaries.
- `desktop_observe` now reads the tree as JSON (elements + markdown), stores the observation, refuses secret-file windows.
- Tool contract: `Tool.per_call_consent`, `Tool.sensitivity_for(args, ctx)`, `Tool.describe_call(args, ctx)`; dispatcher uses the per-call sensitivity; `SessionConsentCache` never caches per-call-consent tools; gateway `confirm_request` sends the effective sensitivity and `summary`; PWA and CLI show the summary.
- Config: `JARVIS_DESKTOP_ACTIONS_ENABLED` (false), `JARVIS_DESKTOP_AUTONOMY` (`step`), `JARVIS_DESKTOP_MAX_STEPS` (30), documented in `.env.example`. Nothing changed in the real `.env`.
- Orchestrator: every owner turn resets the step counter; a stop phrase halts the desktop actions.
- Tests: `tests/tools/test_desktop_actions.py` (45 tests: fake Cua, both autonomy modes, stale/moved elements, secure fields, blocklist, refusals before asking, no consent cache, action log).

## Decisions taken in this session
- **Autonomy semantics.** `step` (default): every action asks, no session consent cache. `autonomous`: normal actions run without asking, dangerous ones still ask. This is CLAUDE.md rule 2 (human-in-the-loop for sensitive actions); relaxing it further needs an ADR. Not activated in the real `.env`.
- **Privacy limits hold in every mode**, they are not confirmations: password fields, Keychain and password managers, `.env`/`~/.ssh`/`secrets/`, typing keys or tokens, WhatsApp and banks.
- **No screenshots to any model** in A1. Only the accessibility tree is used.
- **Terminal**: readable (PR #14), but never typed into; commands go through `shell_run` confined to `~/JARVIS`. Only app-switch keys (cmd+tab…) are allowed while a terminal is in front.

## What is NOT done (carry-over)
- **Vision (A4)**: Chrome, Spotify, Docker Desktop and other Electron/canvas apps expose little or nothing in the accessibility tree; they need screenshots + a vision model under D4 (redaction/consent).
- **Global stop hotkey**: Cua Driver offers none, so the stop is the phrase "Jarvis, para" (also para/detente/alto/stop/basta/cancela) and the step limit. A hotkey would need a small native helper.
- Not tested live: coordinate click, drag, scroll (covered by unit tests only).
- Activating on the live service: set `JARVIS_DESKTOP_ACTIONS_ENABLED=true` and restart `com.jarvis.core` — only with the owner's OK.

## How to retake
1. Review and merge the A1 PR (no auto-merge).
2. With the owner's OK, enable `JARVIS_DESKTOP_ACTIONS_ENABLED=true` in `.env`, restart `com.jarvis.core`, try "abre Notas y crea una nota de prueba" from the PWA.
3. Plan A4 (vision) and the native stop hotkey.

## Risks / surprises
- Safari web content shows its password fields only when the tree is read with a `query` (e.g. "Contraseña"); without it the field can be missing from the element list. The type tool also refuses to type with no element when the window has any secure field.
- The osascript dialog window is not listed by `list_apps`.
- A synthetic note "Prueba Jarvis A1 (sintética, se puede borrar)" was left in the owner's Notes; it can be deleted.

## Tests / validation status
- Unit: `pytest` 1438 passed, 7 skipped. `ruff check` clean on touched files (one pre-existing ASYNC240 in `coding_agent/backends.py`). PWA `tsc --noEmit` OK.
- Live (Hub, tools called directly with a test confirmer, step mode, synthetic data):
  - Denied confirmation → nothing typed. Approved type into TextEdit 0.21 s.
  - Notes: open 1.86 s, observe 0.28 s, cmd+n 0.10 s, type 0.14 s.
  - cmd+tab 0.09 s (front app changed). Finder observe 0.37 s, focus 0.10 s, move 0.15 s, minimize 0.79 s.
  - Refused before asking (0.0 s): WhatsApp, 1Password, ghp_ token, typing in Terminal, Safari password field (click and type), action after "Jarvis, para".
  - Action log: no secret in it.

## Smoke tests pendientes (gate para avanzar)
- Desktop actions from the PWA on the live service (⬜ pending, needs the owner's OK to enable + restart)

## Token / time budget used
~1 session.
