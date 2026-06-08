# Session handoff — Migración del backend de navegador a BrowserOS-MCP (Paso 3)

## Date
2026-06-08

## Phase / sub-phase
Fase **"Browser sólido"**, **Paso 3 — BrowserOS**. Decisión tomada: **migración completa**
de Playwright+CDP → BrowserOS-MCP. **Hecho, testeado (unit) y verificado live.**

## Goal of this session
Resolver el último cuello del browser: abrir un ítem concreto (p.ej. "el último correo")
era lento porque `browser_extract` daba solo texto plano → el modelo adivinaba selectores
CSS y cada fallo costaba un timeout de 10s. BrowserOS da snapshots **estructurados
indexados** de fábrica → click por `[id]`, sin adivinar.

## What was done

### 1. Eval de BrowserOS-MCP (decisivo) ✅
- Script nuevo `apps/core/scripts/eval_browseros_mcp.py` (standalone, no toca el dispatcher):
  conecta al MCP de BrowserOS por HTTP, vuelca `take_snapshot` y maneja la tarea real con
  Moonshot Kimi. Modos: `--snapshot` (volcado) y completo (tarea cronometrada).
- **Resultado:** "abre y léeme el último correo" completó en 5 rounds, **sin una sola
  adivinanza de selector ni timeout**: snapshot → `click(element=1089)` por índice → leer →
  respuesta correcta. Total 38.6s (eval), siendo el modelo el grueso del tiempo.
- `take_snapshot` (≈36k chars) es el bueno; `take_enhanced_snapshot` (147k) es demasiado.
  El server expone 66 tools; todas requieren arg `page` (de `list_pages`).

### 2. Migración completa a BrowserOS-MCP ✅
- **`tools/builtins/browser/session.py`** reescrito como **cliente MCP**: conexión
  persistente vía `AsyncExitStack` (lazy), helper `call_tool(name, args)` (flatten +
  `isError`→raise), tracking de **página actual** oculto al modelo (`get_current_page`
  auto-detecta la pestaña activa). API pública intacta para el orchestrator
  (`get_session`/`close_session`/`is_session_active`); `is_session_supervised`==activo,
  `set_supervised` es no-op (BrowserOS siempre es el navegador real). Config
  `JARVIS_BROWSEROS_MCP_URL` (default `http://127.0.0.1:9000/mcp`).
- **Tools (mismos nombres, backend MCP):** `browser_open`→`navigate_page`/`new_page`;
  **`browser_snapshot` (NUEVO)**→`take_snapshot` (elementos indexados `[id]`, `<untrusted>`);
  `browser_click(element_id:int)`→`click` por índice; `browser_fill(element_id, value)`→
  `fill`; `browser_extract`→`get_page_content` (markdown, `<untrusted>`); `browser_close`→
  desconecta MCP (nunca cierra el navegador del usuario).
- **Wiring:** `BrowserSnapshotTool` registrado en `builtins/__init__`, `cli.py`,
  `tui/app.py`. Persona `SUPERVISED_BROWSER_DIRECTIVE` + principio general actualizados al
  flujo snapshot→click-por-id ("nunca inventes CSS"). `.env.example` documenta BrowserOS y
  marca `JARVIS_BROWSER_CDP*` como obsoletas.
- **Deps:** extra `mcp` (`mcp>=1.0`) en `apps/core`; `apps/tui` ahora depende de
  `jarvis-core[google,mcp]` (mismo patrón de KI-17 — cada app su venv). Ambos venvs synced.

### 3. Tests reescritos ✅
- `tests/browser/test_browser.py` y `test_supervised.py` reescritos para el backend MCP
  (fake `_McpBrowser` con `call_tool` que despacha por nombre; sin Playwright). 40 tests.

## Verificación
- **Unit:** 647 passed, 4 skipped. Ruff limpio. Mypy: 0 nuevos en browser (siguen los 3
  preexistentes del orchestrator 656/657/692 + ambientales del extra `audio` no instalado).
- **Smoke live (automatizado, sin modelo):** open→snapshot(7890 chars indexados)→extract→
  close contra BrowserOS real, todo OK.
- **Live real (Javier, TUI):** "abre mi correo y lee el último mensaje" → **funcionó**.
  Abrió pestaña nueva con Gmail rápido; abrir el mensaje tardó ~15s (latencia del modelo).

## Decisiones tomadas
- **Migración completa** (no híbrido): un solo backend, menos mantenimiento. Playwright dep
  sigue declarada por ahora (quitar en limpieza futura; ya no se importa).
- **Ocultar `page` al modelo:** la sesión trackea la página actual; tools la pasan solas.
- **`browser_snapshot` como tool de primera clase:** es lo que arregla el cuello.

## What is NOT done (carry-over)
1. **KI-25 — recortar latencia (~15s, SIGUIENTE prioridad de Javier):** es el **modelo**, no
   el backend. Líneas: (a) snapshot más chico/filtrado (hoy cap 16k chars en
   `snapshot.py:_MAX_CHARS`, se manda completo cada round → muchos tokens); (b) menos rounds
   (combinar snapshot+acción); (c) streaming de progreso (`narrate` ya existe). Ver KI-25.
2. **Detalle menor:** sin sesión activa, `browser_open` abre **pestaña nueva** en vez de
   reusar una abierta (p.ej. Gmail ya abierto). Dentro de una sesión sí reusa. Ajustable.
3. **Limpieza:** quitar la dep `playwright` y el código muerto de CDP cuando se confirme que
   no se necesita fallback.
4. **KI-24 — token Gmail expirado:** sigue abierto; varios casos ahora se cubren por browser.
5. **Gap KI-26:** el bridge path de `process_text` corre el tool-loop antes de la modalidad
   (TUI/CLI por defecto no lo usan).

## Feature futura pedida por Javier (NO ahora — prioridad: completar el proyecto)
**API-first → browser fallback → auto-upgrade.** Ante una consulta de info: (1) si una
tool/API la cubre, responder directo; (2) si **ninguna** la cubre, ir automáticamente a
BrowserOS y buscarla en Google; (3) **auto-construir una API/tool nueva** para esa consulta
(vía PR con aprobación, regla #5) de modo que en futuras sesiones se llame la tool en vez de
re-buscar — el sistema se auto-mejora con el uso. Memoria:
`project_api_first_browser_fallback_autoupgrade`.

## How to retake
1. Lee este handoff + `docs/known-issues.md` (nota de migración BrowserOS arriba; KI-25
   latencia; KI-23 obsoleto) + memoria `project_browseros_eval` (estado: MIGRADO) y
   `project_api_first_browser_fallback_autoupgrade` (feature futura).
2. **Setup BrowserOS para probar:** correr `~/apps/BrowserOS.AppImage`, loguear sitios,
   activar MCP en `chrome://browseros/mcp`, confirmar URL (`:9000`) en `JARVIS_BROWSEROS_MCP_URL`.
3. **Siguiente trabajo (KI-25 latencia):** empezar por filtrar/reducir el snapshot y/o
   reducir rounds. Re-medir con `scripts/eval_browseros_mcp.py`.

## Tests / validation status
- Unit: ✅ 647 passed, 4 skipped. Ruff limpio. Mypy: 0 nuevos.
- Live: ✅ smoke automatizado + prueba real de Javier por TUI (abrir/leer correo).
  ⬜ pendiente afinar latencia.

## Commit
`feat(browser): migrate browser backend to BrowserOS-MCP (Paso 3)` — session.py (cliente MCP),
5 tools + browser_snapshot nuevo, registro (cli/tui/builtins), persona, .env.example,
pyproject (extra mcp en core+tui), tests reescritos, known-issues, scripts/eval_browseros_mcp.py.
Rama: main (consistente con sesiones previas; no auto-merge).
