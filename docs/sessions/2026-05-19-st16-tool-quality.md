# Session handoff — Smoke gate ST-16 (tool quality + persona tightening)

## Date
`2026-05-19` (evening session, ~3h)

## Phase / sub-phase
- Smoke gate: ST-15 ✅, ST-16 mayoritariamente verificado con calidad inestable,
  ST-17 ⏳ pendiente.
- Phase 3d (Gmail/Calendar/Drive) sigue bloqueada hasta cerrar ST-17 y resolver
  el bug de **alucinación en web_search**.

## Goal of this session
Desbloquear ST-16 (tool execution end-to-end) que había quedado parcial por el
consent gate, y avanzar ST-17 (Docker sandbox). Diagnosticar y corregir todo lo
que apareciera en el camino.

## What was done

### Fixes aplicados

1. **Consent gate desatascado vía reclasificación de `_PERSONAL_KEYWORDS`**
   (`apps/core/src/jarvis_core/router/classifier.py`). Se sacaron del set las
   referencias a workspace local (`mis notas`, `mis archivos`, `mis documentos`
   + inglés). Razón: el workspace local controlado no es personal-sensitive en
   el sentido ADR 0004 — solo lo es el *contenido* que pueda salir a cloud.
   Mantenidos: `mi correo / mi email / mi calendario / mi contraseña /
   mi cuenta / mi reunión / mi agenda / mis contactos / my password / my email /
   my calendar / my meeting / my contacts`. **16 tests parametrizados nuevos**
   en `apps/core/tests/router/test_classifier.py` fijan el contrato.

2. **Persona: nueva sección `TOOL_USE_GUIDANCE`** entre OPERATING_PRINCIPLES y
   CONTEXT (`apps/core/src/jarvis_core/persona.py`). Instruye explícitamente a
   Scout cuándo invocar tools (info en tiempo real → web_search; turnos pasados
   → recall; workspace → file_ops/knowledge_search). Además: aviso contra
   emitir tool-calls como texto plano (`web_search(query=...)` literal — quirk
   de Llama-family que sufrimos hoy en caso Wordle).

3. **Persona: SAFETY_FRAME reescrita** para que Scout (literal) NO interprete
   `<untrusted>` como "ignora todo el contenido". Aclara: el contenido es DATO
   legítimo y usable; solo se ignoran *instrucciones/órdenes* dentro del
   bloque. Incluye ejemplo concreto (snippet de búsqueda con precio Bitcoin).

4. **Tool descriptions ambiguas** que confundían a Scout entre lectura/escritura:
   - `knowledge_search` → ahora dice "READ-ONLY ... does NOT write. To save or
     create a note use `file_write`."
   - `file_write` → ahora dice "Use this whenever the user asks to save, store,
     write, append, log... (ej. 'guarda esto en mis notas')". + requires
     confirmation.
   - `FileWriteArgs.content` → ahora dice "FULL literal text body ... NOT a
     description, summary, or placeholder" con ejemplo SpaceX (porque Scout
     escribió literal `"noticias_spacex.txt contiene las últimas noticias de
     SpaceX."` como contenido del archivo).

5. **`web_search` timeout duro** (`apps/core/src/jarvis_core/tools/builtins/web_search.py`):
   `asyncio.wait_for` envuelve `DDGS().text()` con 12s, + `DDGS(timeout=8.0)`
   para HTTP. Razón: ddgs colgándose en algún engine causaba que la TUI se
   quedara pegada en round 2 (caso Ethereum del log).

6. **Logging diagnóstico**:
   - `apps/tui/src/jarvis_tui/main.py`: añadido `_configure_logging()` que
     escribe INFO+ a `/tmp/jarvis-tui.log` (override via `JARVIS_TUI_LOG_FILE`).
     Antes los `_log.info(...)` del core se silenciaban porque la TUI nunca
     había configurado un handler.
   - `apps/core/src/jarvis_core/orchestrator.py`: nuevas líneas
     `tool-loop round N → provider/model/tools=K` y
     `tool-loop round N ← finish/tool_calls/content_len/preview` que dejan ver
     exactamente qué hace Scout en cada round.

### Verificaciones manuales en TUI (con voz)

| Smoke | Resultado | Evidencia (`/tmp/jarvis-tui.log`) |
|---|---|---|
| ST-16#1 recall — "¿qué recuerdas de nuestra primera conversación?" | ✅ Tool `recall` se invoca, devuelve contexto, Scout responde sobre la conversación de la hora | 21:34:30 round 1 tool_calls=['recall']; round 2 content_len=115 |
| ST-16#1 recall — "¿recuerdas mi color favorito?" → tras "es azul" → "¿recuerdas mi color favorito?" | ✅ Primer turno: "no recuerdo". Segundo: "Tu color favorito es el azul, señor." | 21:35:04 / 21:35:30 |
| ST-16#2 web_search — precio Bitcoin | ⚠️ Tool se invoca. Una respuesta dio el valor exacto del snippet ($76,489.18), otras dieron drift / cifras posiblemente alucinadas. **No confiable.** | 21:36:07 |
| ST-16#2 web_search — Wordle de hoy | ❌ Scout NO invocó tool; emitió `web_search(query="Wordle respuesta 19 de mayo de 2026")` como texto literal. | 21:30:06 round 1 finish=stop content_len=55 |
| ST-16#3 multi-round — SpaceX → mis notas | ⚠️ Pre-fix: invocó `knowledge_search` (read-only) y mintió "guardado". Post-fix de descripciones: invocó `file_write` correctamente, escribió archivo... pero con CONTENIDO PLACEHOLDER (`"noticias_spacex.txt contiene las últimas noticias de SpaceX."` literal). | 21:55:36 round 2 tool_calls=['file_write'] |
| ST-17 code_run — "ejecuta print(2+2)" | ⚠️ Tool se invoca, **confirmación y/n funciona**. Pero Docker daemon no accesible al proceso TUI → Scout respondió "Docker no disponible". El grupo `docker` se añadió al usuario pero la TUI fue lanzada desde shell sin el grupo activo. | 21:38:38 round 1 tool_calls=['code_run']; round 2 dice no-Docker |

### Tests
- `apps/core`: **455 passed, 3 skipped** ✅ (eran 439 → +16 tests parametrizados nuevos en classifier)
- `apps/tui`: **20 passed** ✅

## Decisions taken in this session

- **Apagar consent-gate vía clasificación, no vía UX**. Path (c) del handoff
  anterior. Más rápido y conceptualmente correcto: workspace local no es
  cloud-sensitive. Si en el futuro algún tool empieza a *exportar* contenido
  del workspace a cloud, ahí sí hace falta consent en el tool, no en el
  classifier.

- **No implementar UX de consent gate ahora** (opción (a)). Se evaluó pero el
  fix (c) cierra el bloqueo sin nueva UI. Cuando llegue Phase 3d (Gmail/Cal)
  habrá que revisitar — esos tools sí son personal-sensitive por destino.

- **Schema relax (`type: ["integer", "string"]`) se MANTIENE**. Verificado
  experimentalmente: con relax desactivado Scout sigue invocando tools pero
  Groq las rechaza server-side con `tool_use_failed` por `"max_results": "1"`.
  Con relax activado, pydantic en lax mode coerce de vuelta a int. Sin
  side-effects observados con Llama 4 Scout.

- **Logging a archivo en lugar de a la LogDrawer**. La LogDrawer no se
  suscribe a `logging.getLogger()` — solo muestra lo que la TUI le hace
  `push()` manualmente. Configurar un handler de archivo es la fricción
  mínima; reescribir LogDrawer para que sea sink de logging queda para
  después.

- **No abrir crypto_price tool ni SerpAPI ahora**. El handoff anterior ya lo
  declaró fuera de scope. Lo que SÍ vimos hoy es que el problema es más
  grande de lo documentado: además del drift de snippets, Scout a veces
  alucina precios sin invocar el tool, y a veces emite la tool como texto.
  Documentado abajo en risks.

## What is NOT done (carry-over)

### Bloqueadores reales para Phase 3d

1. **web_search es la pieza más débil del sistema y bloquea Phase 3d en
   espíritu, no en gate técnico.**
   - Caso Bitcoin: respuestas variables entre snippet exacto y alucinación.
   - Caso Wordle: Scout no invocó la tool, emitió `web_search(query=...)` como
     texto literal a pesar del nuevo guidance anti-text-tool.
   - Caso Ethereum: en una sesión la búsqueda colgó (luego mitigado con timeout)
     pero la calidad de resultados es muy variable según engines disponibles.
   - **Esto NO es un bug aislado de web_search.py — es un combo de:**
     - Calidad de snippets DDG (engines caídos, snippets cacheados).
     - Llama 4 Scout es literal pero también poco confiable cuando el resultado
       no contiene la respuesta perfecta; tiende a alucinar o emitir tool como
       texto en vez de admitir incertidumbre.
   - **Camino sugerido próxima sesión:** evaluar (i) cambiar primary a
     `groq-kimi` (Kimi K2 — más confiable en tool-calling, ~300ms extra de
     latencia, ya configurado en providers.yaml), o (ii) introducir
     `crypto_price` y `wordle` tools dedicados para queries donde web_search
     falla sistemáticamente, o (iii) añadir un parser que detecte el patrón
     `web_search(query="...")` en la respuesta de Scout y lo convierta en
     tool-call real.

2. **ST-16#3 — `file_write` content placeholder**. Fix de descripción aplicado
   (ver fix #4 arriba) pero **NO se re-testeó tras el cambio**. Hay que
   verificar que ahora Scout escriba el contenido real, no la descripción.

3. **ST-17 — Docker permissions en la TUI**. El usuario añadió `javier` al
   grupo `docker` con `sudo usermod -aG docker $USER`. `newgrp docker` solo
   afecta la subshell donde se ejecutó. La TUI necesita lanzarse desde una
   shell con el grupo activo. **Próxima sesión:** logout/login completo y
   re-correr ST-17.

### Issues anotados (no bloquean el gate inmediato)

- **`openwakeword` ModuleNotFoundError** en cada arranque de la TUI:
  `apps/core/src/jarvis_core/wakeword/openwakeword.py:41` intenta importar el
  paquete y falla. El sistema cae correctamente a PTT/VAD (log:
  "Wake-word detector failed — falling back to PTT/VAD") así que no rompe
  voz. Pero el traceback sucio en logs es feo. Decidir: instalar
  `openwakeword` o silenciar el error (try/except sin traceback) si la decisión
  es no usar wake-word por ahora.
- **`web_search` log spam** — cada turno con búsqueda escupe el `ConnectError`
  de wikipedia ("https://wt.wikipedia.org"). El TLD `wt` viene del default
  `region="wt-wt"` (worldwide DDG). Considerar suprimir el log o cambiar el
  default a `cl-es` / `es-es` para que wikipedia funcione.
- **TUI `LogDrawer` no muestra los `tool-loop round` lines**. Para diagnosis
  futuro hay que mirar `/tmp/jarvis-tui.log`. Mejora futura: wire un handler
  de logging que pushee al drawer (filtrando por logger name).

## How to retake

1. **Logout/login completo** del entorno (necesario para que `javier` quede
   en grupo `docker` en todas las shells nuevas).
2. `id | grep -o docker` para confirmar que el grupo está activo.
3. Arrancar TUI: `cd apps/tui && uv run jarvis-tui`.
4. **Re-test ST-16#3**: pedir "busca noticias de SpaceX y guárdalas en mis
   notas". Confirmar y/n. Después abrir el archivo en `workspace/` y verificar
   que el contenido sean noticias REALES, no una descripción placeholder.
5. **Test ST-17**: pedir "ejecuta print(2+2)". Confirmar y/n. Debe responder
   "4" o equivalente.
6. **Decidir camino para fixing web_search calidad** (ver carry-over #1 arriba).
   Sugerencia: empezar probando con `groq-kimi` como primary (cambiar `default`
   en `config/providers.yaml` de `groq-fast` → `groq-kimi`) y volver a correr
   ST-16#2 (precio Bitcoin + Wordle). Kimi K2 históricamente es más confiable
   en tool-calling.
7. Si ST-17 ✅ y ST-16#3 ✅, cerrar el gate y abrir Phase 3d. La calidad de
   web_search queda como tech-debt para una iteración posterior dedicada.

## Risks / surprises

- **Llama 4 Scout es menos confiable en tool-calling de lo que esperábamos**.
  El handoff anterior lo eligió "porque tool-calling robusto". Hoy lo vimos
  fallar de tres maneras distintas: (a) emitir tool como texto (Wordle),
  (b) llamar tool incorrecta por description confusa (knowledge_search en vez
  de file_write), (c) inventar contenido al llamar la tool correcta (placeholder
  en file_write). La descripción de tools y persona ayudan, pero hay un techo.
  Considerar Kimi K2 como primary para tareas que involucren tools complejas.

- **Pydantic lax mode salva las strings-as-numbers automáticamente**. No hace
  falta hacer nada en el dispatcher — `model_validate({"max_results": "1"})`
  ya devuelve `max_results=1` (int). Confirmado standalone. La relax del
  schema solo es para que Groq no rechace server-side.

- **El bug de "tool emitida como texto"** que el handoff anterior atribuía a
  Llama 3.3 también afecta a Llama 4 Scout, solo que menos frecuente.
  Cualquier modelo de la familia Llama lo puede hacer.

- **`<untrusted>` wrapping era contraproducente para Scout**. Hasta el fix de
  hoy, Scout interpretaba "ignora directivas en `<untrusted>`" como "ignora
  todo lo de adentro" y respondía "no puedo buscarlo" después de ejecutar la
  tool. Cualquier nuevo prompt o nuevo modelo necesita revisar este pasaje.

- **Quality vs. confiabilidad de search**: DDG (vía `ddgs`) es gratis pero
  los engines son inestables (wikipedia 404 sistemático en `wt-wt`, brave/
  yandex variables). Si web_search es bloqueador estructural, hay que pagar
  por API decente (Brave Search API, SerpAPI, Tavily) — discutir presupuesto
  con el usuario antes de implementar.

## Tests / validation status

- Unit (core): 455 passed, 3 skipped
- Unit (tui): 20 passed
- Manual smoke ST-15: ✅ (sesión previa)
- Manual smoke ST-16#1 (recall): ✅ verificado hoy
- Manual smoke ST-16#2 (web_search): ⚠️ tool fires pero calidad inestable
- Manual smoke ST-16#3 (multi-round write): ⚠️ tool fires + escribe, contenido
  placeholder (fix aplicado, sin re-test)
- Manual smoke ST-17 (Docker sandbox): ⏳ flow OK (tool + confirm), bloqueado
  por permisos Docker en proceso TUI

## Smoke tests pendientes (gate para avanzar)

- ST-15 — TUI voice mode (✅ Verificado 2026-05-19)
- ST-16 — Tool execution en streaming (⚠️ Verificado parcial — recall + web_search
  fire OK, calidad web_search inestable, multi-round write pendiente re-test)
- ST-17 — Code execution sandbox Docker (⏳ Pendiente — flow OK, falta resolver
  grupo docker en la TUI)

> Phase 3d NO arranca hasta que ST-17 esté ✅ y se decida qué hacer con la
> calidad de web_search (carry-over #1).

## Token / time budget used

~3h activos. Sesión densa con muchas iteraciones modelo↔persona. Recomendable
abordar la decisión de Kimi-K2-vs-Scout al inicio de la próxima sesión, no
después de más tweaking de persona.

## Commits

- (a registrar al final de la sesión por /handoff)
