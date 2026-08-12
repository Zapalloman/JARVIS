# Session handoff — Close-out del carril KI-42/44/45: instrumentación del tool-loop

## Date / Date range
2026-08-11 (14ª sesión — Mac; el hub Arch quedó apagado).

## Phase / sub-phase
Cierre del carril del navegador por voz (KI-42/43/44/45), gate para la
portabilidad a Mac (roadmap §6.5). Sesión 100% desde el Mac, sin hub.

## Goal of this session
Cerrar lo faltante del carril browser que quedó abierto en la sesión 13
(2026-07-12): dejar la instrumentación de diagnóstico de KI-42 shipped y
documentar el smoke en vivo (que no se puede correr con el hub apagado) para
cuando vuelva. El objetivo de fondo: dejar el carril "cerrado a nivel código +
docs" para arrancar la portabilidad a Mac sin regresiones sin diagnosticar.

## What was done
1. **Instrumentación KI-42** en `apps/core/src/jarvis_core/orchestrator.py`:
   `_execute_tool_call` ahora loguea `tool-call <name> args=…` y
   `tool-call <name> result=…` con preview truncado (`_truncate`, 200 chars) y
   el error del dispatch sube de DEBUG a INFO. Helper `_truncate` añadido junto
   a los helpers de bajo nivel del módulo.
2. **2 tests nuevos** en `apps/core/tests/test_tool_loop.py` (con `caplog`):
   args+resultado logueados, y error logueado a INFO.
3. **Docs:**
   - `docs/known-issues.md` — KI-42: instrumentación SHIPPED (2026-08-11),
     confirmación live pendiente; KI-45: smoke pendiente → ST-25/ST-26.
   - `docs/smoke-test-diary.md` — añadidas filas ST-25/ST-26 a la tabla de
     estado + sección "cómo correrlos" con el gate completo (arranque en frío
     KI-44/KI-42 y relanzamiento tras muerte externa KI-45), incluyendo qué
     buscar en el journal con la instrumentación nueva.
   - `PROGRESS.md` y este handoff actualizados.

## Decisions taken in this session
1. **Truncado a 200 chars (D4)** en lugar de loguear el resultado íntegro de
   cada tool call: los resultados de browser (snapshots de página) pueden ser
   decenas de miles de chars y contener contenido personal; 200 chars muestran
   si es la bandeja o el mensaje abierto sin volcar la página a logs. Mismo
   patrón `[:160]` que ya usaba `_run_tool_loop` para el preview del contenido.
2. **Hub apagado → el smoke en vivo NO se fuerza**: se documenta en el
   smoke-test-diary (ST-25/ST-26) para correrlo cuando el hub vuelva; arrancar
   la portabilidad a Mac no depende de ese smoke (la pieza browser es la más
   Linux-bound y la más frágil, pero la adaptación de Mac es aislable y el
   smoke se puede correr contra el hub remoto después).

## What is NOT done (carry-over)
- **Smoke en vivo A/B pendiente (gate):** ST-25 (arranque en frío con BrowserOS
  cerrado → Gmail en ws10 fullscreen + screenshot del correo) y ST-26 (cerrar
  BrowserOS con sesión viva sin reiniciar servicio → relanza y responde).
  Instrucciones exactas en `docs/smoke-test-diary.md` §ST-25/ST-26. El hub está
  apagado (2026-08-11); correr cuando esté disponible.
- **KI-42 en observación:** si reaparece, el journal ya muestra
  `tool-call <name> args=…` / `result=…` por ronda — pegar esas líneas a Claude
  para distinguir click-que-falla vs falta-de-planificación (→ 5.0 Router v2).
- **Decisión pendiente con Javier:** arrancar **5.0 Router v2** como próxima
  fase grande (el carril KI-42/43/44/45 quedó a nivel código; falta el smoke).
- **Portabilidad a Mac (roadmap §6.5):** siguiente objetivo del dueño; el core
  ya es portable (D1), la capa de integración (browser/audio/launchd) se adapta
  después de cerrar este carril.

## How to retake
1. **Cuando el hub vuelva:** correr ST-25 y ST-26 (ver smoke-test-diary §ST-25/26).
   Si pasan → marcar KI-45 cerrado en `known-issues.md`, tildar ST-25/ST-26 en la
   tabla, y el carril queda completo.
2. **Portabilidad a Mac:** primer paso = `make install` + `make check` en
   `apps/core` desde el Mac (valida toolchain uv/tests sin tocar nada Linux).
   Ver mapeo de fricción por área en la conversación (BrowserOS binary paths,
   audio device naming, launchd, app_launch win, shell blocklist).
3. **Decidir 5.0 Router v2** como siguiente fase grande (puro Python portable —
   se puede hacer ya en Mac).

## Risks / surprises
- El hub quedó apagado a mitad de un gate; no hubo forma de validar el
  diagnóstico en vivo, solo con tests unitarios (caplog).
- `_truncate` marca el corte con caracteres no-ASCII (`…`, `más`) en logs; si
  algún parser de journal lo rompe, pasar el marcador a `"[truncated N chars]"`.

## Tests / validation status
- Unit: pendiente de correr (se corre con `make check` al final de la sesión).
  2 tests nuevos de instrumentación (caplog) incluidos.
- Integration: no aplica (sin hub).
- Manual smoke: no ejecutado — hub apagado (ver Smoke tests pendientes).

## Smoke tests pendientes (gate para avanzar)
- ST-25 — Browser por voz: arranque en frío con BrowserOS cerrado → Gmail en
  ws10 fullscreen + screenshot del correo (⬜ pending — valida KI-44 + KI-42 no
  reproducido con la instrumentación nueva)
- ST-26 — Cerrar BrowserOS a mano con sesión viva y repetir turno sin reiniciar
  el servicio → relanza y responde (⬜ pending — valida el retry de KI-45)

> Estos dos smokes son gate para declarar el carril browser cerrado; la
> portabilidad a Mac puede avanzar en paralelo (paso 2 de "How to retake").

## Token / time budget used
~30 min (S). Sesión corta: instrumentación de una función + tests + docs.
