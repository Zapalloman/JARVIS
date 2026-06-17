# Session handoff — Browser sólido / KI-25 (poda de snapshots) + descubrimiento KI-28

## Date
2026-06-17

## Phase / sub-phase
Fase **"Browser sólido"** sobre backend BrowserOS-MCP. Trabajo de latencia (KI-25). Commit
`a889992` en `main`.

## Goal of this session
Atacar KI-25 (latencia ~15s del tool-loop de browser) empezando por "filtrar el snapshot",
validándolo contra BrowserOS real.

## What was done
1. **Poda de snapshots viejos del tool-loop** ✅ (commit `a889992`):
   `orchestrator._prune_stale_snapshots()` reemplaza cada `browser_snapshot` del historial
   salvo el último por un placeholder corto, antes de cada round del tool-loop. Sus element
   ids quedan obsoletos al cambiar de página, así que re-enviarlos solo quema tokens y
   prefill. `browser_extract`/contenido real **nunca** se toca. Mapea `tool_call_id`→nombre
   desde los assistant messages para identificar los snapshots. 5 tests directos en
   `test_tool_loop.py`. **−66% del historial** medido en el caso típico de 3 rounds.
2. **Filtro de estructura del snapshot — DESCARTADO y revertido** ✅: la "tarea 3" del
   PROGRESS anterior asumía que `take_snapshot` devolvía un árbol indentado con líneas
   estructurales que podar. **Falso** (validado live): ya devuelve una **lista plana**
   `[id] role "label"`, una por línea. El filtro era no-op → revertido. Quedó solo
   `raw_chars` (observabilidad) + comentario documentando el formato en `snapshot.py`.
3. **Validación live** (BrowserOS real + Moonshot Kimi): tarea pública multi-snapshot
   (Wikipedia Python → Guido van Rossum). La poda dispara (historial del round final 13.2k
   vs ~30k sin podar) y la tarea completa correcta ("nació en 1956"). Arnés en
   `/tmp/live_prune.py` (no en repo).

## Verificación
- **Unit:** `uv run pytest -q` → **655 passed, 4 skipped**. Ruff limpio. Mypy: 0 nuevos (los
  3 de orchestrator 656/657/692 son preexistentes y documentados).
- **Live:** poda validada contra BrowserOS+Moonshot reales (dispara, no rompe correctud).
- **Medición:** poda −66% del historial (de ~12k a ~4k tokens) en el caso de 2-3 snapshots.

## Hallazgo clave (cambia la estrategia de KI-25)
La latencia la dominan los **rounds × ~5s de Kimi**, NO el tamaño del historial (las dos
corridas live, con y sin poda, dieron ~29s). La poda ahorra tokens/contexto (garantizado,
sin riesgo) pero **no es la bala de plata de los ~15s**. La palanca real de latencia es
**reducir rounds** (siguiente tarea de KI-25) o un modelo de tools más rápido.

## Feedback del usuario que reordena prioridades (2026-06-17) → [[KI-28]] NUEVO, Alta
Javier: *"le sigue costando un montón entender que quiero que haga las cosas en el navegador,
me dice que no tiene acceso a mi correo, y le tengo que especificar 3 veces para que entienda
que debe abrir el browser. Eso es lo que más le cuesta."*
- **Causa raíz:** `router/modality.py` detecta `supervised_browser` por **cues explícitos por
  substring**. "Léeme el correo" no matchea → cae a `fast_api` → API Gmail con token
  expirado ([[KI-24]]) → "no tengo acceso a tu correo". KI-26/27 arreglaron el tool-set *una
  vez detectada* la modalidad; **la detección misma es el agujero**.
- **Fix preferido (a discutir, NO implementado):** (1) **fallback API→browser automático**
  cuando una tool de API falla — caso degenerado de la feature API-first→browser de Javier;
  (2) detección de intención de browser más robusta que la lista de substrings. Detalle
  completo en `docs/known-issues.md` → KI-28.

## What is NOT done (carry-over, en orden de prioridad)
1. **[[KI-28]] — no entra al navegador con lenguaje natural (Alta, dolor #1, PRIMER TRABAJO).**
2. **KI-25 — menos rounds (Media):** snapshot fresco inline tras `browser_open`/`browser_click`.
3. **KI-24 — regenerar token Gmail (Media):** lo cubre en parte el fallback de KI-28.

## How to retake
1. Lee este handoff + `docs/known-issues.md` (KI-28 nuevo arriba en Críticos; KI-25
   actualizado con la poda shipped) + `PROGRESS.md`.
2. **Setup BrowserOS:** `~/apps/BrowserOS.AppImage --appimage-extract-and-run` (necesita
   FUSE; el flag lo evita), MCP en **puerto 9000** (default de `session.py`).
3. **Empezar por KI-28:** `router/modality.py` (`select_modality`, `_DEFAULT_BROWSER_CUES`) +
   el fallback API→browser en el tool-loop del orchestrator. **Discutir enfoque con Javier
   antes de codear** (CLAUDE.md: decisión de diseño).

## Tests / validation status
- Unit: ✅ 655 passed, 4 skipped. Ruff limpio. Mypy 0 nuevos.
- Live: ✅ poda validada (BrowserOS+Moonshot). ⬜ KI-28 sin tocar. ⬜ KI-25 latencia: falta
  reducir rounds.

## Commit
`perf(browser): prune stale snapshots from the tool-loop history (KI-25)` — `a889992` en
`main`. orchestrator.py (`_prune_stale_snapshots` + llamada en `_run_tool_loop`), snapshot.py
(revert filtro + raw_chars), test_tool_loop.py (5 tests). No auto-merge (consistente con
sesiones previas).
