# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **Phase 4 — Ecosystem**, 4.2.3 (screenshots browser→PWA): pulido en
vivo. **Sesión 2026-07-06 (10ª)**: settle en la captura, tool a demanda
`browser_screenshot`, y lightbox tap-to-expand. Handoff:
`docs/sessions/2026-07-06-phase-4.2.3-screenshot-followups.md` (= `latest.md`).

## Done (sesión 2026-07-06, 10ª — follow-ups de 4.2.3)
- **`browser_screenshot` a demanda** (`f30448f`): el modelo puede sacar la foto
  cuando se la piden ("mándame una foto"). Canal de attachment por turno nuevo
  (`tools/attachment.py`). No duplica la automática. E2E live OK.
- **Settle en la primitiva `screenshot_page`** (`e2e7f73`): ambos paths esperan
  ~1.5s a que la SPA pinte (`JARVIS_BROWSER_SHOT_SETTLE`). Evita capturas
  vacías (solo la barra de Gmail).
- **Lightbox en la PWA** (`e2e7f73`): la captura es tap-to-expand (pantalla
  completa, pinch-zoom) + "Abrir / guardar".
- **`fullPage` reconfirmado muerto** en este BrowserOS (sin bloque de imagen).
- Core **868** tests. `screenshot_page`+settle verificado directo (11.7 KB).

## Next (por orden)
1. **4.2.3a — workspace dedicado de Hyprland para BrowserOS** (idea del dueño):
   lanzarlo en workspace 9/10 (que nunca usa) para pantalla completa y no
   depender del layout. Probar window rule en `hyprland.conf` primero. Detalle
   en roadmap §4.2.3a.
2. Con BrowserOS estable: cerrar re-validación e2e del settle + ver lightbox en
   el iPhone (esta sesión el MCP quedó en 503 por reinicios).
3. **5.0 Router v2** (KI-28, dolor #1) como siguiente fase grande.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/tools/attachment.py` | canal de attachment por turno (nuevo) |
| `apps/core/src/jarvis_core/tools/builtins/browser/screenshot.py` | tool browser_screenshot (nuevo) |
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | screenshot_page + settle |
| `apps/core/src/jarvis_core/gateway/api.py` | sink de attachment + skip de duplicado |
| `apps/mobile-pwa/components/Chat.tsx` | lightbox tap-to-expand |
| `docs/roadmap.md` §4.2.3 / §4.2.3a | pulido + idea del workspace Hyprland |
| `docs/sessions/2026-07-06-phase-4.2.3-screenshot-followups.md` | handoff completo |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
# Tests: core 868 ✅ · e2e tool a-demanda live ✅ · settle-en-primitiva NO re-validado e2e (BrowserOS MCP 503)
# Siguiente: 4.2.3a workspace Hyprland → cerrar e2e → 5.0 Router v2.
# OJO: si BrowserOS quedó en 503, reiniciarlo una vez (Jarvis lo auto-lanza).
```

---
Last updated: 2026-07-06 17:55 (follow-ups 4.2.3: settle+tool+lightbox; pendiente 4.2.3a workspace Hyprland).
