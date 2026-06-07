# Session handoff — Phase 3g.3 (CDP attach) + KI-26 (browser modality routing)

## Date
2026-06-07

## Phase / sub-phase
`Phase 3g.3 — CDP attach` (KI-23) **COMPLETO y verificado live** +
arranque de la fase "Browser sólido": Paso 1 (KI-26) **COMPLETO**.

## Goal of this session
Retomar tras 3g.2, implementar el CDP attach (KI-23) para que el browser supervisado
use el Chrome real del usuario (cookies/sesión vivas, sin detección de automatización),
verificarlo, y arrancar la siguiente fase de "browser sólido" empezando por el cerebro
(routing de modalidad).

## What was done

### 3g.3 — CDP attach (KI-23) ✅
- `tools/builtins/browser/session.py`: en modo supervisado, `_launch` intenta primero
  `chromium.connect_over_cdp(JARVIS_BROWSER_CDP_URL)` (default `http://localhost:9222`),
  reusa el contexto/página existentes del Chrome real. Si falla → fallback a
  `launch_persistent_context` (3g.2). Refactor en helpers `_connect_cdp` /
  `_launch_persistent` / `_launch_headless`. `_BrowserHandles` ganó campo `cdp`.
- `close_session`: en modo CDP **nunca** cierra el Chrome del usuario, solo desconecta
  vía `playwright.stop()`.
- Env: `JARVIS_BROWSER_CDP_URL` (default localhost:9222) + `JARVIS_BROWSER_CDP=0` para
  desactivar. Documentado en `.env.example` con el comando de Chrome.
- 6 tests nuevos en `tests/browser/test_browser.py` (attach, fallback, toggle, close).

### Cerebro Paso 1 — KI-26 (modalidad fuerza browser tools) ✅
- `persona.py`: `SUPERVISED_BROWSER_DIRECTIVE` + `PersonaContext.modality_hint`.
  `assemble_system_prompt` inserta la directiva cuando `modality_hint=="supervised_browser"`.
- `orchestrator.py`: `_apply_supervised_browser_tools()` — oculta `gmail_*`/`calendar_*`/
  `drive_*` y reconstruye `messages[0]` con la directiva. Helper `_is_supervised_browser()`.
  Cableado en `begin_stream` (TUI) y en el path no-bridge de `process_text` (CLI).
- 5 tests nuevos (2 persona + 2 helper + import).

### Docs / memoria
- `known-issues.md`: KI-23 ✅, KI-26 ✅; nuevos KI-24 (token Gmail), KI-25 (Kimi lento).
- Borrado `docs/retake-next-session.md` (obsoleto, Phase 1.5).
- `.gitignore`: ignora `data/` a cualquier profundidad (perfil de browser quedaba sin ignorar).
- Memoria nueva: `feedback_testing_protocol`, `project_browseros_eval`.

## Decisiones tomadas
- **CDP-first en modo supervisado**, fallback a Chromium propio. El Chrome del usuario
  no se cierra nunca (solo desconectar).
- **Chrome 136+ requiere perfil dedicado** para `--remote-debugging-port` (no el default).
  Comando: `google-chrome-stable --remote-debugging-port=9222 --user-data-dir="$HOME/.config/jarvis-chrome"`.
- **Protocolo de pruebas por sesión** (guardado en memoria): Claude prueba lo automatizable;
  Javier hace las pruebas reales (login/voz/banca) bajo supervisión de Claude.
- **Backend browser siguiente fase: probar BrowserOS-MCP** (decisión del usuario) — su MCP
  expone primitivas de bajo nivel y NO requiere su agente; sería swap de backend, no 2º cerebro.
- **Orden de la fase: cerebro primero, luego backend, Gmail al final.**

## What is NOT done (carry-over) — plan "Browser sólido"
1. **Paso 2 — KI-25 (velocidad):** el tool-loop con Kimi/moonshot tarda 20-30s/round
   (>60s acumulado), UX de "colgado". Evaluar modelo más rápido para action turns de
   browser y/o reducir rounds (snapshot estructurado en 1 paso). **Requiere discusión de
   opciones antes de codear.**
2. **Paso 3 — Backend BrowserOS:** instalar BrowserOS, conectarlo como cliente MCP a Jarvis,
   comparar contra Playwright+CDP en una tarea real. Ver `project_browseros_eval` (memoria).
3. **Paso 4 — KI-24 (token Gmail expirado):** re-auth de Google. Decidido para el final.
4. **Gap KI-26:** el bridge path de `process_text` (`use_bridge=True`) no aplica el filtro
   (corre el tool-loop antes de calcular modalidad). TUI/CLI por defecto no lo usan.

## How to retake
1. Lee este handoff + `known-issues.md` (KI-24, KI-25 abiertos; KI-23, KI-26 resueltos).
2. Confirma con el usuario si seguimos por **Paso 2 (velocidad KI-25)** o **Paso 3 (BrowserOS)**.
   Él dijo "verifico si seguimos luego" — preguntar antes de arrancar.
3. Si KI-25: presentar opciones de modelo/rounds con tradeoffs (discusión antes de codear).
4. **Commit pendiente:** los cambios de 3g.3 + KI-26 están en working tree SIN commitear.
   Cerrar con `/handoff` o commitear a mano (rama desde main; no auto-merge).

## Risks / surprises
- **Chrome 136+** bloquea el debug port en el perfil por defecto → perfil dedicado obligatorio
  (descubierto en el smoke; corregido en docs).
- **Kimi/moonshot lento** en tool-loops multi-round — es el cuello de la UX, ortogonal al backend.
- BrowserOS es **AGPL-3.0**; por MCP (proceso separado) es uso, no derivación → no contamina MIT.

## Tests / validation status
- Unit: ✅ 643 passed, 4 skipped (core). Ruff limpio en archivos tocados. Mypy: 0 errores
  nuevos (7 preexistentes idénticos en main).
- Manual smoke (Claude): CDP attach contra Chrome real headless → `cdp=True`,
  `navigator.webdriver=False`, navegó example.com, close no mató Chrome. ✅
- Manual live (Javier, supervisado): CDP attach en el TUI real → log confirma
  `[browser] attached to owner's Chrome over CDP`. Navegó la pestaña a Gmail logueado. ✅
  La lectura del mensaje NO se completó por KI-25 (Kimi lento) + KI-26 (ahora arreglado).

## Smoke tests pendientes (gate para avanzar)
- Revalidar live "entra a mi correo y léeme el último" tras KI-26 + KI-25, para confirmar
  que ahora va directo al navegador y en tiempo razonable (⬜ pending — depende de KI-25).

## Token / time budget used
Sesión larga: retake + 3g.3 (impl+tests+smoke+live) + análisis BrowserOS + KI-26 (impl+tests)
+ documentación. ~1 sesión completa.
