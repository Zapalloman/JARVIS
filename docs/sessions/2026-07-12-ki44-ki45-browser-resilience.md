# Session handoff — KI-44 (windowrule ws10 no disparaba) + KI-45 (sesión MCP zombie)

## Date / Date range
2026-07-12 (13ª sesión — PC Hub; modelo Fable 5).

## Phase / sub-phase
Bugfixes fuera de fase, continuación de la reprueba en vivo de KI-43/KI-42
(navegador por voz desde la PWA).

## Goal of this session
Reprueba en vivo pendiente del handoff anterior: "muéstrame el correo" por voz
desde la PWA del iPhone con el servicio arrancado en boot (condición real de
KI-43). Se hicieron dos rondas de prueba en vivo y cada una destapó (y cerró)
un bug nuevo.

## What was done
1. **KI-43 confirmado en vivo y CERRADO.** Primer turno por voz: BrowserOS
   arrancó desde el servicio (iniciado en boot, sin display en su env),
   navegó y sirvió screenshot a la PWA ~22s tras el STT. El fix de
   `_graphical_env()` funciona en producción.
2. **KI-42 NO REPRODUCIDO.** El mismo turno **sí abrió el correo concreto**
   (título de ventana = asunto del correo, no la bandeja). Queda en
   observación; no se instrumentó el tool-loop (no hizo falta).
3. **KI-44 (nuevo, RESUELTO):** BrowserOS abrió en el workspace activo, no en
   ws10 (4.2.3a). Causa: lanzado sin flags ozone corre en **XWayland**, donde
   la clase es `Chromium-browser` capitalizada; la windowrule case-sensitive
   `chromium-browser` nunca disparaba. Fix: `(?i)` en ambas reglas de
   `~/.config/hypr/hyprland.conf` (fuera del repo; backup en
   `hyprland.conf.bak-ki44`). `hyprctl reload` sin errores; la ventana de esa
   ronda se movió a ws10 fullscreen a mano.
4. **KI-45 (nuevo, FIX APLICADO):** al cerrar BrowserOS externamente para la
   segunda ronda, el turno siguiente falló ("problemas técnicos"):
   `get_session()` devolvía la sesión MCP cacheada con transporte muerto
   (`anyio.ClosedResourceError`) y nada la invalidaba — el browser quedaba
   atascado hasta reiniciar el servicio. Fix en `browser/session.py`:
   `_call_raw()` (compartido por `call_tool` y `screenshot_page`) captura
   transporte muerto, descarta la sesión (`_drop_session`) y reintenta una vez
   reconectando (relanza BrowserOS si hace falta); doble fallo → RuntimeError
   limpio.
5. **Tests** (+2 en `tests/browser/test_browser.py`): reconexión tras
   transporte muerto; error limpio si el reintento también muere.
6. **Docs:** `known-issues.md` — KI-43 cerrado en vivo, KI-42 → NO REPRODUCIDO,
   KI-44 y KI-45 nuevos. Memoria `reference_hyprland_053_windowrule_keyring`
   actualizada con el gotcha del casing XWayland.
7. Servicio `jarvis-core` reiniciado con el código nuevo (15:46), PWA
   reconectada. BrowserOS quedó **cerrado** a propósito (condición de arranque
   en frío para el smoke pendiente).

## Decisions taken in this session
1. **Windowrule case-insensitive `(?i)` en vez de forzar Wayland nativo**
   (`--ozone-platform=wayland` en el spawn). Razón: fix de una línea que cubre
   ambos backends presentes y futuros; cambiar el backend de render de
   Chromium tiene riesgo colateral (render, screenshots) sin beneficio ahora.
2. **Reintento único en `_call_raw`, solo ante errores de transporte muerto.**
   Timeouts NO invalidan la sesión (pueden ser una página lenta, no muerte).
   Reintentar es seguro: transporte muerto ⇒ la llamada nunca llegó a un
   navegador vivo.

## What is NOT done (carry-over)
- **Smoke en vivo pendiente (gate):** "muéstrame el correo" por voz con
  BrowserOS cerrado. Valida de una: (a) KI-45 — el relanzamiento tras muerte
  externa del navegador (nota: el estado zombie se limpió con el restart del
  servicio, así que este turno prueba el arranque en frío normal; para probar
  el retry de KI-45 en vivo: con BrowserOS abierto y usado por Jarvis, cerrarlo
  a mano y repetir el turno **sin** reiniciar el servicio); (b) KI-44 — la
  ventana debe caer en ws10 fullscreen (SUPER+0), no en el workspace activo;
  (c) reconfirma KI-42 no reproducido.
- **KI-42 en observación:** si reaparece (se queda en la bandeja), el paso
  sigue siendo loguear args + preview de resultado por ronda en
  `orchestrator.py::_execute_tool_call`.
- **KI-28/KI-20 (anáfora / entrada por lenguaje natural):** sin cambios →
  Router v2 (5.0). **Decisión pendiente con Javier:** arrancar 5.0 Router v2
  como próxima fase grande ahora que el carril KI-42/43/44/45 quedó limpio.
- Backlog previo sin cambios (KI-25 latencia, KI-36, KI-40, wake-word cp312).

## How to retake
1. Verificar servicio activo (`systemctl --user status jarvis-core`) y
   BrowserOS cerrado (`curl -s http://localhost:9000/ → sin respuesta`).
2. Javier: turno por voz "muéstrame el correo" desde la PWA → debe abrir en
   ws10 fullscreen y llegar screenshot del correo. Diagnóstico si falla:
   `journalctl --user -u jarvis-core` (NO /tmp/jarvis-tui.log — eso es del TUI).
3. Prueba extra KI-45 (opcional pero recomendada): con el navegador ya
   abierto por Jarvis, cerrarlo a mano (sin tocar el servicio) y repetir el
   turno → debe relanzar y responder, con
   `[browser] MCP transport dead … reconnecting` en el journal.
4. Si todo verde → decidir con Javier si arranca **5.0 Router v2**.

## Risks / surprises
- Matar BrowserOS por fuera durante la prueba destapó KI-45 — escenario
  cotidiano (el dueño cierra la ventana) que habría atascado el navegador en
  producción hasta reiniciar el servicio.
- El casing de la clase de ventana depende del backend (Wayland nativo
  minúscula vs XWayland capitalizada): las windowrules que matchean clase de
  apps Chromium deben llevar `(?i)`.
- `hyprctl dispatch fullscreen` actúa sobre la ventana ACTIVA — al aplicar
  fullscreen a una ventana movida con `movetoworkspacesilent` hay que
  enfocarla primero (`focuswindow address:0x…`) o se fullscreen-ea lo que el
  usuario tenga en foco.

## Tests / validation status
- Unit: **873 passed, 4 skipped** (`uv run pytest -q` en apps/core). Ruff +
  mypy limpios en `session.py`.
- Manual smoke ronda 1 (por voz, iPhone): ✅ KI-43 en vivo; correo concreto
  abierto; screenshot en PWA.
- Manual smoke ronda 2: ✗ falló por KI-45 (esperado en retrospectiva — el fix
  aún no existía). Fix aplicado + servicio reiniciado; **smoke final pendiente**
  (Javier se tuvo que ir).

## Smoke tests pendientes (gate para avanzar)
- ST — "muéstrame el correo" con BrowserOS cerrado → abre en **ws10
  fullscreen** + screenshot del correo (⬜ pending — valida KI-44 + arranque
  en frío post-KI-45)
- ST — cerrar BrowserOS a mano con sesión viva y repetir turno sin reiniciar
  el servicio → relanza y responde (⬜ pending — valida el retry de KI-45)

## Token / time budget used
~1h activos (S-M). Dos bugs nuevos encontrados y arreglados durante la
reprueba; diagnóstico rápido vía `hyprctl clients -j` y journal.

---
Handoff anterior: `docs/sessions/2026-07-09-ki43-browseros-display-env.md`.
