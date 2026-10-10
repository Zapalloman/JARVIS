# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Active handoff — 2026-10-10

The owner is moving to a new chat. Read the [complete handoff](docs/sessions/2026-10-10-jarvis-improvement-handoff.md)
first: it consolidates the recovery work, implementation history, remaining work and
the full patch for 15 currently uncommitted code/test/script files. The new browser
selection and OpenCode session-header work is **not yet committed or deployed**.
Historical final suites passed 1,330 tests; the configured cloud model passed 16/16
synthetic browser turns after its header fix. October checks confirm Ruff/diff clean,
but six new test typing errors remain (full core mypy: 55 errors / 20 files).
The negative-case evaluator also needs tightening before this slice is closed.
Temporary September reports are gone; the handoff distinguishes recorded historical
results from fresh checks. Real-account/voice validation still gates durable autonomy.

## Previous delivery — browser evidence and evaluation, 2026-09-21

Compound open/read and latest-item navigation have stronger postconditions; search
requires exact URL parameters and expected origin. Upstream BrowserOS truncation is
recognized. Initial explicit URLs and grounded open/read follow-ups avoid unnecessary
model planning. Real BrowserOS: 24/24 scripted cases and 4/4 grounded follow-ups pass.
The full local `qwen2.5:3b` diagnostic still fails (0/6 final turns); model-driven
selection, real-account voice evaluation and durable autonomy remain pending.

- [Behavior and evaluation limits](docs/browser-tasks.md)
- [Jev routing research and proposed shadow pilot](docs/research/2026-09-21-jev-routing.md)
- [Session handoff](docs/sessions/2026-09-21-browser-evaluation-and-jev.md)

## Previous delivery — browser task contract, 2026-09-15

Delivery 2's first slice implements contextual ES/EN intent, selected references,
conversation-owned tabs, fresh revision checks, effect confirmations and bounded
execution with observed completion checks. The real BrowserOS localhost workflow
passes; Gmail/YouTube with a real model and voice still need representative evaluation.
Running Jarvis processes need a reload. Durable task state remains subsequent work.

- [Browser behavior, evidence and limits](docs/browser-tasks.md)
- [Session handoff](docs/sessions/2026-09-15-browser-task-contract.md)

## Previous delivery — semantic history, 2026-09-14

Delivery 1B/1C now retrieves relevant ES/EN conversation excerpts automatically in
chat and streaming. A pinned local semantic model replaces hash recall at runtime;
SQL remains authoritative, with validated encrypted backup, versioned Lance schema,
resumable receipts, bounded retrieval and configuration rollback. The local database
has 103 eligible turns indexed; running Jarvis processes still need a restart.

- [Behavior, migration, evaluation and limits](docs/memory-history.md)
- [Session handoff](docs/sessions/2026-09-14-semantic-history.md)

The browser contract now follows this slice; measured real-account task completion,
persistent task state, unified clients and continuous operation remain pending.

## Previous delivery — preferences, 2026-09-14

The owner approved implementation after the audit and asked to continue. The first
memory slice is now implemented: explicit encrypted preferences, automatic read on
chat/streaming turns, correction, inspection, forgetting and session scope. Shared
memory/classifier factories cover CLI, gateway, TUI and host. Actual LLM execution
now enforces full-context policy/redaction/fallback, including tools and overrides.
The host understands `hybrid`; TUI pilot tests are isolated from real ML startup.
`browser_fill` now returns the fresh snapshot and participates in stale-view pruning.

- [Usage, storage contract, validation and limits](docs/memory-preferences.md)
- [Implementation handoff](docs/sessions/2026-09-14-preferences-and-execution.md)
- [Recovery plan and remaining deliveries](docs/reviews/2026-09-05-recovery-plan.md)

Validation includes all three Python test suites and a real local Ollama smoke with
synthetic preferences in temporary encrypted storage. Existing type/lint debt is
tracked separately. Semantic history reindexing was completed by the next delivery
above; contextual browser execution and full distributed autonomy remain open. The running installed service was not restarted.

The audit below records the **pre-implementation baseline**, not the current feature state.

## Current review — 2026-09-05

System-wide documentation/code audit completed against `36cddc5`. The owner reports slow
BrowserOS actions, misunderstood requests, ineffective memory and excessive manual steering.
**First functional priority chosen by the owner: remember preferences and automatically use
known context.** The previous VPS-first order is now a historical plan, pending stabilization.

- [Audit and verified findings](docs/reviews/2026-09-05-audit.md)
- [Proposed recovery plan](docs/reviews/2026-09-05-recovery-plan.md)
- [Regenerable project index](docs/project-index.md)
- [Synthetic reproductions](docs/reviews/2026-09-05-probes.json)
- [Session handoff](docs/sessions/2026-09-05-project-audit.md)

Confirmed: conversation memory uses `StubEmbedder`; structured preferences are not wired;
main orchestration bypasses redaction/fallback; strict-local action routing can choose cloud;
host-client fails to resolve `hybrid`; `browser_fill` drops the promised fresh snapshot.
No application behavior, live data, deployment or provider settings were changed by the audit.

Validation: core 912 passed / 5 skipped; host 167 passed; full TUI timed out at 180 seconds,
88 tests passed with the two pilot suites excluded. Ruff: core 14 findings, host/TUI clean.
Mypy: core 49 errors, host 10, TUI 29. PWA build not run (dependencies absent).

Next proposed implementation: shared runtime/policy prerequisites, then persistent preferences
automatically retrieved across sessions. Semantic memory migration must be versioned and
recoverable from encrypted SQL history. Details and acceptance criteria are in the recovery plan.

The following operational notes preserve the previous August snapshot; use the audit and new
handoff to distinguish historical smoke results from current verified behavior.

## Current phase / status
**MacBook M4 Pro = hub principal de Jarvis** (decisión del dueño 2026-08-11;
el PC Arch queda como nodo de repuesto). El Mac corre core (902 tests) +
host-client 167 + tui, BrowserOS local (.app 0.47.18), launchd, **I/O macOS
cerrada (2026-08-22)**, **voz local completa (2026-08-22)**: Parakeet-TDT INT8 +
Kokoro bm_daniel + Silero VAD + Smart Turn v3 (loopback Kokoro→Parakeet
exacto), y **BrowserOS ST-25 funcional (2026-08-22)**: MCP new dialect en
`:9000`, `session.py` dialect auto-detect, `OllamaProvider` tool-calling local,
screenshot 36 kB OK. Google API tools **desregistradas (2026-08-28)**: todo
personal-account va por BrowserOS (browser-first), persona asume Gmail para
"mi correo". **ST-25 Browser por voz ✅ (2026-08-28)**: "muéstrame mi correo"
con BrowserOS cerrado → auto-lanza, abre Gmail inbox y abre un mensaje dentro
(+~1-2s en el mensaje = tool-loop kimi). **ST-26 voz local mic real ✅ (2026-08-28)**:
Parakeet `es` + Kokoro `em_alex` end-to-end sin cloud. **Tool-loop model swap
(2026-08-28)**: re-benchmark de los 33 modelos de OpenCode Go → `tools_chain`
ahora `qwen3.8-flash` (opencode-tools) + `kimi-k2.7-code` + `glm-5.3-flash`,
`heavy` tier = `qwen3.8-max` (antes kimi-k2.6, ~5x más lento). Smoke live:
"muéstrame mi correo" 12.1s. **Router v2 5.0 SHIPPED (2026-08-28)**:
clasificador híbrido
(rules fast-path + kNN semántico sobre seed 144 ejemplos, `classifier.provider:
hybrid` en router.yaml) + `execution_tiers` (light:minimax-m3 / heavy:kimi-k2.6)
pineado en `run_opencode`. En TO DO: ST-26 mic real (2 min) + ST-26b relanzar
BrowserOS (KI-45) + coding-agent tier wiring + VPS 24/7 (roadmap §6.5). Handoff:
`docs/sessions/2026-08-28-router-v2.md` (= `latest.md`).

## Done (sesión 2026-08-11, 14ª-2 — Mac como hub + portabilidad macOS)
- **PORTABILIDAD VALIDADA en macOS arm64:** los 3 apps sincronizan y pasan —
  core 869, host-client 164, tui 111 = **1144 tests verdes**; backend `/healthz`
  200; TUI arranca y conecta al backend local; sounddevice enumera CoreAudio.
- **Mac = hub principal** (decisión dueño): ADR 0002 actualizado (M4 Pro 24GB
  unificados reemplaza la GTX 1650S 4GB — el límite de VRAM desaparece; techo
  local sube a 7B–14B Q4); ADR 0008 actualizado (launchd + systemd).
- **BrowserOS en macOS:** `_BIN_CANDIDATES` aprendió bundles `.app`
  (`/Applications/BrowserOS.app`, `~/Applications/BrowserOS.app`) + resolución
  del binario interno (`.app/Contents/MacOS/*`, `_resolve_bundle`) tanto por
  path candidato como por env `JARVIS_BROWSEROS_BIN`. 4 tests nuevos (77 verdes).
  ST-25 deja de estar bloqueado en Mac: hay build arm64 del .dmg oficial.
- **Autostart macOS:** `scripts/install-macos.sh` genera
  `~/Library/LaunchAgents/com.jarvis.core.plist` (plistlib, sin escaping manual)
  con RunAtLoad + KeepAlive{SuccessfulExit=false} + Aqua session + logs en
  `~/Library/Logs/jarvis-core.{out,err}.log`. **Instalado y RUNNING:** healthz
  200 vía launchd (pid activo, arranca en login).
- **Infra en el Mac:** ffmpeg 9.0, ollama (service de login) + qwen2.5:3b,
  `.env` de desarrollo gitignored.

## Done (sesión 2026-08-22, I/O macOS — app_launch + ambient BlackHole)
- **AmbientCapture en macOS:** `find_monitor_device()` ahora detecta
  `BlackHole 2ch / Soundflower / Loopback` además de `monitor` (Linux).
  `_LOOPBACK_KEYWORDS` + docstring cross-platform actualizado.
  Warning guía instalación: `brew install blackhole-2ch` + Multi-Output Device
  en Audio MIDI Setup. 3 tests nuevos (BlackHole, Soundflower/Loopback,
  output-only ignorado) — host-client 164→167.
- **AppLaunchTool macOS pulido:** `_MAC_OVERRIDES` ampliado de 6→15 aliases:
  `finder`, `calendar`, `mail`, `preview`, `activity-monitor`,
  `settings/system-settings/preferences/system-preferences` vía URL scheme
  `x-apple.systempreferences:` (compatible Ventura y anterior). Comandos
  usan `open` (no `xdg-open`). 3 tests nuevos (presencia, usa `open`,
  ejecución mock) — core 869→879 (879 passed, 7 skipped en darwin).
- **Validado:** `ruff` + `mypy --strict` limpios en ambos módulos; core 879
   passed / host-client 167 passed / tui subset 49 passed (pilot tests
   `test_confirm_gate`/`test_app_smoke` cuelgan en teardown pero pasan —
   preexistente, no regresión de este cambio).

## Done (sesión 2026-08-22, voz local — Parakeet + Kokoro + VAD + turn)
- **Dependencias de voz instaladas:** `apps/core` `uv sync --extra dev --extra voice`
  trae `sherpa-onnx 1.13.3 + sherpa-onnx-core + kokoro-onnx 0.5.0 + onnxruntime 1.25.1
  + piper-tts` (host-client y tui ya traían sherpa/kokoro en deps principales,
  solo se re-sincronizaron). Verificado `import sherpa_onnx` en 3 venvs.
- **Modelos descargados (gitignored, ~1 GB):**
  `data/stt_models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/` (encoder 622M
  INT8 + decoder 11M + joiner 6M + tokens.txt + test_wavs 4 wavs),
  `data/tts_models/kokoro/kokoro-v1.0.onnx` (310M) + `voices-v1.0.bin` (27M),
  `data/vad_models/silero/silero_vad.onnx` (2.2M),
  `data/turn_models/smart-turn/smart-turn-v3.2-cpu.onnx` (8.3M).
- **Validación STT Parakeet:** `tests/test_stt_parakeet_integration.py` pasa 2/2
  (antes skip) — `en.wav` → "Ask not what your country..." (en), `es.wav` → "No
  preguntes qué puede hacer tu país..." (es). `host-client` `test_vad.py` 9 +
  `test_turn.py` 6 pasan con mocks; carga real: `SileroVAD` silence p=0.012,
  `SmartTurn` load ok. `test_kokoro_tts.py` 8 + `test_stt_parakeet.py` 16 pasan.
- **Validación TTS Kokoro:** `KokoroTTSEngine` (`bm_daniel` en, `em_alex` es)
  sintetiza `88108` bytes (en) y `62508` (es) — WAV 24 kHz mono válido.
- **Loopback voz sin mic (ST-26 sintético):** Kokoro "Hello, this is Jarvis
  testing the voice loop." (130 kB WAV) → Parakeet transcribe exacto
  "Hello, this is Jarvis testing the voice loop." — prueba que STT y TTS
  comparten 16 kHz y core puede encadenarlos sin red.
- **.env y servicio:** `.env` añadido `JARVIS_STT_BACKEND=parakeet`,
  `JARVIS_STT_LANGUAGE=en`, `JARVIS_TIMEZONE=America/Santiago` + Kokoro voces;
  `Settings.stt_backend` lee `parakeet`, `make_stt_engine()` devuelve
  `ParakeetSTTEngine(is_available=True)`; launchd reiniciado (pid 94213,
  `/healthz` 200, `Loading weights: 103/103` en logs sin error).

## Done (sesión 2026-08-22, ST-25 BrowserOS en Mac — instalación + dialect + Ollama)
- **BrowserOS 0.47.18 arm64 instalado:** `brew install --cask browseros` →
  `/Applications/BrowserOS.app` (148.0.7966.97, `Contents/MacOS/BrowserOS` 86K),
  MCP en `*:9000` (`curl /mcp` 200 `{"status":"ok"...}`, `lsof *:9000` LISTEN,
  `*:9200` browseros_server). `_BIN_CANDIDATES` + `_resolve_bundle` ya existían
  (2026-08-11); verificado `_find_browseros_bin()` → `Contents/MacOS/BrowserOS`.
- **MCP new dialect validado y bug corregido:** BrowserOS 0.47.18 expone
  `tabs/snapshot/act/navigate/screenshot/read` (new) no `list_pages` (old).
  `session.py:120` añadido `_ensure_dialect()` que hace `await get_session()` si
  `_dialect is None` antes de elegir nombre de tool — aplicado a 7 funciones
  (`_list_pages_text`, `nav_page`, `open_new_tab`, `snapshot_page`, `click_ref`,
  `fill_ref`, `screenshot_page`, `read_page`). Previamente primera op fallaba
  `MCP -32602: Tool list_pages not found`. 70 browser tests verdes, `ruff/mypy`
  limpios; `lsof` + `snapshot` 346 chars `[ref=e1]` + `read` markdown + `screenshot`
  36 kB JPEG (q60) todo OK vía `ToolDispatcher` (`browser_open` reusa tab same-host).
- **Ollama tool-calling local habilitado:** `ollama_provider.py:50` antes
  `del tools` ahora serializa `messages` con `_serialize_ollama_message`,
  pasa `tools` a `/api/chat` y parsea `tool_calls` → `ChatResponse`
  (`ToolCallRequest`). `qwen2.5:3b` directo → `browser_open {"url":"https://example.com"}`
  estructurado; `qwen3-coder:30b` vía `Orchestrator` + `test_router.yaml`
  (solo `ollama-local`) maneja `abre https://example.com en el navegador` →
  `browser_open` → snapshot page 3. `5 ollama` tests siguen verdes.
- **Smokes:** `browser_open https://example.com` reusa tab 3 + snapshot inline;
  `https://mail.google.com` abre pero devuelve landing FAQ de Gmail (no inbox) —
  BrowserOS recién instalado sin sesión de Gmail (requiere login una vez).
  `BrowserIntentDetector` (`all-MiniLM-L6-v2`): `muéstrame el correo` 0.745
  `is_browser=True` → `select_modality` = `supervised_browser` (con semántica).
  `ollama serve` vía `brew services` (0.32.14, Metal M4 Pro 17.8 GiB, 6 modelos).
- **Commits:** `f4de2b6` fix browser + feat ollama, `3849c4a` handoff
  `docs/sessions/2026-08-22-browseros-st25-mac.md`.

## Next (por orden — ver plan completo en `docs/plan-24-7-distributed.md`)
**Objetivo (decisión dueño 2026-08-28, "Opción B"):** Jarvis 24/7 con cerebro en la VPS y
herramientas ejecutándose en el dispositivo que tiene la capacidad (D7/4.4 generalizado).
1. **Fase 0 — Tailscale en el Mac hub** (desbloquea móvil YA): `brew install --cask tailscale` →
   login SSO → `JARVIS_HOST=<ip tailnet>` en `.env` → reiniciar gateway → re-test PWA iPhone (ST-21/22).
2. **Fase 1 — VPS como cerebro 24/7:** unir VPS al tailnet, instalar core (uv + voice extra + .env),
   migrar memoria, systemd, STT/TTS en VPS.
3. **Fase 2 — Ejecución distribuida (LA GRANDE):** registro de capacidades + RPC de tools +
   agente-nodo + consentimiento; arrancar por browser/screen.
4. **Fase 3 — Clientes thin:** TUI/host-client modo remoto por WS.
5. **Fase 4 — Hardening:** backups cifrados, observabilidad, watchdog (Phase 6).
6. **Ambient loopback (opcional, BlackHole)** — no bloquea nada.

## Done (sesión 2026-08-28 — Router v2 5.0 + voice strip + Google browser-only)
- **Router v2 5.0 SHIPPED:** `router/semantic_classifier.py` —
  `SemanticClassifier` kNN (all-MiniLM-L6-v2, votación sim² ponderada,
  confianza por eje: difficulty 0.50 / flags 0.55) + `HybridClassifier`
  (rules fast-path autoritativo; solo bucket rule-miss → kNN; build embedder en
  background, KI-31; degrada a rules sin sentence_transformers). Seed
  `router/seeds/semantic_classifier_seed.jsonl` **213 ejemplos** (ampliado
  144→213, 2026-08-28: follow-ups browser + realtime + hard; 22/22 held-out).
  `config/router.yaml` `classifier.provider: hybrid` + `execution_tiers`
  (light:minimax-m3 / heavy:qwen3.8-max) cableado en `run_opencode` (pineado
  `-m` antes de ejecutar; env JARVIS_OPENCODE_MODEL gana). `RequestClassifier`
  Protocol en `classifier.py`. Wiring en CLI/gateway/TUI. Tests: core **902**
  (router 208, semantic 12 nuevos, cli_agent 59, orchestrator 44).
- **Coding-agent tier wiring (5.0 follow-up):** `CodingAgentTool` pinnea el
  modelo del `execution_tiers` por difficulty (vía `ToolContext.extras` inyectado
  por el orchestrator en `_run_tool_loop`) cuando el LLM omite `model` y el
  backend coincide; `args.model` explícito sigue ganando. Un turno hard con
  opencode usa `qwen3.8-max` en vez del default de opencode. `690b01d`.
- **Voice strip ` thinking`:** minimax-m3 (OpenCode Go) emite ` thinking...response`
  en `content` → `_strip_thinking` en providers (openai_compatible + ollama,
  chat + stream) y safety-net en orchestrator; persona blindada (nunca dice
  MiniMax/DeepSeek; "mi correo" → Gmail por defecto).
- **Google API tools desregistradas (browser-only):** `gmail_*`/`calendar_*`/
  `drive_*` fuera de CLI/TUI dispatcher (`cli.py:176`, `tui/app.py:658`);
  modality cues + persona dirigen todo personal-account a BrowserOS.
- **Commits:** `72fc90f` feat router v2 + voice strip + google browser-only.
  Handoff `docs/sessions/2026-08-28-router-v2.md` (= `latest.md`).

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `docs/sessions/2026-08-28-router-v2.md` | handoff Router v2 (hybrid classifier + execution tiers) |
| `docs/sessions/2026-08-22-browseros-st25-mac.md` | handoff ST-25 BrowserOS Mac |
| `docs/sessions/2026-08-22-voice-local.md` | handoff voz local (Parakeet+Kokoro+VAD+turn) |
| `apps/core/src/jarvis_core/router/semantic_classifier.py` | `HybridClassifier` + `SemanticClassifier` (kNN sim², thresholds) |
| `apps/core/src/jarvis_core/router/seeds/semantic_classifier_seed.jsonl` | seed 144 ejemplos difficulty/flags |
| `apps/core/src/jarvis_core/router/policy.py` | `ExecutionTier` + `execution_tier_for` + `RoutingMatrix.execution_tiers` |
| `apps/core/src/jarvis_core/tools/cli_agent.py` | `run_opencode(..., model=)` tier pineado `-m` |
| `config/router.yaml` | `classifier.provider: hybrid` + `execution_tiers` (light:minimax-m3 / heavy:qwen3.8-max) |
| `config/providers.yaml` | `opencode-tools`=qwen3.8-flash, kimi-k2.7-code, glm-5.3-flash, qwen3.8-max |
| `apps/core/scripts/sweep_go_models.py` | barrido 1-ronda de los 33 modelos de Go (tool_call + latencia) |
| `apps/core/scripts/bench_tool_models.py` | deep-harness 5 rondas de tool-loop browser (synthetic) |
| `docs/plan-24-7-distributed.md` | plan multi-fase: VPS 24/7 + ejecución distribuida (Opción B) |
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | `_BIN_CANDIDATES` + `_resolve_bundle` + `_ensure_dialect` |
| `/Applications/BrowserOS.app` | BrowserOS 0.47.18 arm64 + MCP `:9000` new dialect |
| `data/` (gitignored) | Parakeet 643M + Kokoro 310M + VAD 2M + Turn 8M |
| `.env` (gitignored, Mac) | voz local (`parakeet`/`es`/`em_alex`) + `OPENCODE_API_KEY` |

## How to resume
```bash
cd /Users/javier/JARVIS && cat docs/sessions/latest.md   # handoff Router v2
# El backend YA corre via launchd (healthz http://127.0.0.1:8765) con hybrid classifier
brew services list | grep ollama                          # started
curl -s http://127.0.0.1:9000/mcp | head                   # BrowserOS new dialect
curl -s http://127.0.0.1:8765/healthz                       # {"status":"ok"}
# Tests: core 902 · host 167 ✓ (router 208, semantic 12, browser 70, llm 15)
# Siguiente: ST-25 Gmail login (1 min) → ST-26 mic (2 min) → coding-agent tier → VPS.
# TUI: cd apps/tui && uv run jarvis-tui   # voz Parakeet es + Kokoro em_alex, hybrid router
# Smoke classifier: uv run --project apps/core pytest apps/core/tests/router/test_semantic_classifier.py -v
```

---
Last updated: 2026-08-28 (Router v2 5.0 + tool-loop swap qwen3.8-flash + seed 213 ejemplos + coding-agent tier wiring; ST-25/ST-26/ST-26b ✅. Next: VPS 24/7 dedicado).
