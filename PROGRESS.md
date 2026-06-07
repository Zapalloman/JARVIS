# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap completo en `docs/roadmap.md`.

## Current phase / status
**Phase 3g.3 (CDP attach) COMPLETA y verificada live. Fase "Browser sólido" arrancada: Paso 1 (KI-26) completo.**
Branch: `main` (`749fdeb`). **Cambios en working tree SIN commitear** (ver Done). Próximo: decidir Paso 2 con el usuario.

## Done (esta sesión — 2026-06-07, sin commitear)

### Phase 3g.3 — CDP attach (KI-23) ✅ verificado live
- **session.py** — modo supervisado intenta `chromium.connect_over_cdp(JARVIS_BROWSER_CDP_URL)` (default `http://localhost:9222`); reusa contexto/página del Chrome real (cookies vivas). Fallback a `launch_persistent_context` si no hay puerto. Helpers `_connect_cdp`/`_launch_persistent`/`_launch_headless`. `_BrowserHandles.cdp`. `close_session` NO cierra el Chrome del usuario en CDP (solo desconecta). Env `JARVIS_BROWSER_CDP=0` para desactivar.
- **6 tests nuevos** en `tests/browser/test_browser.py`.
- **Verificado:** smoke headless (`cdp=True`, `navigator.webdriver=False`, close no mata Chrome) + live en el TUI real (`[browser] attached to owner's Chrome over CDP` en el log, navegó pestaña a Gmail logueado).

### Cerebro Paso 1 — KI-26 (modalidad fuerza browser tools) ✅
- **persona.py** — `SUPERVISED_BROWSER_DIRECTIVE` + `PersonaContext.modality_hint`. La directiva se inserta cuando el turno es supervised_browser.
- **orchestrator.py** — `_apply_supervised_browser_tools()` oculta `gmail_*`/`calendar_*`/`drive_*` y reconstruye `messages[0]` con la directiva. Cableado en `begin_stream` (TUI) y path no-bridge de `process_text` (CLI). Helper `_is_supervised_browser()`.
- **5 tests nuevos** (persona + helper). **643 passed total**, ruff limpio, 0 errores nuevos de mypy.

### Limpieza / docs
- `.gitignore` ignora `data/` a cualquier profundidad (perfil de browser quedaba sin ignorar — regla #1).
- Borrado `docs/retake-next-session.md` (obsoleto, Phase 1.5).
- `.env.example` — sección browser/CDP con comando de Chrome (perfil dedicado, Chrome 136+).
- `known-issues.md` — KI-23 ✅, KI-26 ✅; nuevos KI-24 (token Gmail), KI-25 (Kimi lento).
- Handoff detallado: `docs/sessions/2026-06-07-phase-3g3-cdp-and-browser-routing.md` (latest.md apunta ahí).

## In progress / next step — plan "Browser sólido" (orden: cerebro → backend → Gmail)
1. **Paso 2 — KI-25 (velocidad):** Kimi/moonshot tarda 20-30s/round (>60s acumulado), UX de "colgado". Evaluar modelo más rápido para action turns y/o reducir rounds. **REQUIERE discusión de opciones antes de codear.** ← siguiente acción
2. **Paso 3 — Backend BrowserOS** vía MCP (comparar contra Playwright+CDP). Ver memoria `project_browseros_eval`.
3. **Paso 4 — KI-24 (token Gmail expirado):** re-auth Google. Al final.

> El usuario dijo "verifico si seguimos luego" — **preguntar antes de arrancar Paso 2.**

## Key decisions
- **CDP-first** en modo supervisado; el Chrome del usuario nunca se cierra (solo desconectar).
- **Chrome 136+** exige perfil dedicado para el debug port: `google-chrome-stable --remote-debugging-port=9222 --user-data-dir="$HOME/.config/jarvis-chrome"`.
- **supervised_browser oculta las API de Google** y mete directiva (KI-26) — la modalidad ya no es solo logging.
- **Backend siguiente: probar BrowserOS-MCP** — su MCP expone primitivas de bajo nivel, NO requiere su agente → swap de backend, no 2º cerebro. AGPL por MCP = uso, no contamina MIT.
- **Protocolo de pruebas:** Claude prueba lo automatizable; Javier hace las pruebas reales bajo supervisión (memoria `feedback_testing_protocol`).

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | CDP attach + fallback (3g.3) |
| `apps/core/src/jarvis_core/orchestrator.py` | `_apply_supervised_browser_tools()` (KI-26) |
| `apps/core/src/jarvis_core/persona.py` | `SUPERVISED_BROWSER_DIRECTIVE` + `modality_hint` |
| `docs/sessions/2026-06-07-phase-3g3-cdp-and-browser-routing.md` | Handoff detallado de esta sesión |
| `docs/known-issues.md` | KI-23/26 resueltos; KI-24/25 abiertos |

## Open questions / blockers
- **KI-25 (Kimi lento)** — bloquea la UX real del browser; necesita decisión de modelo/rounds.
- **KI-26 gap:** bridge path de `process_text` no aplica el filtro (TUI/CLI por defecto no lo usan).
- **Commit pendiente:** todo el trabajo de hoy está sin commitear.

## How to resume
```bash
cd /home/javier/coding/jarvis
git status --short                 # ver el trabajo sin commitear de hoy
cd apps/core && uv run pytest -q   # debe dar 643 passed
# Leer PROGRESS.md + docs/sessions/2026-06-07-phase-3g3-cdp-and-browser-routing.md
# Preguntar al usuario: ¿arrancamos Paso 2 (velocidad KI-25, presentar opciones)?
```

---
Last updated: 2026-06-07 03:52
