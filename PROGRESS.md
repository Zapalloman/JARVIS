# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
**MacBook M4 Pro = hub principal de Jarvis** (decisión del dueño 2026-08-11;
el PC Arch queda como nodo de repuesto). El Mac corre core (879 tests) +
host-client 167 + tui, BrowserOS local (.app), launchd, **I/O macOS cerrada
(2026-08-22)** y **voz local completa (2026-08-22)**: Parakeet-TDT INT8 +
Kokoro bm_daniel + Silero VAD + Smart Turn v3, todos validados live (loopback
Kokoro→Parakeet "Hello, this is Jarvis..." transcribe exacto). En TO DO:
ST-25 live BrowserOS + Router v2 + VPS 24/7 (roadmap §6.5). Handoff:
`docs/sessions/2026-08-22-voice-local.md` (= `latest.md`).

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

## Next (por orden)
1. **Smoke ST-25 en vivo en el Mac** (BrowserOS .dmg arm64): descargar
   `BrowserOS.dmg` (arm64 v0.46, ver `docs/sessions/2026-08-11-mac-as-hub.md:88`),
   mover a `/Applications`, activar MCP en `chrome://browseros/mcp`,
   y correr smoke "muéstrame el correo" con screenshot a PWA — ahora con
   voz local ya operativa (ST-26 desbloqueado).
2. **5.0 Router v2** (KI-28) — puro Python, ya portable, sgte fase grande.
   Clasificador semántico general sembrado con peticiones reales. Es el
   cuello para cerrar KI-28 sin parches keyword.
3. **TO DO — Servidor 24/7 dedicado con la VPS del dueño** (futuro): hub remoto
   corriendo core+memoria+gateway 24/7 con la VPS; los Mac/móvil quedan como
   nodos via Tailscale (D7/4.1). NO iniciar hasta que el Mac como hub local
   esté afinado y la VPS esté conectada al tailnet. Ver roadmap §6.5 + ADR 0008
   ("dedicated server" mencionado como evolución natural).
4. **Ambient loopback real en Mac (opcional, requiere BlackHole):**
   `brew install blackhole-2ch` + crear Multi-Output Device + Aggregate Device
   en Audio MIDI Setup (ver `audio_capture.py:1`). Solo para meeting con audio
   del sistema; voz normal ya funciona en mic-only.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `docs/sessions/2026-08-22-voice-local.md` | handoff voz local (Parakeet+Kokoro+VAD+turn) |
| `docs/sessions/2026-08-22-io-mac.md` | handoff I/O macOS (BlackHole + app_launch) |
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | `_BIN_CANDIDATES` + `_resolve_bundle` (macOS) |
| `data/stt_models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/` | Parakeet INT8 643M (encoder/decoder/joiner + test_wavs) |
| `data/tts_models/kokoro/` | Kokoro 310M + voices 27M (bm_daniel/em_alex) |
| `data/vad_models/silero/silero_vad.onnx` | Silero VAD 2.2M |
| `data/turn_models/smart-turn/smart-turn-v3.2-cpu.onnx` | Smart Turn 8.3M |
| `.env` (gitignored, Mac) | `JARVIS_STT_BACKEND=parakeet`, `JARVIS_STT_LANGUAGE=en`, `JARVIS_TIMEZONE=America/Santiago` |

## How to resume
```bash
cd /Users/javier/JARVIS && cat docs/sessions/latest.md   # handoff completo
# El backend YA corre via launchd (healthz http://127.0.0.1:8765) con voz local
brew services start ollama                                # LLM local (si no está)
cd apps/tui && uv run jarvis-tui                          # UI (voz Parakeet+Kokoro lista)
# Tests: core 879 · host 167 ✓ en macOS arm64 (parakeet 2 passed, kokoro 8, vad+turn 15)
# Siguiente: ST-25 BrowserOS.dmg live → 5.0 Router v2 → TO DO VPS 24/7.
```

---
Last updated: 2026-08-22 (voz local: Parakeet 643M + Kokoro 337M + VAD 2M + turn 8M; loopback Kokoro→Parakeet "Hello, this is Jarvis..." exacto; ST-26 desbloqueado).
