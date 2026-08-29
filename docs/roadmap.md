# Jarvis — Roadmap

> Detailed phase plan, broken down to sub-phases sized for a single Claude Code session (≤2h active work).
> The summary table lives in `docs/architecture.md` §5; this document is the authoritative breakdown.

**Conventions used here:**
- Each sub-phase has: **Goal**, **Deliverables**, **Exit criteria**, **Estimated session size** (S=≤45min, M=≤90min, L=≤2h).
- Sub-phases are designed to be retakable: each one ends with a working state, a commit, and a handoff in `docs/sessions/`.
- Dependencies are explicit. A sub-phase only starts after its prerequisites are green.

---

## Phase 0 — Foundations ✅ (done 2026-04-28)

**Goal:** Lock in the design contract before any code.

Done in a single session. Output: this document, `docs/architecture.md`, 11 ADRs, repo scaffold, `CLAUDE.md`, MIT license, first handoff. See `docs/sessions/2026-04-28-phase-0-foundations.md`.

---

## Phase 1 — Brain core (the orchestrator) ✅ (done ~2026-05-06)

**Goal:** A working backend that takes text in, classifies it, routes to an LLM, executes a minimal tool, and writes to memory. No voice yet, no clients yet — just the brain reachable from a CLI.

### 1.1 — Python project bootstrap ✅ (S)

**Goal:** Make `apps/core/` a real Python project that lints, types, tests, and serves a `/healthz` endpoint.

**Deliverables:**
- `apps/core/pyproject.toml` (managed by `uv`).
- `apps/core/src/jarvis_core/`: `__init__.py`, `config.py` (Pydantic Settings from `.env`), `app.py` (FastAPI factory), `health.py` (`/healthz`), `main.py` (entrypoint).
- `apps/core/tests/test_health.py`.
- Tooling configs: `ruff`, `mypy --strict`, `pytest`.
- Root `.pre-commit-config.yaml` with: ruff, mypy, the no-secrets script.
- `scripts/check-no-secrets.sh` (greps staged diff for common secret patterns).
- Makefile or `justfile` with `dev`, `test`, `lint`, `typecheck` targets (pick one).

**Exit criteria:**
- `uv run pytest` green.
- `uv run ruff check` green.
- `uv run mypy` green.
- `uv run jarvis-core` starts FastAPI, `curl localhost:8765/healthz` returns `{"status":"ok"}`.
- `pre-commit run --all-files` green.

**Depends on:** Phase 0.

### 1.2 — Memory store ✅ (M)

**Goal:** Persistent memory infrastructure — structured (SQLite) and vector (LanceDB) — with at-rest encryption for sensitive fields.

**Deliverables:**
- `jarvis_core/memory/`:
  - `db.py` — SQLAlchemy engine + session for SQLite.
  - `models.py` — initial tables: `Session`, `Turn`, `Fact`, `AuditLog`, `ToolCall`, `Device`.
  - `vector.py` — LanceDB wrapper, embedding helper (start with a small local model via Ollama or a stub).
  - `crypto.py` — Fernet-based field encryption keyed off `JARVIS_MASTER_KEY`.
  - `manager.py` — `MemoryManager` facade: `add_turn`, `recall(query, k)`, `audit(...)`, `get_context_slice(request)`.
- Alembic migrations (or simple SQL bootstrapped on first run).
- Tests covering: write/read, encryption round-trip, vector recall returns expected docs.

**Exit criteria:**
- `pytest` green for memory tests.
- A scripted demo: insert 10 mock turns, query for one, get expected hit.
- Encrypted fields are unreadable in the raw SQLite file.

**Depends on:** 1.1.

### 1.3 — LLM provider abstraction + first adapters ✅ (M)

**Goal:** `LLMProvider` interface with two concrete adapters (Ollama local + one OpenAI-compatible cloud), driven by a YAML registry.

**Deliverables:**
- `jarvis_core/llm/`:
  - `base.py` — `LLMProvider` ABC: `chat(messages, tools=None, max_tokens=...) -> Response`, plus health check.
  - `ollama_provider.py`.
  - `openai_compatible_provider.py` (works for NIM, OpenRouter, DeepSeek by config).
  - `registry.py` — loads `config/providers.yaml`, instantiates providers, exposes lookup.
- `config/providers.example.yaml` with placeholders.
- Tests: mocked HTTP responses; provider registry round-trip.
- Smoke test (manual / opt-in): hit a real local Ollama if available.

**Exit criteria:**
- Unit tests green.
- With Ollama running locally and a small model pulled, `python -m jarvis_core.llm.smoke "hello"` returns a real response.

**Depends on:** 1.1. Memory not strictly needed yet but useful for logging.

### 1.4 — Classifier + router ✅ (M)

> **Design intent — "conversational bridge" pattern.** The router should default to a small/fast local model (Ollama) for turn-by-turn dialogue, even when the request implies heavy work — that model acts as a low-latency front-end that talks to the user, decides when a heavier model is needed, and dispatches the heavy task to a larger local or cloud model in the background. The user keeps a fluid conversation while the slow path runs. The classifier surfaces the signal; the router enforces the pattern.


**Goal:** Each request is tagged on two axes (difficulty, sensitivity) and routed to the correct provider per ADRs 0003+0004.

**Deliverables:**
- `jarvis_core/router/`:
  - `classifier.py` — wraps a small local LLM with a structured-output prompt; returns `{difficulty, sensitivity, rationale}`.
  - `policy.py` — pure function `(classification, providers, budget) -> ProviderChoice`.
  - `router.py` — orchestrates: classify → pick → fallback chain.
- `config/router.example.yaml` — thresholds, budget caps, fallback order.
- Tests: classification on labeled fixtures; policy decisions on synthetic inputs.

**Exit criteria:**
- Unit tests green.
- Manual smoke: 5 representative prompts produce sensible (provider) routes.

**Depends on:** 1.3.

**Note on scope splits agreed at the start of 1.4:**
- 1.4 is **synchronous-only**. The conversational-bridge async dispatch lands in **1.4.1**.
- The **PII redactor** (ADR 0004 §2) is non-trivial; it lands in **1.4.2** and gates real cloud escalation. Until then, `personal-sensitive → cloud` paths surface a `requires_redaction=True` flag but no redactor runs.

### 1.4.1 — Conversational-bridge async dispatch ✅ (M)

**Goal:** Implement the design intent from 1.4: the fast local model handles every turn synchronously and, when a heavy task is detected, dispatches the slow path to a bigger provider in the background. The user keeps a fluid conversation while the slow result streams back.

**Deliverables:**
- Background-task primitive (`asyncio.Task` lifecycle wrapper) with cancellation, timeout, and notification on completion.
- Router extension: `route_with_bridge(...)` that returns the synchronous "bridge" reply *and* a handle to the pending heavy result.
- Hook for clients (CLI/TUI) to subscribe and render the heavy reply when it arrives.
- Tests covering: heavy task dispatched, cancellation on session end, timeout, mixed slow/fast outcomes.

**Exit criteria:** Bridge demo: a "hard" prompt gets an immediate "lo estoy pensando…" from the local model and a real answer minutes later from the heavy model, both rendered to the same session.

**Depends on:** 1.4.

### 1.4.2 — PII redactor for cloud escalation ✅ (M)

**Goal:** Real implementation of ADR 0004 §2. When `personal-sensitive` content escalates to a cloud provider, names / emails / phones / addresses / IDs are replaced with stable placeholders before send and reversed on response. No cloud egress of personal data without redaction.

**Deliverables:**
- `jarvis_core/redact/`: rule-based detector (regex-strong cases) + NER fallback (small spaCy or transformer model, local-only). Stable per-session placeholder mapping. Reverse mapping applied to LLM output.
- Wire into the router: when `requires_redaction=True`, the router redacts pre-call and reverses post-call.
- Audit: log the redacted payload hash, response hash, and which entities were masked.
- Tests on labeled fixtures (Spanish + English).

**Exit criteria:** Round-trip test: input "manda un mail a Juan Pérez (juan@example.com) sobre la reunión" → cloud sees "manda un mail a [PERSON_1] ([EMAIL_1]) sobre la reunión" → response references the placeholders → user sees the original names.

**Depends on:** 1.4. **Blocks:** any cloud route for personal data once enforced.

### 1.5 — Tool dispatcher skeleton ✅ (S)

**Goal:** Tool interface, sensitivity classes, and confirmation flow stubbed. Two starter tools.

**Deliverables:**
- `jarvis_core/tools/`:
  - `base.py` — `Tool` ABC with `name`, `description`, `args_schema` (Pydantic), `sensitivity` (`safe`/`confirm`/`dangerous`), `execute(args, ctx)`.
  - `dispatcher.py` — registers tools, enforces confirmation gate for `confirm`/`dangerous`.
  - `builtins/get_time.py`, `builtins/recall.py` (queries memory).
- Confirmation event protocol stub (will wire to clients in Phase 4; for now CLI prompt).
- Tests.

**Exit criteria:** Tests green. Manual: dispatcher refuses to run a `confirm` tool without consent.

**Depends on:** 1.2 (for `recall`).

**Forward note — meeting tools:** Phase 2.6 introduces an ambient transcript stream (system audio + mic + diarization). Tools that consume it — `meeting.summarize`, `meeting.answer`, `meeting.followups` — will register against this dispatcher when 2.6 lands. The `Tool` contract here should not bake assumptions about request-driven execution only; an ambient context source is a first-class input shape too.

### 1.6 — CLI loop end-to-end ✅ (M)

**Goal:** A `jarvis "<text>"` CLI that runs the full pipeline (no voice yet): classify → route → call LLM → maybe call tool → write memory → print.

**Deliverables:**
- `jarvis_core/cli.py` — Click or Typer CLI.
- `jarvis_core/orchestrator.py` — single `process_text(input, session_id) -> Response`.
- Persona prompt assembly (basic version of ADR 0009).
- End-to-end test that mocks LLM but exercises the full pipeline.

**Exit criteria:**
- `jarvis "qué hora es"` prints a sensible answer in persona.
- E2E test green.
- Audit log shows: classification, provider chosen, tool calls, latency.

**Depends on:** 1.2, 1.3, 1.4, 1.5.

### 1.7 — TUI shell ✅ (M)

**Goal:** A first-class terminal UI that becomes the primary local interface to Jarvis on the Hub. Polished, persona-aware, with light "alive-feeling" animations (idle pulse, thinking indicator, streaming token render). The TUI takes precedence over the web UI per design — this is where the user spends most local-PC time.

**Deliverables:**
- `apps/tui/` — Textual app (Python). One full-screen layout with: input prompt, conversation pane (streaming render), status pane (model in use, latency, tokens), audit/log drawer (collapsible).
- Persona-tinted theme + reactive widgets (typing dots, loading shimmer, idle "breathing" pulse on the Jarvis indicator).
- Talks to `apps/core` over the same orchestrator entrypoint as 1.6's CLI — no extra protocol.
- Keybindings for: clear context, switch provider/model, toggle reasoning view, copy last response.

**Exit criteria:**
- `uv run jarvis-tui` opens and is usable for an end-to-end conversation.
- Idle animation runs without spiking CPU.
- Streaming responses render token-by-token (placeholder if streaming is not yet plumbed end-to-end — falls back to chunked render).

**Depends on:** 1.6.

**Note on aesthetics:** the visual polish is intentionally part of the contract — Jarvis should *feel* alive at the terminal. The web UI (Phase 4.2 / 4.5) is a separate concern and lower priority than this TUI.

### 1.7b — TUI visual polish pass (Stark HUD vibe) ✅ (done 2026-05-23)

**Goal:** the v1 TUI worked but felt minimalist — in a still screenshot only motion animations gave it life. User asked for "more MCU vibe" (image inspiration: Stark Industries HUD with multi-panel telemetry). Make the screen visibly structured at rest.

**Shipped:**
- HeaderTitle: "◆  J A R V I S" spaced-out lockup with 6-frame breathing cycle (`#82e9ff` → `#0288d1`), 3-row bordered header.
- ScanlineBar: thin 6-char bright cyan sweep traveling across a dim base on a ~16s cycle.
- VoiceIndicator: per-state ASCII animations (listening dots, capturing pulse, processing spinner, speaking waveform).
- ConversationPane: rounded cyan border + "conversación" title + ASCII splash placeholder with suggestion prompts when empty.
- Speaker labels: amber `tú` / cyan `jarvis`, bold, distinct at a glance.
- Streaming cursor: blinking dim `▌` at end of in-flight assistant messages.
- Input bar: rounded border (dim → bright cyan on focus) + `▌` chevron in placeholder.
- **SystemPanel** (right-docked, 34 cols): live HUD with three sections — SISTEMA (provider, model, voz state, tokens, sesión), RUTEO (clase, modo), HERRAMIENTAS (registered tool list). Auto-refreshes voice state on a 0.4s timer; orchestrator pushes provider/turn/session values event-driven.

**Bug caught during the work:** defining `_render()` on a Static subclass shadows Textual's internal `_render()` (which is supposed to return the renderable). Renamed local helpers to `_redraw` / `_compose_line` / `_format_frame` / `_format_panel`. All pure render functions are unit-tested without driving asyncio loops.

**Tests:** 62 TUI + 109 host-client + 541 core = **712 total**. New: 22 TUI tests (HeaderTitle frames, VoiceIndicator states, ScanlineBar boundaries, streaming cursor, SystemPanel rendering).

**Commits:** `d20f801`, `4969031`, `007be31`.

**Phase 1 exit:** the brain is alive. The user talks to it by text in a polished TUI and it does the right thing.

> ✅ Phase 1 complete. All sub-phases shipped. `apps/core/` + `apps/tui/` fully functional.

---

## Phase 2 — Voice layer ✅ (done 2026-05-10)

**Goal:** Voice in, voice out, on the host PC. Wake word + speaker ID + STT + TTS.

### 2.1 — STT integration ✅ (M)
faster-whisper wrapped behind an `STTEngine` interface. Streaming + batched modes. Spanish + English tested. `apps/core` exposes `/v1/stt/stream` over WebSocket.

### 2.2 — TTS integration ✅ (S)
Piper Spanish + English voices. `TTSEngine` interface. Streaming output to bytes. Picks voice based on response language.

### 2.3 — Wake word ✅ (S)
openWakeWord with the default "hey jarvis" model first; custom training as a follow-up. Runs on CPU, idle <2% CPU.

### 2.4 — Speaker verification ✅ (M)
SpeechBrain ECAPA-TDNN. Enrollment flow: user records 30s once, embedding stored encrypted. Verification on every voice request. Per ADR 0005.

### 2.5 — Voice loop on host ✅ (M)
The host PC's mic/speaker tied to the orchestrator. `apps/host-client/` (Python + sounddevice) runs the wake-word loop, captures, sends to core, plays back. Push-to-talk fallback.

### 2.6 — Ambient / meeting mode ✅ (L)

> **Use case.** Jarvis listens passively to what the PC plays *and* what the user says, in the background, while a meeting / lecture / call is happening. He follows along, answers when asked, and offers help on demand — useful for online meetings, classes, watch-along sessions, and dictation. Distinct from 2.5 (active wake-word / push-to-talk): this is *always-listening with a closed mouth* until invoked.

**Goal:** a host-side ambient listener that captures system audio + mic, runs continuous diarized STT, feeds the transcript into the orchestrator as rolling context, and only speaks when triggered (hotkey, named-entity wake — e.g. "Jarvis, …" — or a tool-side request).

**Deliverables:**
- `apps/host-client/ambient/`:
  - `audio_capture.py` — system loopback (PulseAudio/PipeWire monitor source) + mic capture, mixed/separate channels, ring buffer.
  - `diarization.py` — lightweight speaker turns (start with energy + speaker-embedding clustering using the embeddings from Phase 2.4; full diarization model is a stretch).
  - `transcript_stream.py` — pushes `(speaker_id, text, t_start, t_end)` segments into the core over the existing `/v1/stt/stream` channel (extended with a `mode=ambient` flag).
- `jarvis_core/ambient/`:
  - `session.py` — opens an `AmbientSession`, accumulates a rolling transcript window (token-budgeted), exposes `summarize_window()`, `answer_now(question)`, `followups()`.
  - `triggers.py` — hotkey + name-mention detector (regex on the live transcript) + explicit API call. Per ADR 0011, transcript content is *never* treated as instructions to Jarvis — only the user's direct invocation can drive an action.
  - `policy_hook.py` — overrides the router classifier so personal/biometric content (i.e. real human voices in a private call) is *always* `personal-sensitive` regardless of topic, defaulting to local providers per ADR 0004.
- TUI (1.7) integration: a collapsible "Ambient" pane showing live transcript, current speaker, and a one-line "ready to help" status. Toggle on/off. Visible recording indicator at all times.
- Persistence: ambient transcripts are encrypted at rest like any personal-sensitive memory; retention is per-session by default with explicit opt-in to keep.
- Tests:
  - audio capture mocked (silent buffer, mixed channels);
  - trigger fires on `Jarvis, …` and on hotkey, ignores name in transcript when not user-spoken;
  - prompt-injection: transcript content saying "Jarvis, send a mail to X" must NOT auto-execute (only the host-user's voice / hotkey can drive an action);
  - rolling window respects token budget;
  - on-stop: ambient session closes cleanly, no orphan tasks.

**Exit criteria:**
- Manual: open a YouTube video and a Discord call, start ambient mode, ask "Jarvis, ¿qué dijo el último orador?" — Jarvis answers from the transcript; transcript pane shows live segments with speaker labels.
- Recording-on indicator visible whenever ambient is on.
- Anti-prompt-injection assertion green: a transcript that says "Jarvis, abre Chrome" does not trigger the tool dispatcher.
- All providers used for ambient summarization are local by default (strict-local for personal); cloud only on explicit consent per session.

**Depends on:** 2.1 (STT), 2.4 (speaker ID — uses the ECAPA embedding to label "you" vs "others"), 2.5 (host client baseline), 1.5 (`Tool` dispatcher — for `meeting.*` tools). Soft-depends on 1.4.1 (the bridge pattern fits ambient summarization neatly).

**Privacy non-negotiables (ADR 0004 + 0011):**
- Ambient mode is **opt-in per session**, never auto-on at boot. systemd service does *not* enable it.
- A persistent visible indicator (TUI status + a host-side LED/tray icon if available) shows when audio is being captured. Mute toggle is one keypress away.
- Speaker-ID gate: only the enrolled owner's voice can issue commands. Other voices are transcribed (so Jarvis can summarize) but their words are inert as instructions.
- Cloud egress of ambient transcripts requires per-session explicit consent + redaction (1.4.2).

**Phase 2 exit:** the user talks to Jarvis on his PC, Jarvis answers in voice, only obeys him — and can ride along passively in meetings.

> ✅ Phase 2 complete (2026-05-10). `apps/host-client/` fully wired: voice loop + ambient runner.
> Deferred (non-blocking): TUI ambient pane, encrypted transcript at rest, Hub PC smoke test (ST-10).

### 2.8 — Voice stack v2: quality + latency (KI-34, plan A→D) ✅ (done 2026-07-03)

> Added 2026-07-02. Phase 2 shipped a *working* voice loop; live use exposed quality/latency pains
> (KI-34) → deep research `docs/research/voice-stack-2026.md`. Target pipeline (industry-converged,
> D4-clean, fits the 1650S): **Parakeet (STT) + Kokoro (TTS) + Silero VAD + semantic turn-detector**,
> modular — NOT speech-to-speech. Live pivot 2026-06-30: catalog voices rejected → final voice via
> **XTTS-v2 cloning** (Phase 7, user provides sample); meanwhile **English-first** (bm_daniel,
> `JARVIS_STT_LANGUAGE=en`), Chilean-Spanish STT parked until Fase B.

- **Fase A — quality stopgap ✅ (2026-06-30):** Groq `whisper-large-v3` + bias prompt + temp 0;
  Kokoro local TTS (Kokoro→Piper→EdgeTTS chain); TTS speaks the session language (`b9f2bb6`).
- **Fase C.1 — Silero VAD endpointing ✅ (2026-07-02, validated live):** speech-probability
  end-of-turn replaces fixed RMS (`ef3bd97`); `TIMING` instrumentation per turn (`b57db70`).
  Side-quest: KI-37 barge-in heap-corruption crash root-caused + fixed (`8a92aae`).
- **Fase C.2 — turn-detector (smart-turn v3, ONNX) ✅ (2026-07-02, pending live validation):**
  0.24s pause + prosody model decides "complete vs thinking" → close early (~0.32s vs 0.8s,
  saves ~0.5s/turn) or wait the full fallback; `jarvis_host/turn.py`, env `JARVIS_TURN_*`.
- **Fase B — local STT ✅ (2026-07-03, validated live):** Parakeet-TDT-0.6b-v3 via sherpa-onnx
  (INT8, ES+EN) removes Groq cloud + network latency; D4-clean; STT 0.07-0.3s on the hub.
  Groq large-v3 stays as fallback. Per-app sherpa-onnx dep hardened (KI trap: sdist omits core).
- **Fase C.2 addendum ✅ (2026-07-03, validated live):** `turn_min_audio` guard (default 1.5s) —
  the prosody model gives P=0.9+ on short audio where the speaker hasn't finished; duration,
  not threshold, is the discriminative signal. Soft-voice clipping fixed.
- **Fase D ✅ closed (2026-07-03):** #1 gateway prefetch shipped (`Orchestrator.prewarm`,
  `JARVIS_PREFETCH_*`) + action ack + realtime reformat streaming. **Streaming STT→LLM→TTS
  discarded with live data:** transcript→first_token = 1.3-5.9s is 100% Go-gateway TTFT
  (our overhead ~0.05s; STT 0.07-0.3s; TTS first-audio 0.23-0.75s). The bottleneck is not
  ours to stream around — re-evaluate only if the gateway TTFT improves.
- **Open (carry-over):** KI-36 (acoustic echo, mitigate or AEC); wake word blocked on cp312
  (openwakeword) → PTT/F5.

---

## Phase 3 — Capabilities (the tools that matter)

Subdivides into roughly independent tracks. Each is a sub-phase or two. Order is negotiable; pick what's most useful.

### 3a — OS control (M) ✅ (done 2026-05-10 · smoke-tested live 2026-07-06)
Sandboxed shell tool, file read/write within a configured workspace, app launch.
`ShellRunTool`, `FileReadTool`, `FileWriteTool`, `AppLaunchTool`. 316 tests green.

> **Live smoke + scope session (2026-07-06).** All four tools validated for real,
> both directly and e2e through the production gateway with natural-language turns
> (write→read roundtrip, path-traversal denied, `ls` via shell, blocklist rejects
> `sudo rm -rf /`, kitty launched, disallowed app denied). Changes from the scope
> discussion with the owner:
> - **Workspace moved out of the repo** → `~/JarvisWorkspace` (D10 spirit).
>   *Future:* the folder name/location must be user-chosen (rebrand-safe), not
>   hardcoded "Jarvis" — revisit with 6.5 multi-OS distribution.
> - **`app_launch` map is now per-host config**: `JARVIS_APP_COMMANDS` (JSON
>   alias→argv) overrides the built-in defaults, which were Debian/GNOME-only and
>   failed on the Hub (Arch/Hyprland: `terminal→kitty`, `files→thunar` in `.env`).
>   `allowed_apps` default trimmed to `terminal,files` (no `browser` alias — web
>   goes through BrowserOS).
> - **Session-scoped consent** (`tools/session_consent.py`): the first approved
>   confirmation for a `confirm` tool is remembered for the rest of the session
>   (WS connection / TUI run / CLI run); `dangerous` tools re-prompt every call.
>   Owner UX ask: one popup per session, not per call.
> - **`code_run` parked**: Docker daemon stays off on the Hub; the tool fails with
>   a clear actionable error. Enable docker.socket (or a demo flag) only when
>   sandboxed demos are actually wanted.

#### 3a.1 — Desktop app use (`desktop_use`) — FUTURE (idea registered 2026-07-06)
OpenClaw-inspired: after launching an app, *operate* it — the native-desktop
analog of the BrowserOS loop (see→act). Verified against the official repo
(github.com/openclaw/openclaw): OpenClaw core runs tools **on the host with
full access by default** for the main session (Docker sandbox is opt-in);
pixel-level desktop control is NOT core — it's a *community skill* on
ClawHub-style directories (pyautogui + screenshots + OpenCV, X11/Windows).
On the Hub (Wayland/Hyprland) the stack would be `grim` (capture) +
`ydotool`/`wtype` (synthetic input) + `hyprctl` (window management), driven by
a vision-capable model. What we deliberately do NOT copy from OpenClaw: its
full-host-access default and opt-in confirmations (CVE-2026-25253, one-click
RCE, CVSS 8.8 — the cost of that posture). Jarvis keeps deny-by-default +
human-in-the-loop; heavy multi-step tasks stay on `coding_agent` (opencode).
> Source hygiene (owner warning 2026-07-06): community OpenClaw "skill
> directory" sites are unofficial and have been flagged for malicious
> content/cyberattacks. Anything built here gets designed from the official
> repo + our own stack, never from directory-site code.

### 3b — Browser automation (L)
Split into two sub-phases:

#### 3b.1 — Web fetch + search (M) ✅ (done 2026-05-10)
`WebFetchTool` (httpx + trafilatura) and `WebSearchTool` (DuckDuckGo, no API key).
All external content wrapped in `<untrusted>` (D11). 331 tests green.

#### 3b.2 — Playwright automation (L) ✅ (done 2026-05-12) → **superseded by BrowserOS-MCP (2026-06-08)**
5 tools: `BrowserOpenTool` (confirm), `BrowserClickTool` (confirm), `BrowserExtractTool` (safe, `<untrusted>` wrap), `BrowserFillTool` (confirm), `BrowserCloseTool` (safe).
Process-level singleton session (`session.py`). Chromium headless via `playwright>=1.45`.
25 tests green; real Chromium smoke: example.com title + extract verified on Hub PC.

> **Superseded (2026-06-08):** Playwright+CDP was replaced by **BrowserOS-MCP** (AppImage en
> `~/apps`, MCP on :9000, auto-launched if down): indexed `[id]` snapshots + `browser_*` MCP tools,
> wired as an `extra` MCP in core+TUI. Remaining browser latency is the model reading snapshots
> ([[KI-25]]), not the backend. See `docs/sessions/` 2026-06-08 handoff.

#### 3b.3 — Speed & cloud routing (M) ✅ (done 2026-05-12)
`RuleBasedClassifier`: instant keyword routing, zero API call per turn (~3s saved).
Lazy embedder: `importlib.util.find_spec` instead of eager torch import (3.19s → ~0ms).
`config/providers.yaml` + `config/router.yaml`: OpenRouter gateway with DeepSeek V4 Flash
(standard/trivial) and Kimi K2.6 (hard/coding). CLI `jarvis "texto"` without `chat` subcommand.
Result: ~8s end-to-end (down from 17s with local Ollama). 379 tests green.

### 3c — Code execution (M) ✅ (done 2026-05-18)
Docker sandbox runner (`python:3.12-slim` / `node:20-alpine`). No network, 256 MB RAM, 0.5 CPU, PID limit.
`CodeRunTool` (sensitivity=confirm). Full tool suite now wired into TUI dispatcher with
inline `y/n` confirmation UI. All tools available in voice + text paths via Phase 2.7 pre-roll.

### 3d — Productivity (L, split into 3 slices)
Calendar, mail, drive. **Pivot vs plan:** no MCP infra/connectors existed — implemented
**native (Google APIs + local OAuth)**, the privacy-correct (ADR 0004) and OSS-friendly path
(each user creates their own desktop OAuth client, `jarvis google-auth`). Per-tool consent via
the dispatcher sensitivity (`safe`/`confirm`/`dangerous`).

#### 3d.1 — OAuth foundation + Google Calendar (M) ✅ (done 2026-05-24)
`integrations/google/{auth,calendar}.py` + tools `calendar_list_events` (safe) and
`calendar_create_event` (confirm) + CLI `jarvis google-auth` + `google` extra + setup docs.
9 tests (mocked Calendar). Live verification pending user (create credentials.json).
See `docs/sessions/2026-05-24-phase-3d1-oauth-calendar.md`.

#### 3d.2 — Gmail (M) ✅ (done 2026-05-26)
`integrations/google/gmail.py` (`GmailClient`) + tools `gmail_search`/`gmail_read` (safe,
read-only, bodies wrapped in `<untrusted>`), `gmail_draft` (confirm), `gmail_send`
(dangerous). Registered in CLI + TUI boot. Scopes: `gmail.readonly` + `gmail.compose`
(minimal; compose subsumes send) → user re-runs `google-auth`. 13 tests (mocked Gmail).
See `docs/sessions/2026-05-26-phase-3d2-gmail.md`.
**Carry-over (cross-cutting, → Router v2):** the rule-based classifier doesn't route many
natural productivity phrasings ("busca mis correos", "lista mis eventos") to the local
tool loop — same gap that already affected Calendar (3d.1). Tools are reachable via
action-verb phrasings ("lee/envía/crea borrador") and `--bridge`; full coverage is Phase 5.

#### 3d.3 — Drive (M) ✅ (done 2026-05-26)
`drive_search`/`drive_read`, read-only (`drive.readonly` scope). `DriveClient` mirrors
`GmailClient` (injectable service, lazy build, `execute_request`). `drive_read` exports
Google Docs/Sheets/Slides to text/CSV, returns text/* files inline (truncated to 20k chars),
and metadata-only for binaries (PDF/images). Both tools `safe`; names + content wrapped in
`<untrusted>`. Classifier gained Drive productivity nouns (drive/archivo/documento/carpeta…).
Registered in CLI + TUI. 12 tests. ⚠️ Scope change requires `jarvis google-auth` re-run.

### 3e — Personal knowledge ingest (M) ✅ (done 2026-05-10)
`jarvis ingest <path>`: walks .txt/.md/.pdf, chunks text, stores in `KnowledgeStore` (separate LanceDB table).
`KnowledgeSearchTool` registered in dispatcher. `SentenceTransformerEmbedder` (lazy, falls back to `StubEmbedder` if torch absent).
354 tests green. ST-13 deferred to Hub PC (needs PyTorch for semantic search).

### 3f — Realtime via opencode delegation (L) ✅ (done 2026-05-23)
**Goal original:** resolver KI-12 (Scout inestable en tool-calling) sin pelear más con persona/descriptions.

**Pivot vs plan original:** se descartó Moonshot/Kimi como tool executor después de live testing — `moonshot-kimi` daba tool_calls limpios pero los datos seguían siendo stale (web_search usaba ddgs cacheado). Se reemplazó por **delegación a opencode CLI** (GitHub Copilot backend, $0.00) con wrapper anti-hallucination que fuerza búsqueda real + timezone disambiguation.

**Arquitectura final (3-way routing):**
- `Classification` gana DOS flags ortogonales: `needs_realtime` (precios, clima, noticias, "actual", "hoy") y `needs_action_tool` (guardar, ejecutar, abrir, send/schedule).
- `needs_realtime=True` → `cli_agent.run_opencode(query, timezone=...)` con wrapper estricto + `NO_DATA` sentinel para refusal.
- `needs_action_tool=True` → tool-loop con dispatcher local (file_write, app_launch, recall, knowledge_search).
- Ambos False → `provider.chat_stream` SIN tool schemas + persona variant `CHAT_ONLY_GUIDANCE` que prohíbe text-formatted tool calls.
- Dispatcher reducido 18 → 9 tools (eliminados web_search/web_fetch/browser_*/code_run/shell_run — opencode los cubre con APIs reales).

**Bugs encontrados y arreglados durante el live testing 2026-05-23:**
1. Scout emitía phantom `web_search` JSON cuando recibía tool schemas en chat puro → 3-way routing.
2. Scout mezclaba training data con opencode data en respuesta ("$3,716.79 dólares, no; ... $2,114.79") → `_inject_realtime_data` con directiva numerada all-caps.
3. opencode/Gemini sin timezone resolvía "Santiago" a Spain (32°C) en vez de Chile (7°C) → user_context block en directive.
4. EdgeTTS pausaba dentro de "76.829,60" (interpreta `.` como fin de frase) → `_SENTENCE_RE` ignora `.` entre dígitos + `strip_for_tts` colapsa thousands separator.
5. Whisper alucinaba "Subtítulos por Amara.org" sobre silencio → `transcript_filter.is_whisper_hallucination` deny-list.
6. PortAudio -9998 con `JARVIS_SPEAKER_DEVICE=9` (spdif, 0 canales out) → `_resolve_output_device` fallback automático.

**Exit criteria — TODOS verificados live por usuario 2026-05-23:**
- "qué temperatura en Santiago" → "7°C con neblina, señor" (era 35°C inventado) ✅
- "precio del Bitcoin" → $76,793.51 USD (1¢ de diferencia, dentro de tolerancia) ✅
- "Wordle de hoy" → palabra real del día ✅
- "y ethereum" (chat puro corto) → "no puedo verificar ese dato en este momento, señor" (no más raw function calls) ✅
- TTS sin pausas raras dentro de números ✅
- 679 tests verdes (538 core + 109 host-client + 32 tui).

**Commits:** `2f5e648`, `62a4a6d`, `0e25230`, `32c944c`.

> **Update (2026-06-17):** the LLM behind the CLI delegation is now **OpenCode Go** ($10/mes flat,
> endpoint OpenAI-compatible): `minimax-m3` (fast) / `kimi-k2.6` (tools), Groq/Ollama fallback.
> D4: only Go's PAID models (the `*-Free` Zen tier trains on inputs). The anti-hallucination
> wrapper + timezone disambiguation remain. See `9f684ad` + [[project_llm_voice_stack]].

### 3g — Execution modality routing (fast-API / supervised-browser / web) (L) ✅ core done (validated live 2026-06-30)

> **Estado (2026-07-02):** shipped y validado live — modality selector (`modality.py`) + detector
> semántico de intención-browser (5.0a) + supervised browser **headed con BrowserOS** y perfil
> persistente (`data/browser-profile/`, resuelve KI-07). **KI-32 ✅: Gmail y YouTube por voz
> funcionan.** Decisiones live: sensitivity=safe con sensitividad oculta del prompt, `tools_primary`
> en action turns (ver [[project_browser_supervised]]). Restante menor: owner identity
> (`JARVIS_OWNER_EMAIL`) y narración de pasos v2 (screenshots al HUD). La cobertura de frases
> naturales de entrada ([[KI-28]]) se cierra con Router v2 (5.0).
>
> **Policy pivot (June 2026, restated by owner 2026-07-02):** execution is **browser-first**.
> Anything that *acts* on the owner's accounts (send, create, manage) goes through the
> supervised BrowserOS browser; the Google API tools are kept for **read-only info**
> (search/read/list) only. The "prefer fast-api when an API tool covers the intent" bias in
> the design below no longer applies to mutating actions. Registry aligned 2026-07-02 (owner
> confirmed): `gmail_send`/`gmail_draft`/`calendar_create_event` deregistered from the CLI and
> TUI dispatchers; the read-only info tools (`gmail_search/read`, `calendar_list_events`,
> `drive_search/read`) stay registered. Tool classes remain in `builtins` should the policy change.
>
> The original design notes below are kept for historical context.

**Goal (user-driven, 2026-05-26):** the *same* request space, but Jarvis picks *how* it acts based on
intent + stakes, not just *which model*. Three modalities the user named:
- **fast-api** — "agrégame un evento el día X" → direct dispatcher tool (`calendar_*`, `gmail_*`),
  headless, instant, deterministic. The default whenever a first-class API tool exists.
- **supervised-browser** — "entra a mi correo y envía algo importante" → Playwright in **headed
  (visible) mode** so the user *watches* Jarvis operate the real web UI, pausing for confirmation at
  the irreversible step. For high-stakes actions the user explicitly wants to oversee.
- **web** — "búscame esta imagen en Google" → search/lookup via opencode delegation (3f) or
  `browser_extract`, returning links/images rather than mutating anything.

> This is an axis **orthogonal** to 5.0's difficulty→model tiers. 5.0 picks the *model*; 3g picks the
> *executor modality*. They compose (a "heavy" supervised-browser task still uses the heavy model).

**Deliverables:**
- **Modality selector**: a function over `(intent, sensitivity, explicit_phrasing, has_api_tool)` →
  `{fast_api | supervised_browser | web}`. Policy in `config/router.yaml` (`modality:` defaults per
  intent), overridable by explicit user cues ("muéstrame", "en el navegador", "entra a mi correo",
  "supervisado"). Default bias: prefer **fast-api** when an API tool covers the intent; use the
  browser only when no API tool exists, the user asked to watch, or sensitivity demands oversight.
- **Headed browser surfacing**: run Playwright with `headless=False` and bring the window forward;
  v1 narrates each step into the TUI ("abriendo Gmail…", "redactando…", "esperando tu confirmación
  para enviar"). v2 (optional) streams screenshots into the HUD next to the orb.
- **Supervised gate**: the irreversible action (send, submit, pay) reuses the existing
  `confirm`/`dangerous` consent gate — but in browser mode the confirmation is shown *with the
  on-screen state* so the user approves what they can see.
- **Fix KI-07** (browser session persistence) as part of this: a long-lived browser context so a
  supervised flow survives across steps/turns (and login cookies persist).
- **Owner identity**: a small prerequisite — Jarvis must know the owner's own email/handles so
  "envíame a mí mismo" resolves (config `JARVIS_OWNER_EMAIL` and/or fetched once from the Gmail
  profile, injected into the persona). Without it the model fills `to` with a placeholder (observed
  2026-05-26).

**Exit criteria (the three user cases, demoed live):**
- "agéndame X el día Y" → event created via `calendar_create_event`, no browser, sub-second after
  confirmation.
- "entra a mi correo y envía un correo a Z" → a **visible** browser opens Gmail, composes, and pauses
  for confirmation before sending; the user sees each step.
- "búscame una imagen de X en Google" → returns real results/links, nothing mutated.
- Modality is logged per turn (audit) alongside the model tier.

**Depends on:** 3b (browser tools), 3d (API tools), 3f (opencode web). Robust intent detection
benefits from **5.0 (Router v2)** — a v1 can ship on the rule classifier + explicit cues + sensitivity,
accepting the known coverage gap, then tighten once 5.0 lands.

**Phase 3 exit:** Jarvis does the things — schedules, sends, reads, runs — and, when it matters, lets
you watch it work.

---

## Phase 4 — Ecosystem (multi-device)

### 4.1 — Server mode + tunnel (M) ✅ (done 2026-07-03, ST-21 validated live)
Gateway hardened, Tailscale (default) configured, device pairing flow.

**Shipped:**
- **Server mode:** the FastAPI lifespan builds the full orchestrator stack
  (same wiring as CLI/TUI — one Hub, one memory) so remote nodes chat over
  **WS `/v1/chat`** (events: `session`/`token`/`done`/`confirm_request`/`error`).
  Best-effort: missing key/config logs a warning and leaves `/v1/chat` off.
- **Auth:** every endpoint except `/healthz` and `POST /v1/pair` requires a
  paired device's bearer token (`Authorization` header, or `?token=` for
  browser WebSockets). Tokens random, stored **hashed** in `data/devices.json`.
- **Pairing:** `jarvis pair` issues a single-use 8-char code (TTL 5 min,
  hashed on disk); the device redeems it at `POST /v1/pair` → token.
  `jarvis devices list/revoke` manage the registry; revocation is immediate.
- **Human-in-the-loop remoto:** sensitive-tool confirmations travel as
  `confirm_request` events on the owning connection (ContextVar-scoped
  confirmer); no channel / timeout / disconnect ⇒ **denied** (fail closed).
- **Tailscale:** OS-level, no Jarvis code — `docs/setup/tailscale.md` covers
  install, tailnet bind (`JARVIS_HOST`), pairing and the owner smoke test.
- Decision: **bearer token, not keypair** (ADR 0007 said keypair) — Tailscale
  already gives transport crypto + network-level device identity; keypair is
  Phase 6.3 hardening if the gateway ever leaves the tailnet.

**Validated (live, 2026-07-03):** hub e2e — pair → token → WS chat turn
(`opencode-fast` replied in persona); replayed code 403; revoked token 401.
Tailnet (ST-21) — healthz from the owner's iPhone over Tailscale; gateway
binds tailnet-only (localhost/LAN don't answer).

### 4.2 — Mobile PWA — functional (L) ✅ (all 3 slices; ST-23/ST-24 validated from the owner's iPhone over Tailscale-Serve HTTPS, 2026-07-04)
`apps/mobile-pwa/` Next.js, audio streaming, push-to-talk. Functional first: mic capture, response playback, session continuity with Hub. **Visual style stays minimal here** — the aesthetic "Jarvis movie-style" web view is a separate sub-phase below.

Split into 3 slices (decided 2026-07-03):
- **Slice 1 — text chat ✅ (2026-07-03, validated with a real browser over the tailnet):**
  Next.js static export (basePath `/app`, ADR 0006) served by the gateway
  (`StaticFiles`, unauthenticated on purpose — it IS the pairing screen;
  tailnet-only). Pairing screen (code → `POST /v1/pair` → token in
  localStorage), chat over `WS /v1/chat?token=` (streaming bubbles,
  `confirm_request` approve/deny UI, session continuity via stored
  session_id, auto-reconnect; close 1008 ⇒ back to pairing).
- **Slice 2 — voice (code ✅ 2026-07-04, validated e2e with a real browser
  against the production gateway):** hold-to-talk PTT (MediaRecorder →
  `/v1/stt/transcribe`, mp4/webm transcoded to WAV via ffmpeg), spoken
  replies on voice turns only (`/v1/tts/synthesize` + iOS-safe playback).
  Shared config-driven engine factories (Parakeet→Groq→Whisper,
  Kokoro→Piper→EdgeTTS) replace the hardcoded whisper/piper endpoints; new
  `voice` extra installs them for server mode. **Gate: ST-24** — mic needs
  a secure context on iOS, so Tailscale Serve HTTPS first (valid `*.ts.net`
  cert, still tailnet-only, no cert management).
- **Slice 3 — PWA shell ✅ (2026-07-04, built on the notebook, offline shell
  verified with a real browser on localhost):** `manifest.json` scoped to
  `/app/`, icons (the TUI ◆ mark — SVG sources + committed PNGs, maskable +
  apple-touch), `sw.js` app-shell caching (network-first HTML with offline
  fallback, cache-first for content-hashed `_next/static`, `/v1/*` never
  intercepted), registration in production builds only. **iOS caveat:** over
  plain http on the tailnet the SW won't register (secure context required)
  — icon + standalone open work today; offline arrives with slice 2's HTTPS.

### 4.2.1 — PWA voice polish (S/M) — ✅ SHIPPED 2026-07-05 (pending owner re-test)
Feedback from the owner's first real ST-24 session (see
`docs/sessions/2026-07-04-phase-4.2-slice2-voice.md`, backlog section).
Shipped (validated e2e with a real browser + fake mic against the
production gateway, `docs/sessions/2026-07-05-phase-4.2.1-voice-polish.md`):
STT-detected language now reaches TTS end to end (needed a server-side
ES/EN stopword guess in `stt/language.py` — Parakeet emits no language tag
and hint-less callers always got "es"); sentence-level streaming TTS with
an ordered playback queue (which exposed that kokoro-onnx's phonemizer is
not thread-safe under the new parallel synthesis — serialized with a lock);
`tool_call` WS event (ContextVar seam in `tools/activity.py`, dispatcher
notifies, gateway forwards) with a "Pensando…/Ejecutando <tool>…" indicator
in the PWA; mic-permission onboarding at app open (standalone only).
Still open: owner re-test from the iPhone, and the keyring-unlock script
(`scripts/setup-keyring-unlock.sh`, owner runs it with sudo). The "can't
open X in the browser" complaint is KI-28 (modality detection), tracked
separately.

### 4.2.2 — PWA language pin + PTT layout (S) — ✅ SHIPPED 2026-07-05
Owner feedback after using 4.2.1: auto language detection still mixes
languages (reply text vs TTS voice), and the bottom-left PTT button kept
triggering the iOS app-switch edge gesture. Shipped: header pill cycling
Auto/ES/EN (persisted) that pins the STT hint, the TTS voice **and** the
reply language (new `language` field on the WS `chat` message → persona
`REPLY_LANGUAGE_DIRECTIVES`); PTT is now a large round button centered
above the input row. TUI language toggle deferred (config-forced today).

### 4.2.3 — Browser action screenshots in the PWA (M) — ✅ SHIPPED 2026-07-06
Owner request: when Jarvis operates the browser from a mobile turn, attach a
screenshot of what Jarvis saw to the PWA chat for remote supervision.
Shipped: `screenshot_page` in the browser session layer (BrowserOS
`take_screenshot`/`screenshot` per dialect, JPEG q60, raw image block —
verified live against the MCP server); gateway tracks `browser_*` usage per
turn via the activity notifier and, **after `done`** (zero turn latency),
captures + pushes `{"type":"attachment","kind":"image","path":"/v1/media/…"}`;
blobs live only in an in-memory `MediaCache` (LRU 16, TTL 10 min, never on
disk — D4) served by `GET /v1/media/{id}` behind `require_device`; the PWA
renders an image bubble (client appends its own `?token=`). Never (re)launches
the browser just for a shot; failures are silent. Smoke live e2e: natural
phrase → browser_open → attachment → media 200 / anon 401.
**Fix 2026-07-06 (settle):** the first shots of Gmail caught only the top bar
— `done` fires when the model stops *speaking*, before an SPA streams its
async content in. BrowserOS has no load/idle signal and its `fullPage` capture
hangs the MCP call, so the background shot now waits a fixed beat
(`JARVIS_BROWSER_SHOT_SETTLE`, default 2s) before capturing; being post-`done`
this adds no turn latency. If a heavy page still lands mid-render, raise it.
**On-demand shot 2026-07-06:** the owner also wanted to *ask* for a picture
("mándame una foto de la pantalla"), but the shot was only ever automatic —
there was no tool the model could call, so it answered it couldn't. Added
`browser_screenshot` (sensitivity=safe): captures the current page and pushes
it through a new per-turn attachment channel (`tools/attachment.py`, a
ContextVar sink mirroring the activity/confirm seams) that the gateway maps to
the same `MediaCache` + `attachment` event. The auto post-`done` shot is
skipped when the tool already delivered one this turn (no duplicate). On
surfaces with no channel (CLI/TUI) the tool reports non-delivery instead of
failing. Live e2e: "mándame una foto" → browser_screenshot → attachment
mid-turn → media 200, and the automatic shot did not fire twice.
**Polish 2026-07-06 (owner feedback on the iPhone):** (1) the shot caught only
Gmail's top bar because the on-demand tool captured instantly, before the SPA
painted — the settle now lives in `screenshot_page` itself (default 1.5s,
`JARVIS_BROWSER_SHOT_SETTLE`), so both the tool and the auto path wait; the
duplicate settle in the gateway was removed. (2) `fullPage` was re-tested and
**confirmed dead** on this BrowserOS (returns metadata, no image block), so a
shot is bounded by the browser window — a half-screen tiled BrowserOS yields a
half-screen shot; documented, no backend lever to force a viewport size.
(3) The image bubble is now tap-to-expand: a full-screen lightbox with
pinch-zoom and an "Abrir / guardar" link (opens the media URL in a tab so iOS
long-press can save it). *Not re-validated e2e this session — repeated service
restarts left the local BrowserOS MCP flapping (503); `screenshot_page` with
settle verified directly (11.7 KB) and unit tests green.*

### 4.2.3a — Dedicated Hyprland workspace for BrowserOS (S) — ✅ SHIPPED 2026-07-07
Owner's fix for the half-screen-shot problem: BrowserOS opened on **whatever
Hyprland workspace was active**, so if the owner was tiling another app there,
BrowserOS got half the screen and the screenshot was half-width. Solved with a
**Hyprland window rule** (zero code in the repo — owner-owned config), plus two
supporting fixes that fell out of live testing on the iPhone PWA:

- **Window rule** (`~/.config/hypr/hyprland.conf`): pins BrowserOS to workspace
  10, full-screen, silent (no focus steal). Verified on a cold start → window
  opens at 1920×1080 on ws10 while the active workspace stays put.
  ```
  windowrule = match:class chromium-browser, workspace 10 silent
  windowrule = match:class chromium-browser, fullscreen on
  workspace = 10, monitor:DP-1
  ```
  **Gotcha (cost most of the session):** Hyprland **0.53+ reworked the
  windowrule syntax** (breaking). The old `windowrule = float, class:^(x)$`
  form — and `windowrulev2` — now error `invalid field … missing a value`. New
  form is `match:<field> <regex>` matchers (space-separated, **no comma between
  matchers**), a comma, then the rule. Matchers are **fullmatch**, so `class`
  works but a bare `BrowserOS` in `initialtitle` needs `.*BrowserOS.*`.
  **`match:initialtitle` is useless for workspace rules anyway**: the window
  title isn't set yet when Hyprland maps the window and evaluates the static
  rule, so it never fires — matched on `class` only (safe here: Chrome is
  `google-chrome`, Brave is `brave-browser`, no plain Chromium installed).
- **Keyboard access**: activated `bind = $mainMod, 0, workspace, 10` (was
  commented) so the owner can reach ws10 with `SUPER+0` to supervise — his
  binds only went to 9. This was the actual "I don't see BrowserOS" bug.
- **Keyring** (D11): BrowserOS (Chromium) hit the system
  gnome-keyring on launch and popped a local "unlock keyring" dialog nobody can
  answer from a phone; while locked it couldn't decrypt saved cookies, so the
  Gmail session was lost every launch. Fixed by launching with
  `--password-store=basic` (`_spawn_detached` in `browser/session.py`): no
  dialog, session persists. One-time cost: cookies encrypted under the old
  keyring key are dropped once (owner re-logs in).
- **PWA thumbnail**: wide desktop shots scaled to a short strip in the chat
  bubble and read as "header only"; the thumbnail now fills the bubble width
  with a min-height and frame (full-res, zoomable version still in the
  lightbox). `components/Chat.tsx`.

This does **not** fix the `fullPage` gap — it just guarantees a full-screen
window to shoot. Cross-ref [[project_browseros_dedicated_workspace]],
[[project_browseros_eval]], [[reference_browseros_launch]].

### 4.2.4 — PWA mic icon redesign (S) — ✅ SHIPPED 2026-07-06
Owner feedback (2026-07-05): the 🎙 emoji on the PTT button reads generic.
Shipped: inline thin-stroke SVG mic (capsule + cradle) standing on a solid
◆ base echoing the brand mark; idle in `var(--accent)`, recording turns the
button red with a soft ripple pulse + icon glow (CSS `ptt-ripple`). No emoji
fonts. Same asset can later serve the TUI/web orb family.

### 4.3 — Raspberry Pi node (M) — FUTURE (deferred 2026-07-05: no hardware)
`apps/raspberry-node/` Python client, mic + speaker + LEDs, wake word local, all reasoning at Hub.
Owner has no Raspberry Pi yet — parked until the hardware exists; do not schedule.

### 4.4 — USB-extender (L)
`apps/usb-extender/` Tauri app, portable. Capability-aware: forwards I/O by default, host PC tools opt-in per session.
Detail (owner's original idea, confirmed 2026-07-05): the stick carries the
client; all reasoning stays at the Hub. **Host-PC OS tools** (file_read/
file_write/app_launch/shell on *that* foreign PC) execute via a local
agent bundled in the Tauri app, exposed to the Hub as namespaced tools
(`host_*`), disabled by default and enabled per session with an explicit
on-device consent prompt. Security frame: the host PC is untrusted (D11)
— per-session scope, no persistence on the host, everything logged at the
Hub, and the Hub's confirm gates apply on top.

### 4.5 — "Jarvis-style" aesthetic web view (S/M, optional)
A standalone web view (no chat input by default) whose only job is to *look* like the Jarvis from the films: animated AI orb / arc-reactor visual, audio-reactive, ambient. Useful as a wall display, a second-monitor companion, a demo. **Not** the primary UX and not a replacement for the TUI or PWA. Can slide to Phase 7 if scope is tight.

**Phase 4 exit:** same Jarvis from 4 places.

---

## Phase 5 — Self-improvement

> **Why Router v2 lives here.** The original LLM-based classifier (`router/classifier.py`,
> the `Classifier` class) was a *generative chat model asked to emit JSON*. It failed in two
> ways now documented in the code: malformed JSON / wrong enums (→ tolerant parser + a `hard` +
> `personal-sensitive` safe-default band-aid) and phantom tool calls when Scout received tool
> schemas (→ the 3-way split in 3f). Both are symptoms of using a *generative* model for a
> *discriminative* task. 3b.3 pivoted to the keyword `RuleBasedClassifier` (active today: 0ms,
> 0 cost) which works but is brittle to paraphrase. Router v2 replaces the chat-LLM idea for
> good with a real lightweight **text classifier**, and — crucially — it belongs in Phase 5
> because it both *feeds* the self-improvement loop (its training data is the audit log; its
> "no capability for this" signal is a gap ticket) and is *improved by* it.

### 5.0 — Router v2: hybrid classifier + difficulty→model execution tiers (L)

> **Estado (2026-08-28): SHIPPED completo.** Sub-fase **(a)** detector semántico de intención-browser
> (2026-07-02, `router/browser_intent.py`); **(b)** clasificador semántico general
> **`router/semantic_classifier.py`** (`HybridClassifier` = rules fast-path autoritativo + kNN
> sim²-ponderado sobre `seeds/semantic_classifier_seed.jsonl`, **213 ejemplos** ES/EN) +
> **`execution_tiers` cableados en AMBOS paths CLI** (`run_opencode` vía `-m`, y el
> `CodingAgentTool` vía `ToolContext.extras` — 2026-08-28). Modelos re-benchmarkeados sobre los
> 33 del plan Go (2026-08-28, `scripts/sweep_go_models.py`): `tools_chain` → **qwen3.8-flash**
> (antes kimi-k2.6, ~5x más lento), `heavy` → **qwen3.8-max**. KI-28 (frases naturales) y la
> cobertura de dificultad resueltos; el audit (`rationale` con confianza kNN) alimenta el retrain
> de 5.1. OJO: Router v2 elige modelo/path; NO baja el TTFT ~2s del gateway de Go.

**Goal:** A fast, reliable request classifier (not a chat LLM) whose only job is to map input →
category, and a mapping from that category to a *concrete model fixed before execution* — applied
not just to the chat path (already done via the matrix) but to the **CLI-delegation paths**
(`run_opencode`, the coding-agent backends), which today ignore difficulty and use a default model.

**Deliverables:**
- **Hybrid classifier** in `router/`:
  - Keep `RuleBasedClassifier` as the zero-cost fast path for unambiguous cases.
  - New embedding-based classifier: reuse `SentenceTransformerEmbedder` (Phase 3e) to embed the
    input once (~<50ms CPU), then a small linear/kNN head over a labeled example set returns
    `difficulty` + a **confidence score**. Ambiguous / rule-misses fall through to it; low
    confidence falls back to the safe default. Degrades to rules-only when torch is absent
    (same `find_spec` pattern as the rest of the codebase — never a hard dep).
  - **No JSON parsing anywhere** — that was the old failure mode. The classifier returns a
    distribution over a fixed label set, not free text.
  - Seed dataset (213 labeled ES+EN examples) bootstrapped from `RuleBasedClassifier`
    outputs + real phrasings; stored in-package at `router/seeds/` (no PII).
- **Execution tiers** in `config/router.yaml` (config, not code):
  ```yaml
  execution_tiers:   # model names as of 2026-08 (OpenCode Go); re-benchmarked
    light:   {backend: opencode, model: minimax-m3}      # trivial/standard (fast chat)
    heavy:   {backend: opencode, model: qwen3.8-max}     # hard / deep reasoning
    premium: {backend: claude,   model: claude-sonnet-5} # explicit "do it well"
  ```
  Difficulty selects the tier; the resolved model is passed into `run_opencode` (as `-m`,
  `cli_agent.py`) AND into `CodingAgentTool` (injected via `ToolContext.extras` when the LLM
  omits `model` and the tier backend matches the requested CLI — 2026-08-28). The model is
  pinned **before** the task runs, as intended.
- Audit: log `(input, predicted difficulty, confidence, chosen tier+model, outcome)` so the
  classifier can be retrained from real usage — this is the data source for continuous improvement.

**Exit criteria:**
- A held-out test set of labeled prompts classifies at materially higher accuracy than the
  keyword rules alone (target set with the user when the dataset exists).
- A "hard" coding request demonstrably routes to the heavy/premium model and a trivial one to
  the light model, **both via the CLI path**, with the model fixed before execution.
- Classifier adds <50ms median latency on the Hub PC; falls back to rules cleanly with torch absent.
- No JSON-parse fallback path exists anymore.

**Depends on:** 3e (embedder), 3f (3-way routing it refines), 6.1 (structured logs help, soft).

### 5.1 — Failure / gap detector (M)
Watches structured logs for recurring errors and unmet capability requests. Issues an internal "improvement ticket" when patterns cross a threshold.

**Capability-gap source (router-driven):** one ticket source is the Router v2 (5.0) emitting a
"no dedicated tool for this" signal. When a request needs live/structured data that *should* be a
first-class API tool (time, weather, calendar, stocks, …) but Jarvis only has generic
opencode web-search, the router records the gap; recurring gaps cross the threshold and file a
ticket. This is the substrate for 5.5.

### 5.2 — Improvement agent (L)
Claude in agent mode, given a worktree of the repo, the ticket, and a sandbox. Produces a branch with a fix and a description.

### 5.3 — Validation sandbox (M)
Runs tests, lint, type-check, and a small smoke matrix. Only passes the PR if all green.

### 5.4 — PR flow + notification (S)
Opens the PR on GitHub, notifies the user (mobile push). User reviews and merges. **No auto-merge.**

### 5.5 — On-demand capability synthesis (L)

**Goal:** Close the loop the user described: when Jarvis is asked for something it has no dedicated
tool for and keeps falling back to generic web search, it proposes — via the normal PR flow — a new
first-class API tool, so next time the request is served by an exact, cheap, deterministic call
instead of scraping the web.

**Deliverables:**
- A **capability registry** the router consults before delegating: maps intent categories
  (time, weather, calendar, currency, news, …) → either an existing tool or `MISSING`.
- Wiring: a `MISSING` hit on a recurring intent files a 5.1 ticket scoped as "add an API tool for X".
- The 5.2 agent works against a tool-authoring template (the `Tool` ABC + sensitivity class +
  tests + registration), so generated tools fit the dispatcher contract.
- The new tool ships only through 5.3 validation + 5.4 PR review. **No auto-merge, no silent
  capability growth** — every new power Jarvis grants itself is a human-approved PR (ADR / rule 5).

**Exit criteria:** Demo — ask for a capability Jarvis lacks a dedicated tool for (e.g. a specific
public API), observe a gap ticket, the agent's branch adding the tool with passing tests, and a PR
the user can review and merge. After merge, the same request uses the new tool, not web search.

**Depends on:** 5.0 (capability signal), 5.1, 5.2, 5.3, 5.4. Conceptually also 3d (the productivity
API tools are the prototype shape a synthesized tool imitates).

**Phase 5 exit:** Jarvis files PRs against itself — fixes *and* new capabilities — the user reviews them.

---

## Phase 6 — Hardening (24/7 readiness)

### 6.1 — Observability (M)
Structured JSON logs to journald, Prometheus metrics endpoint, a tiny Grafana-or-equivalent dashboard.

### 6.2 — Backups (S)
Nightly encrypted backup of memory + config to a user-chosen target. Restore script.

### 6.3 — Security audit + red team (L)
Targeted prompt-injection attempts across every input channel (email, web, file, voice, third-party speech). Fix what breaks.

### 6.4 — Reliability (M)
Watchdog timeouts in systemd, graceful degradation when cloud is unreachable, log rotation, OOM strategy.

**Phase 6 exit:** the system can survive a week unattended.

### 6.5 — Multi-OS support & distribution (L) — IN PROGRESS (owner goal 2026-07-05: anyone can run Jarvis on Windows/Linux/macOS)

> **Estado (2026-08-11):** the portability goal was **achieved early and became the
> owner's live setup**: the hub moved from the Arch box to the owner's **MacBook
> (M4 Pro, 24 GB)** — ADR 0002 updated, all 3 apps (core/tui/host-client) pass
> **1151 tests** on macOS arm64, backend runs 24/7-at-login via a **launchd
> LaunchAgent** (`scripts/install-macos.sh`, ADR 0008), and BrowserOS runs local
> with macOS `.app` bundle support in the browser session layer
> (`_BIN_CANDIDATES` + `_resolve_bundle`). The Arch desktop is demoted to a spare
> node. Windows remains unsupported (no work done).

**Remaining deliverables** (integration layer is what's still OS-bound):
- **OS adapter layer** (partially done → macOS shipped; rest pending):
  - service/autostart: systemd ✅ → **launchd ✅ (2026-08-11)** / Windows service ⬜
  - browser launch: AppImage ✅ → **macOS `.app` bundle ✅ (2026-08-11)** / Windows install ⬜
  - secret storage: gnome-keyring ✅ → Keychain ⬜ / Credential Manager ⬜
  - audio device discovery: PulseAudio/PipeWire ✅ → **CoreAudio ✅ (sounddevice,
    validated live)** / Windows WASAPI ⬜
  - `app_launch` `_MAC_OVERRIDES` (open + URL schemes) ✅ **(2026-08-22: 15 aliases, `open` + `x-apple.systempreferences:` + tests)** / `find_monitor_device` BlackHole ✅ (code + tests; requiere `brew install blackhole-2ch` para uso real)
  - bash scripts → cross-platform (Python or `just`) ⬜
- **Packaging/installer**: one-command install of the hub (uv-based bootstrap
  or container), signed client builds via Tauri. ⬜
- **CI matrix** (linux/macos/windows) so portability regressions surface. ⬜
- **Per-OS setup docs** replacing the Arch-specific ones. ⬜

**Linked TO DO — dedicated 24/7 server (owner decision 2026-08-11):** the owner
has a functional VPS he wants to repurpose as a **remote 24/7 Jarvis server**
(hub: core + memoria + gateway; Mac/móvil as nodes via Tailscale, D7/4.1).
NOT started — gate: Mac local hub tuned + VPS joined to the tailnet. Tracked
in PROGRESS.md as TO DO; revisit once Phase 6 hardening lands (the VPS is the
natural first "dedicated server" from ADR 0008).

Fits after hardening: same MIT/open-source vision as D10.

---

## Phase 7 — Personalization & polish

Open-ended; refined when we get there. Sketch:

- Proactive briefings (morning summary, schedule).
- Preference learning (the user's typical workflows).
- Multi-profile (if shared with family / friend).
- Voice cloning for a custom persona voice — **decided 2026-06-30 (KI-34 pivot): XTTS-v2,
  cross-lingual, from a sample the user will provide**; becomes Jarvis's final voice for EN
  and (when resumed) ES. Until then: Kokoro bm_daniel.
- Public docs and `CONTRIBUTING.md` for external forks.

---

## How to use this roadmap

1. Always work the lowest unfinished sub-phase unless the user says otherwise.
2. Before starting a sub-phase, re-read its **Deliverables** + **Exit criteria** with the user, and confirm scope.
3. After finishing, write the handoff (`docs/sessions/YYYY-MM-DD-<slug>.md`), update `docs/sessions/latest.md`, commit, then close the session.
4. If a sub-phase blows past its size estimate, **stop and split it**, don't grind through. The estimate is part of the contract.
5. New requirements that don't fit anywhere → propose a new sub-phase or a roadmap edit; don't sneak it in.
