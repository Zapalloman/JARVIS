# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
**MacBook M4 Pro = hub principal de Jarvis** (decisión del dueño 2026-08-11;
el PC Arch queda como nodo de repuesto). El Mac corre core (869 tests adaptados
sin romper), voice, BrowserOS local (build .dmg arm64, soporte añadido a
`_BIN_CANDIDATES`), autostart vía launchd (ADR 0008 actualizado). En TO DO:
servidor 24/7 dedicado con la VPS del dueño (roadmap §6.5). Handoff:
`docs/sessions/2026-08-11-mac-as-hub.md` (= `latest.md`).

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

## Next (por orden)
1. **Resto de la capa de integración macOS** (la pieza que aún no se toca):
   `app_launch` `_MAC_OVERRIDES` reales (KI-45, `open -a` / URL schemes) y audio
   loopback para ambient mode (BlackHole) — en PORTABILIDAD.txt, sub-fase "I/O".
2. **Voz en Mac:** `uv sync --extra audio` + modelos locales Kokoro/parakeet
   (guía en `.env.example`). Desbloquea ST-26 en el Mac.
3. **Smoke ST-25 en vivo en el Mac** (BrowserOS .dmg arm64): abrir Gmail y leer
   correo por voz — el código ya soporta el bundle `.app`; falta descargar/instalar
   el navegador y correr el smoke.
4. **5.0 Router v2** (KI-28) — puro Python, ya portable, sgte fase grande.
5. **TO DO — Servidor 24/7 dedicado con la VPS del dueño** (futuro): hub remoto
   corriendo core+memoria+gateway 24/7 con la VPS; los Mac/móvil quedan como
   nodos via Tailscale (D7/4.1). NO iniciar hasta que el Mac como hub local
   esté afinado y la VPS esté conectada al tailnet. Ver roadmap §6.5 + ADR 0008
   ("dedicated server" mencionado como evolución natural).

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
# Tests: core 869 · host 164 · tui 111 = 1144 ✓ en macOS arm64
# Siguiente: I/O macOS (app_launch, amber) → voz → ST-25 live → 5.0 Router v2 → TO DO VPS 24/7.
```

---
Last updated: 2026-08-11 (Mac M4 Pro = hub principal: ADRs 0002/0008, BrowserOS .app, launchd instalado, 1144 tests verdes).
