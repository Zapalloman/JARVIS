# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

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

## Next (por orden)
1. **ST-26b Browser relanzar (KI-45):** con BrowserOS abierto y usado, cerrarlo
   a mano sin reiniciar core y repetir "muéstrame mi correo" → debe relanzar y
   responder (log `[browser] MCP transport dead ... reconnecting`). ST-25
   (browser por voz) ✅ 2026-08-28; ST-26 mic real ✅ 2026-08-28.
2. **Coding-agent tier wiring (follow-up 5.0):** `CodingAgentTool` sigue usando
   `args.model` (LLM-chosen); inyectar el `execution_tiers` por difficulty
   requiere pasar `classification` al `_execute_tool_call` del tool loop.
3. **Smoke live "abre mi penúltimo correo" con qwen3.8-flash** (1 min, dueño):
   validar el flujo multi-paso end-to-end con el nuevo tools_chain (log
   `tool-loop round N → provider=opencode-tools`) y medir antes/después.
4. **TO DO — Servidor 24/7 dedicado con la VPS del dueño** (futuro): hub remoto
   corriendo core+memoria+gateway 24/7 con la VPS; los Mac/móvil quedan como
   nodos via Tailscale (D7/4.1). NO iniciar hasta que el Mac como hub local
   esté afinado y la VPS esté conectada al tailnet. Ver roadmap §6.5 + ADR 0008
   ("dedicated server" mencionado como evolución natural).
5. **Ambient loopback real en Mac (opcional, requiere BlackHole):**
   `brew install blackhole-2ch` + crear Multi-Output Device + Aggregate Device
   en Audio MIDI Setup (ver `audio_capture.py:1`). Solo para meeting con audio
   del sistema; voz normal ya funciona en mic-only.

## Done (sesión 2026-08-28 — Router v2 5.0 + voice strip + Google browser-only)
- **Router v2 5.0 SHIPPED:** `router/semantic_classifier.py` —
  `SemanticClassifier` kNN (all-MiniLM-L6-v2, votación sim² ponderada,
  confianza por eje: difficulty 0.50 / flags 0.55) + `HybridClassifier`
  (rules fast-path autoritativo; solo bucket rule-miss → kNN; build embedder en
  background, KI-31; degrada a rules sin sentence_transformers). Seed
  `router/seeds/semantic_classifier_seed.jsonl` 144 ejemplos ES/EN sin PII.
  `config/router.yaml` `classifier.provider: hybrid` + `execution_tiers`
  (light:minimax-m3 / heavy:kimi-k2.6 / premium:claude-sonnet-5) cableado en
  `run_opencode` (pineado `-m` antes de ejecutar; env JARVIS_OPENCODE_MODEL
  gana). `RequestClassifier` Protocol en `classifier.py`. Wiring en CLI/gateway/
  TUI. Tests: core **902** (router 208, semantic 12 nuevos, cli_agent 59,
  orchestrator 44).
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
Last updated: 2026-08-28 (Router v2 5.0 + tool-loop swap: re-benchmark 33 modelos Go → qwen3.8-flash tools / qwen3.8-max heavy, smoke 12.1s; ST-25/ST-26 ✅. Next: smoke penúltimo correo con qwen + coding-agent tier).
