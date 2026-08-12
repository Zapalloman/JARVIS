# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
**Portabilidad a Mac completada** (roadmap §6.5, objetivo del dueño). Sesión
2026-08-11 (14ª-2, Mac): el stack completo (core + host-client + tui) sincroniza,
pasa **1144 tests** en macOS arm64, backend arranca (`/healthz` 200), TUI conecta,
y LLM local (ollama `qwen2.5:3b`) responde. Pendiente la capa de integración
macOS (browser/audio loopback/launchd). Handoff:
`docs/sessions/2026-08-11-portability-mac-os.md` (= `latest.md`).

## Done (sesión 2026-08-11, 14ª — portabilidad a macOS)
- **Verificación de portabilidad (cero cambios de código necesarios):**
  `apps/core` 869 passed + backend arranca (healthz 200); `apps/host-client` 164
  passed (sounddevice lista CoreAudio: mic zapallo/MacBook Pro + bocinas);
  `apps/tui` 111 passed + arranca y renderiza contra el backend local.
- **`.env` de desarrollo creado en Mac** (gitignored ✔): master key generada,
  `JARVIS_HOST=127.0.0.1`, `JARVIS_PORT=8765`, strict-local on.
- **Infra instalada (Homebrew):** ffmpeg 9.0, ollama como service de login,
  modelos `qwen2.5:3b` (1.9 GB, default de providers.yaml) + `qwen2.5-coder:1.5b`.
- **Smoke LLM local OK:** `jarvis-llm-smoke --provider ollama-local` → "Hola".
- **Handoff completo** en `docs/sessions/2026-08-11-portability-mac-os.md`.

## Next (por orden)
1. **Capa de integración macOS** (la pieza que falta): (a) BrowserOS — decidir
   transporte (recomendado: correrlo en el Hub y apuntar
   `JARVIS_BROWSEROS_MCP_URL` por Tailscale, ya que `_BIN_CANDIDATES` es
   AppImage-only); (b) `app_launch` `_MAC_OVERRIDES` reales (KI-45);
   (c) `scripts/install-macos.sh` con launchd LaunchAgent; (d) audio loopback
   (BlackHole) para ambient mode.
2. **Voz en Mac:** `cd apps/core && uv sync --extra audio` + descargar modelos
   Kokoro/parakeet a `data/` (guía en `.env.example`). Desbloquea ST-26.
3. **5.0 Router v2** (KI-28, dolor #1) — puro Python, ya portable.
4. **ST-25 en Mac** queda bloqueado hasta decidir transporte de browser (ver #1).

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `docs/sessions/2026-08-11-portability-mac-os.md` | handoff completo de portabilidad |
| `.env` (gitignored, Mac) | master key + host/port del backend local |
| `config/providers.yaml` | provider local `ollama-local` → `qwen2.5:3b` |
| `apps/core/src/jarvis_core/os_tools/` | próximo trabajo: `_BIN_CANDIDATES`, `_MAC_OVERRIDES` |

## How to resume
```bash
cd /Users/javier/JARVIS && cat docs/sessions/latest.md   # handoff completo
brew services start ollama                                # LLM local (ya en login)
cd apps/core && uv run jarvis-core &                      # backend 127.0.0.1:8765
cd apps/tui && uv run jarvis-tui                          # UI
# Tests: core 869 · host 164 · tui 111 = 1144 ✓ en macOS arm64
# Siguiente: capa de integración macOS (browser→launchd→app_launch) → voz → 5.0 Router v2.
```

---
Last updated: 2026-08-11 (portabilidad a macOS: 1144 tests verdes, backend+TUI+LLM local operativos, handoff escrito).
