# Session handoff — ST-15 verified + ST-16 partial (tool-calling stability fixes)

## Date
`2026-05-19`

## Phase / sub-phase
- Smoke gate: ST-15 ✅ verified. ST-16 partial (in progress). ST-17 not yet attempted.
- Phase 3d (Gmail/Calendar/Drive) blocked until ST-16 + ST-17 green.

## Goal of this session
Run smoke tests ST-15 / ST-16 / ST-17 on the Hub PC to clear the gate before
Phase 3d. Diagnose any failures inline and fix what is fixable in-session.

## What was done

### ST-15 — TUI voice mode → ✅ verified 2026-05-19
- Voz audible (EdgeTTS Alvaro, neutra)
- Latencia 4.5s (criterio <5s)
- Barge-in funcional
- Salida limpia con Ctrl+C (la primera vez; ver issue intermitente)
- Sin `tool_use_failed` para `get_time`

### Fixes aplicados durante la sesión

1. **Llama 3.3 70B emitía tools como texto** (`<function=name<args></function>`),
   Groq devolvía `tool_use_failed`. Cambiado primary `groq-fast` a
   **`meta-llama/llama-4-scout-17b-16e-instruct`** en `config/providers.yaml`.
   Razón: similar latencia (~150-250ms TTFT) pero tool-calling robusto.

2. **`GetTimeTool` devolvía solo ISO crudo** → modelo Scout (más literal)
   transcribía `2026-05-19T05:54:47+00:00` tal cual. Añadidos campos
   `human_utc`, `human_local`, `human_date` (con weekday + mes en español).
   `apps/core/src/jarvis_core/tools/builtins/get_time.py`.

3. **Persona SAFETY_FRAME** ahora instruye explícitamente: "Las herramientas
   devuelven datos crudos. Nunca los repitas textualmente. Si trae campos
   `human_*`, úsalos en lugar de los crudos."
   `apps/core/src/jarvis_core/persona.py`.

4. **Persona context** mostraba UTC e ISO local lado a lado → el modelo
   reportaba ambos al preguntar la hora. Reformateado: la zona del usuario
   pasa a "Hora actual del señor: HH:MM (TZ, fecha)" con instrucción "no
   menciones UTC salvo que él lo pida". UTC queda como referencia técnica
   secundaria. `apps/core/src/jarvis_core/persona.py`.

5. **JSON schema laxo para numéricos**. Groq rechazaba `"max_results": "1"`
   (string) con `tool call validation failed`. LLMs (especialmente Scout)
   suelen emitir números como strings. Fix en
   `apps/core/src/jarvis_core/tools/schema.py`: `tool_to_openai_schema()`
   ahora recorre el schema y muda `type: integer|number` a
   `type: ["integer|number", "string"]`. Pydantic en lax mode coerce de
   vuelta en validate. Aplica a todos los tools (web_search, recall,
   knowledge_search, shell, web_fetch, browser_extract, code_run).

6. **`duckduckgo-search` deprecado** → devolvía 0 resultados con warning
   "renamed to `ddgs`". Migrado en `apps/core/pyproject.toml`:
   - dep: `duckduckgo-search>=6.3` → `ddgs>=9.0`
   - mypy override: `duckduckgo_search.*` → `ddgs.*`
   - import en `web_search.py`: `from duckduckgo_search import DDGS` →
     `from ddgs import DDGS`
   Verificado standalone: devuelve 3 resultados reales para "precio bitcoin".

7. **Log de tool-call subido de `_log.debug` → `_log.info`** en orchestrator
   para que se vean en stdout sin tunear LOG_LEVEL.

8. **`.env`**: `JARVIS_STRICT_LOCAL_FOR_PERSONAL` cambiado de `true` a
   `false` (decisión del usuario, registrada). Razón: el strict-local
   forzaba routing a Ollama `qwen2.5:3b` cualquier turno con "mis notas",
   "mi calendario", etc., y el modelo chico no maneja 18 tool schemas.
   ADR 0004 permite cloud bajo zero-retention + consentimiento; Groq cumple
   zero-retention. **Pero queda el segundo gate** (`requires_consent`), ver
   carry-over.

### Tests
- `apps/core`: **439 passed, 3 skipped** ✅ (después de todos los fixes)
- `apps/tui`: **20 passed** ✅
- Actualizado: `test_persona.py::test_includes_local_time_when_zone_provided`
  (formato HH:MM en lugar de ISO).
- Actualizado: `test_builtins.py::test_get_time_*` (asserts sobre
  `human_utc`, `human_local`, `human_date`).

## Decisions taken in this session

- **Llama 4 Scout sobre Kimi K2 como primary**. Justificación: similar
  latencia a Llama 3.3 pero con tool-calling correcto. Kimi K2 (más
  confiable en tools pero ~300-500ms) queda como fallback natural vía
  `groq-kimi` para tareas difíciles.

- **Apagar `strict_local_for_personal` temporal**. Trade-off aceptado: ADR
  0004 permite cloud para personal-sensitive bajo redacción + zero-retention
  + consentimiento. Groq tiene zero-retention. La pieza faltante es la UX
  de consent gate en la TUI — pendiente para Phase 3d o siguiente.

- **No implementar `crypto_price` tool** (CoinGecko API) ahora. El drift de
  precios en `web_search` para crypto es limitación inherente, no bug.
  Fuera de scope del gate.

## What is NOT done (carry-over)

### Bloqueadores para Phase 3d
1. **Consent gate en TUI**: error `consent required to route to groq-fast
   for personal-sensitive` aparece para cualquier turno personal con cloud.
   El router (`policy.py:157`) marca `requires_consent` cuando provider
   no-local + sensitivity=personal-sensitive, y la TUI no pasa
   `consent_granted=True`. Decidir entre:
   - (a) Implementar UX consent gate (diálogo "el turno toca datos
     personales y necesita ir a cloud, ¿consientes?") antes de routing.
   - (b) Auto-grant temporal en TUI (sin UX) — riesgo ADR 0004.
   - (c) Reclasificar phrases tipo "guardar en mis notas" como
     technical-public (porque el destino es workspace local controlado).

2. **Recall no se invoca**: el modelo no llama a la tool `recall` cuando se
   le pregunta por turnos pasados. Necesita hint explícito en persona o
   SAFETY_FRAME tipo: "Si el señor te pregunta por turnos pasados, conversa
   o conversaciones, usa la tool `recall` antes de responder." Verificar
   con sesión que sí tenga historia en `memory/`.

3. **ST-17 (Docker code sandbox) no ejecutado**: Docker daemon no estaba
   corriendo al inicio de la sesión (`sudo systemctl start docker`
   probablemente). Pendiente.

### Issues anotados en diary (no bloquean Phase 3d directamente)
- **`PaUnixMutex_Terminate` intermitente** al salir con Ctrl+C. La primera
  vez ST-15#5 pasó; luego reapareció. Hipótesis: race entre signal handler
  y `on_unmount` async cuando TTS está reproduciendo.
- **Bitcoin price drift** en `web_search` — limitación de snippets cacheados.
  Considerar tool `crypto_price` futuro.
- **"Abre una página web"** no disparó ninguna tool en la TUI. Detalle
  exacto no capturado. A revisar cuando se aborde ST-11/ST-14.

## How to retake

1. Leer este handoff via `/retake`.
2. **Decidir** entre (a)/(b)/(c) del bloqueador #1 (consent gate). Si (a),
   diseñar UX inline (similar a la confirmación y/n actual). Si (b), añadir
   `consent_granted=True` por default en `orchestrator.stream_send()` desde
   TUI con flag de config — documentar como temporal en código. Si (c),
   ajustar `_PERSONAL_KEYWORDS` en classifier (sacar "mis notas",
   "mis archivos" del set, dejar solo lo verdaderamente sensible como
   "mi contraseña", "mi correo").
3. **Re-correr ST-16 #1, #2, #3** con el fix elegido.
4. **Arrancar Docker** (`sudo systemctl start docker`) y correr ST-17.
5. Si los tres ST quedan ✅, marcar gate cerrado y abrir Phase 3d.

Comando útil de diagnóstico para `web_search` standalone (sin TUI):
```bash
cd /home/javier/coding/jarvis/apps/core
uv run python -c "
import asyncio
from jarvis_core.tools.builtins.web_search import WebSearchTool, WebSearchArgs
from jarvis_core.tools.base import ToolContext
async def main():
    out = await WebSearchTool().execute(
        WebSearchArgs(query='precio bitcoin', max_results=3), ToolContext())
    print('TOTAL:', out['total'])
    for r in out.get('results', [])[:3]:
        print('-', r['title'][:60], '|', r['url'][:80])
asyncio.run(main())"
```

## Risks / surprises

- **Llama 4 Scout** funciona pero es **más literal** que Llama 3.3 — exige
  campos `human_*` en outputs de tools y guidance explícito en persona.
  Cualquier tool nuevo que devuelva datos crudos necesita el mismo trato.
- **DDG / `ddgs`** estabilidad: la migración resolvió ahora pero la
  librería puede volver a romper. Vale anotar candidato fallback (Brave
  Search API, SerpAPI free tier) si ocurre otra vez.
- **Strict_local_for_personal=false** está activo. Si en algún momento
  alguien va a producción, hay que invertir y tener consent gate listo.

## Tests / validation status

- Unit (core): 439 passed, 3 skipped
- Unit (tui): 20 passed
- Manual smoke ST-15: ✅ verificado
- Manual smoke ST-16: parcial — bloqueado por consent gate
- Manual smoke ST-17: no ejecutado (Docker daemon down)

## Smoke tests pendientes (gate para avanzar)

- ST-15 — TUI voice mode (✅ Verificado 2026-05-19)
- ST-16 — Tool execution en streaming (⬜ Pendiente — bloqueado por consent gate)
- ST-17 — Code execution sandbox Docker (⬜ Pendiente — Docker daemon)

> Phase 3d NO arranca hasta que ST-16 y ST-17 estén ✅.

## Commits
- (a registrar al final de la sesión)
