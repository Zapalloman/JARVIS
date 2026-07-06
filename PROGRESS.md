# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **Phase 4 — Ecosystem** (4.2 PWA cerrada y pulida). **Sesión
2026-07-06: Phase 3a (OS tools) cerrada de verdad** — alcance definido con
el dueño y smoke test live (directo + e2e gateway producción) que nunca se
había hecho. Handoff: `docs/sessions/2026-07-06-phase-3a-os-tools-smoke.md`
(= `latest.md`).

## Done (sesión 2026-07-06, 8ª — 3a alcance + smoke)
- Investigación OpenClaw → NO copiar shell sin gates (CVE-2026-25253);
  idea `desktop_use` registrada como 3a.1 FUTURE (grim+ydotool+hyprctl en
  Wayland); tareas pesadas siguen en `coding_agent`.
- Workspace → `~/JarvisWorkspace` (fuera del repo; rename configurable =
  futuro). `app_launch` con `JARVIS_APP_COMMANDS` por host (Hub:
  kitty/thunar; el mapa viejo era Debian y nunca funcionó en Arch).
- **Consent por sesión** (`tools/session_consent.py`): primer "sí" por tool
  `confirm` vale toda la sesión (WS/TUI/CLI); `dangerous` re-pregunta.
- `code_run` aparcado (Docker off, error claro). Core **846** tests, +14.
- Smoke: 7/7 directo; e2e con frases naturales OK, confirm una-vez validado
  live, dispositivo revocado.

## Next (por orden)
1. **Re-test desde el iPhone** (Javier): voz EN/ES con/sin pin, PTT,
   multi-oración, indicador tools, mic standalone + **confirm
   una-vez-por-sesión con shell_run/file_write desde la PWA**.
2. Decidir siguiente fase: **5.0 Router v2** (KI-28, dolor #1) vs **4.2.3
   screenshots browser→PWA**.
3. Pendientes chicos: 4.2.4 icono mic (SVG), prewarm/pre-extract BrowserOS.
4. Backlog: cancel de turno por WS, KI-36 (eco), KI-40, KI-41 (bind al
   boot — ojo: gateway escucha SOLO en la IP de Tailscale), wake-word
   cp312, borrar rama remota `hub-2026-07-03`.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/tools/session_consent.py` | cache de consentimiento por sesión (nuevo) |
| `apps/core/src/jarvis_core/config.py` | workspace `~/JarvisWorkspace`, `JARVIS_APP_COMMANDS` |
| `apps/core/src/jarvis_core/gateway/api.py` | consent cache por conexión WS + protocolo |
| `apps/tui/src/jarvis_tui/app.py`, `apps/core/src/jarvis_core/cli.py` | wiring extra_map + consent |
| `docs/roadmap.md` | 3a smoke-tested, 3a.1 desktop_use FUTURE |
| `docs/sessions/2026-07-06-phase-3a-os-tools-smoke.md` | handoff completo |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
# Tests: core 846 ✅ · smoke 3a live ✅ · servicio jarvis-core redeployado
# Siguiente: re-test iPhone → decidir Router v2 vs 4.2.3.
```

---
Last updated: 2026-07-06 03:05 (3a alcance + smoke live; pendiente de Javier: re-test iPhone).
