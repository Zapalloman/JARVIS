# Session handoff — KI-43 (BrowserOS no arranca desde systemd: sin display)

## Date / Date range
2026-07-09 (12ª sesión — PC Hub; modelo Opus 4.8).

## Phase / sub-phase
Bugfix fuera de fase (bloqueaba **4.2.3 / navegador por voz desde la PWA**).
Diagnóstico live de un fallo reportado por Javier probando por voz desde el iPhone.

## Goal of this session
Javier iba a retomar KI-42 (el agente abre Gmail pero no abre el correo pedido).
Al probar en vivo *"muéstrame el correo"* desde la PWA, **no pasó nada**: Jarvis
solo dijo "enseguida señor" y BrowserOS ni siquiera abrió. La sesión se dedicó a
diagnosticar y arreglar ese fallo (que resultó ser **distinto** a KI-42 y lo
enmascaraba).

## What was done
1. **Diagnóstico (journalctl del servicio, no `/tmp/jarvis-tui.log` — es PWA):**
   el router **sí** detectó la intención y llamó `browser_open`, pero el turno
   falló en el arranque de BrowserOS: `[browser] BrowserOS launched but its MCP
   endpoint never answered`, luego traceback largo en `session.initialize()` y el
   WebSocket del PWA cerrándose ~47s después. Ahora mismo NO había proceso
   browseros vivo y el puerto 9000 no escuchaba.
2. **Causa raíz (KI-43):** `jarvis-core` corre como **systemd user service**
   iniciado en boot (active desde 06:51, antes del login gráfico) y Hyprland
   **no importa** su entorno gráfico a `systemd --user`. El PID del servicio no
   tenía `WAYLAND_DISPLAY` ni `DISPLAY` (verificado con `tr '\0' '\n' <
   /proc/<pid>/environ`). BrowserOS (Chromium) heredaba ese env sin display → no
   pinta ventana → su MCP (atado al navegador vía CDP) nunca levanta. Prueba
   definitiva: el mismo binario lanzado desde un shell **con** display da MCP 200
   en ~12s.
3. **Fix (`apps/core/src/jarvis_core/tools/builtins/browser/session.py`):**
   - `_graphical_env()` nuevo: descubre `WAYLAND_DISPLAY` (`$XDG_RUNTIME_DIR/
     wayland-*`, ignora `.lock`), `DISPLAY` (`/tmp/.X11-unix/X*`) y
     `HYPRLAND_INSTANCE_SIGNATURE` (dir más reciente en `$XDG_RUNTIME_DIR/hypr`)
     de la sesión gráfica **viva al momento del spawn**; inyecta solo lo que
     falte en el env del hijo BrowserOS. No-op si el proceso ya tiene display.
     `jarvis-core` sigue headless 24/7; solo el hijo GUI obtiene display, y el
     que existe *ahora* (correcto: BrowserOS se lanza on-demand, con el usuario
     ya logueado).
   - Fail-fast en `_connect`: si `_ensure_browseros_running()` devuelve False,
     `raise RuntimeError` accionable en vez de colgar `_CONNECT_TIMEOUT_SECONDS`
     (20s) en `initialize()` con traceback feo.
4. **Tests** (`tests/browser/test_browser.py`, +3): discovery desde
   `XDG_RUNTIME_DIR`, no-op con display presente, fail-fast de `_connect`.
5. **Docs:** KI-43 documentado en `docs/known-issues.md` (marcado RESUELTO);
   memoria `reference_browseros_launch` actualizada con el gotcha del display.

## Decisions taken in this session
1. **Descubrir el display en el spawn (repo), no importar el entorno en Hyprland**
   (Javier eligió entre las dos opciones). Razón: self-contained en el repo,
   sobrevive reboots sin depender de que Hyprland/`import-environment` corran en
   el orden correcto, y mantiene `jarvis-core` headless 24/7 (solo el hijo GUI
   recibe display). Alternativa descartada: `exec-once = systemctl --user
   import-environment ... + restart jarvis-core` en `hyprland.conf` (acopla el
   arranque del core al login gráfico y toca config fuera del repo).
2. **Fail-fast en `_connect`** (Javier lo pidió): mejor un error claro que un
   hang de 20s + traceback cuando el MCP no levanta.

## What is NOT done (carry-over)
- **[[KI-42]] SIGUE SIN CONFIRMAR EN VIVO** — este bug (KI-43) lo enmascaraba:
  el turno ni llegaba a navegar. Falta que Javier reintente por voz
  *"muéstrame el correo"* **ahora que BrowserOS arranca**. Si al abrirse se queda
  en la bandeja sin abrir el mensaje → eso sí es KI-42 → seguir con el plan de
  subir verbosidad del tool-loop del browser (loguear **args** de cada tool call
  y **preview del resultado** en `orchestrator.py::_execute_tool_call`, hoy no se
  loguean).
- **KI-28** (entrar al browser con lenguaje natural / anáfora) — sin cambios,
  se cierra con Router v2 (5.0).
- Backlog previo sin cambios (Router v2 5.0, KI-25 latencia, KI-36, KI-40,
  wake-word cp312).

## How to retake
1. **Reprueba KI-43 (rápido):** desde la PWA del iPhone, por voz "muéstrame el
   correo". BrowserOS debe abrir Gmail (ws10). Si abre → KI-43 confirmado en vivo.
2. **Si abre pero se queda en la bandeja → es KI-42:** instrumentar el tool-loop
   en `orchestrator.py` (`_run_tool_loop` / `_execute_tool_call`) para loguear
   args + resultado por ronda, capturar un turno real y ver si es click fallido
   (quick win) o falta de planificación (→ Router v2 / mejor modelo mecánico).
3. Si KI-42 es estructural → decidir **5.0 Router v2** como siguiente fase grande.

## Risks / surprises
- **El restart del servicio estando logueado SÍ heredó display** (2 vars en el
  PID nuevo). Es decir, un `systemctl --user restart` manual mientras hay sesión
  gráfica puede "arreglarlo" por accidente y ocultar el bug. El fallo real ocurre
  en el **boot antes del login** (como esta mañana). El fix no depende de eso:
  descubre el display en el spawn en cualquier caso.
- BrowserOS quedó **corriendo** al final de la sesión (lo levantó el E2E), MCP
  9000 → 200. El próximo turno por voz debería funcionar de inmediato.
- Recordatorio de diagnóstico: la PWA usa el **servicio systemd** (journalctl
  --user -u jarvis-core), NO `/tmp/jarvis-tui.log` (ese es solo del TUI local).

## Tests / validation status
- Unit: **871 passed, 4 skipped** (`uv run pytest -q` en apps/core). Ruff + mypy
  limpios en `session.py`.
- E2E real: entorno despojado de `WAYLAND_DISPLAY`/`DISPLAY`/`HYPRLAND_*`
  (idéntico a systemd) → `_graphical_env` descubrió las 4 vars → BrowserOS
  levantó → **MCP 200 en 7.0s**. Servicio reiniciado con el código nuevo, sano.
- Manual smoke por voz desde iPhone: **PENDIENTE** (Javier se tuvo que ir).

## Smoke tests pendientes (gate para avanzar)
- ST — "muéstrame el correo" por voz desde la PWA abre Gmail (⬜ pending — valida KI-43 en vivo)
- Confirmar si tras abrir Gmail navega al mensaje concreto (⬜ pending — separa KI-42 de KI-43)

## Token / time budget used
~1.5h activos (M). Diagnóstico rápido gracias al traceback del journal.

---
Handoff anterior: `docs/sessions/2026-07-07-phase-4.2.3a-workspace-keyring.md`.
