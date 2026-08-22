# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
**MacBook M4 Pro = hub principal de Jarvis** (decisión del dueño 2026-08-11;
el PC Arch queda como nodo de repuesto). El Mac corre core (879 tests, +10
por nueva cobertura I/O), host-client 167, BrowserOS local (.app bundle), autostart
vía launchd, e **I/O macOS cerrada en código** (app_launch expandido + BlackHole
detectado para ambient — ver handoff 2026-08-22). En TO DO: voz local + ST-25 live
+ Router v2 + servidor 24/7 VPS (roadmap §6.5). Handoff:
`docs/sessions/2026-08-22-io-mac.md` (= `latest.md`).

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

## Next (por orden)
1. **Voz en Mac:** `uv sync --extra audio` + modelos locales Kokoro/parakeet
   (guía en `.env.example` §Voz). Desbloquea ST-26 en el Mac. Requiere
   descargar `data/stt_models/sherpa-onnx-...` (~640 MB) y
   `data/tts_models/kokoro/` (`kokoro-v1.0.onnx` + `voices-v1.0.bin`).
2. **Smoke ST-25 en vivo en el Mac** (BrowserOS .dmg arm64): descargar
   `BrowserOS.dmg` (arm64 v0.46, ver `docs/sessions/2026-08-11-mac-as-hub.md:88`),
   mover a `/Applications`, activar MCP en `chrome://browseros/mcp`,
   y correr smoke "muéstrame el correo" con screenshot a PWA.
   Depende de voz si quieres ST-26 junto.
3. **5.0 Router v2** (KI-28) — puro Python, ya portable, sgte fase grande.
   Clasificador semántico general sembrado con peticiones reales.
4. **TO DO — Servidor 24/7 dedicado con la VPS del dueño** (futuro): hub remoto
   corriendo core+memoria+gateway 24/7 con la VPS; los Mac/móvil quedan como
   nodos via Tailscale (D7/4.1). NO iniciar hasta que el Mac como hub local
   esté afinado y la VPS esté conectada al tailnet. Ver roadmap §6.5 + ADR 0008
   ("dedicated server" mencionado como evolución natural).
5. **Ambient loopback real en Mac (opcional, requiere BlackHole):**
   `brew install blackhole-2ch` + crear Multi-Output Device + Aggregate Device
   en Audio MIDI Setup (ver nueva docstring de `audio_capture.py:1`). Solo
   necesario para modo meeting con audio del sistema; voz normal ya funciona
   en mic-only.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `docs/sessions/2026-08-11-mac-as-hub.md` | handoff completo de la decisión |
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | `_BIN_CANDIDATES` + `_resolve_bundle` (macOS) |
| `apps/core/tests/browser/test_browser.py` | 4 tests bundle `.app` |
| `scripts/install-macos.sh` + plist generado | autostart launchd (ADR 0008) |
| `docs/decisions/0002-*.md` / `0008-*.md` | ADRs actualizados (M4 Pro, launchd) |
| `.env` (gitignored, Mac) | master key + host/port backend local |

## How to resume
```bash
cd /Users/javier/JARVIS && cat docs/sessions/latest.md   # handoff completo
# El backend YA corre via launchd (healthz http://127.0.0.1:8765)
brew services start ollama                                # LLM local (si no está)
cd apps/tui && uv run jarvis-tui                          # UI
# Tests: core 879 · host 167 · tui 49+ (pilot hang preexistente) ✓ en macOS arm64
# Siguiente: voz local (Kokoro/Parakeet) → ST-25 live BrowserOS.dmg → 5.0 Router v2 → TO DO VPS 24/7.
```

---
Last updated: 2026-08-22 (I/O macOS: BlackHole + app_launch 15 aliases, 879/167 tests; siguiente: voz + ST-25 + Router v2).
