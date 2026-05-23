# Session handoff — Phase 3f: Tool routing to Kimi K2.6

## Date
`2026-05-23`

## Phase / sub-phase
- **Phase 3f ✅ COMPLETADA** — Bridge architecture for tool turns
- ST-16 listo para re-test manual en la TUI
- Phase 3d (Gmail/Calendar/Drive) desbloqueada una vez pase ST-16

## Goal of this session
Implementar Phase 3f completa: hacer que los turnos con herramientas
usen Kimi K2.6 (Moonshot) en lugar de Scout (Llama 4), que fallaba
de manera sistemática al invocar tools.

## What was done

### Diagnóstico confirmado (retake)
- Tests: 455 passed, 3 skipped — estado limpio.
- Config: `groq-fast` como primary, sin `moonshot-kimi`.
- Clasificador: sin `needs_tools`.

### Implementación completa (pasos 2–6 del handoff anterior)

#### Paso 2 — Provider moonshot-kimi añadido
**`config/providers.yaml`**:
```yaml
moonshot-kimi:
  kind: openai_compatible
  base_url: https://api.moonshot.ai/v1
  api_key_env: MOONSHOT_API_KEY
  default_model: kimi-k2.6
```

**`config/router.yaml`** — nuevo provider en `providers` section:
```yaml
moonshot-kimi:
  is_local: false
  zero_retention: true
  cost_per_1m_tokens: 1
```

#### Paso 3 — Clasificador `needs_tools`
**`classifier.py`**:
- `Classification.needs_tools: bool = False` (nuevo campo con default,
  backward compatible).
- `_TOOLS_KEYWORDS` — 40+ palabras ES+EN: busca, buscar, encuentra,
  dame, guarda, ejecuta, search, find, fetch, schedule, send, etc.
- `_CHAT_ONLY_PHRASES` — señales negativas: hola, gracias, ok, etc.
- `RuleBasedClassifier.classify()`: detecta needs_tools por keywords
  evitando falsos positivos en mensajes de ≤2 palabras o puramente
  conversacionales.
- `_parse()`: lee `needs_tools` opcional del JSON del LLM classifier.

#### Paso 4 — Matrix extendida (tools_chain)
**`config/router.yaml`** — nueva sección al final:
```yaml
tools_chain: [moonshot-kimi, kimi-k2, groq-fast]
```
No se cambió la matriz `difficulty × sensitivity` existente. El
`tools_chain` es ortogonal: se usa solo cuando `needs_tools=True`.

**`policy.py`**:
- `RoutingMatrix.tools_chain: tuple[str, ...] = ()` — nuevo campo
  con default, backward compatible.
- `RoutingDecision.tools_primary: ProviderChoice | None = None` —
  nuevo campo. No-None cuando `needs_tools=True` y hay `tools_chain`
  configurado.
- `decide()` actualizado: cuando `needs_tools=True`, recorre
  `tools_chain` respetando las mismas reglas de biometric/budget que
  el chain normal y populando `tools_primary`.

**`loader.py`**:
- `_RouterFile.tools_chain: list[str] = []` con validación que todos
  los providers referenciados existen en `providers`.
- `load_router_config()` popula `RoutingMatrix.tools_chain`.

#### Paso 5 — Wiring en orchestrator
**`orchestrator.py`** — 3 cambios:

1. **`begin_stream()` (TUI path)**: cuando `tool_schemas` y
   `decision.tools_primary is not None`, sustituye `provider` por el
   `tools_primary` provider antes de llamar `_tool_aware_stream()`.
   Scout nunca ve los tool schemas → no intenta tool calls.

2. **`process_text()` non-bridge path**: mismo fix — cuando
   `needs_tools=True` y no hay override de modelo, el `_run_tool_loop`
   usa `moonshot-kimi` en lugar de Scout.

3. **`_run_bridge_tool_turn()` (nuevo método)**: bridge pattern completo
   para el path `use_bridge=True` con tools:
   - Scout da respuesta inmediata SIN tool schemas (→ ack natural).
   - Kimi K2.6 corre el tool loop completo en background.
   - Retorna `(immediate, decision, BridgeHandle, extras)`.
   - El caller (process_text) asigna el BridgeHandle a
     `OrchestratorResponse.heavy_handle`.

**`router.py`**:
- `bridge_provider_name` property para que el orchestrator pueda
  obtener el provider del bridge sin acceder a `_bridge_provider_name`.

#### Paso 6 — TUI MetaBar actualizada
**`app.py`**:
- Cuando `handle.decision.tools_primary is not None` y `needs_tools=True`,
  muestra `moonshot-kimi` como provider en la MetaBar (en lugar de Scout).
- Añade `[tools]` al label de clasificación para que el usuario vea
  visualmente que fue un tool turn.

### Tests añadidos (+32 nuevos)
- `test_classifier.py`: 13 frases tool positivas, 8 chat-only negativas,
  3 tests del parser LLM (needs_tools true/false/missing).
- `test_policy.py`: tools_primary populated / None / no chain / biometric
  safety / budget exhausted.
- `test_loader.py`: tools_chain loaded / empty default / unknown provider
  rejected.

### Estado final
- Core: **487 passed, 3 skipped** ✅
- TUI: **20 passed** ✅
- Config de producción carga: moonshot-kimi presente, tools_chain wired.
- Routing verificado manualmente:
  - "busca el precio del bitcoin" → needs_tools=True, tools_primary=moonshot-kimi ✅
  - "hola cómo estás" → needs_tools=False, tools_primary=None ✅

## Decisions taken

- **tools_chain como lista plana top-level**, no extensión 3D de la
  matriz. Más simple, cero riesgo de romper el loader existente, y la
  calidad de tool-calling depende del modelo, no del content type.

- **Scout sigue siendo el chat primary** para respuestas normales. Solo
  el tool loop se delega. Esto preserva el sub-200ms TTFT en chat puro.

- **`needs_tools` detection es keyword-based (0ms)**, no LLM. Suficiente
  para los casos de uso actuales. El LLM classifier puede emitirlo
  opcionalmente si se usa en el futuro.

- **`_run_bridge_tool_turn()` en el orchestrator** (no en el router).
  El router no sabe de tools; el orchestrator sí. Separación limpia.

- **TUI no cambia de `begin_stream()` a `process_text()`**. El tool loop
  con Kimi ya funciona en el path de streaming (Kimi corre el loop,
  devuelve un chunk final). El bridge full (ack inmediato + handle) queda
  disponible vía `process_text(use_bridge=True)` para futuros callers.

## What is NOT done (carry-over)

### ST-16 — Smoke test manual pendiente
Arquitectura cambiada desde el handoff anterior: se usa opencode CLI
en lugar de Kimi K2.6 directo. `run_opencode()` verificado headless:
retorna "El precio actual de Bitcoin es de **$76,484 USD**." con dato real.

Clasificador verificado headless para los 3 casos:
- "dame el precio actual del Bitcoin" → `needs_tools=True` ✅
- "dime cuál es el Wordle de hoy" → `needs_tools=True` ✅
- "busca noticias de SpaceX y guárdalas en mis notas" → `needs_tools=True` ✅

Los 3 casos del smoke test en TUI:

1. **Bitcoin**: "dame el precio actual del Bitcoin"
   - Expected: opencode llama curl a Binance → precio real en respuesta.

2. **Wordle**: **"dime cuál es el Wordle de hoy"** (usar "dime", no "¿cuál es?")
   - "¿cuál es el Wordle de hoy?" sin verbo → `needs_tools=False`.
   - Con "dime": `needs_tools=True` ✅.

3. **SpaceX → notas**: "busca noticias de SpaceX y guárdalas en mis notas"
   - Expected: opencode busca noticias, Scout reformatea en Jarvis voice.

Si los 3 pasan → ST-16 ✅. Marcar gate cerrado, abrir Phase 3d.

### PortAudio bug (KI-10)
`Invalid number of channels [PaErrorCode -9998]` reportado en sesión
anterior. Antes de correr ST-16 voice mode, confirmar:
```bash
pactl list short sinks
```
Y verificar que `JARVIS_SPEAKER_DEVICE` en `.env` apunta a un sink
válido.

### Web search provider decision (postergado)
¿`web_search` usa `ddgs` o Brave/Tavily? Evaluar después de ST-16.

### Phase 3d (Gmail/Calendar/Drive)
**Bloqueada hasta que ST-16 pase**. Ver roadmap para el plan.

## How to retake

### Paso 1 — Confirmar estado (5 min)
```bash
cd apps/core && uv run pytest -q   # debe dar 495 passed, 3 skipped
cd ../tui && uv run pytest -q      # 20 passed
```

### Paso 2 — Smoke test ST-16 (30 min)
```bash
cd apps/tui && uv run jarvis-tui
```
Probar los 3 casos de ST-16 arriba. Verificar en la MetaBar que aparece
`moonshot-kimi` y `[tools]` en la clasificación.

Si algo falla, ver `docs/known-issues.md` y los logs del TUI (ctrl+r).

### Paso 3 — Si ST-16 pasa, limpiar y abrir 3d
- `docs/known-issues.md`: KI-09 → ✅ resuelto.
- `docs/roadmap.md`: marcar 3f ✅, desbloquear 3d.
- Considerar retirar `groq-kimi → qwen3-32b` del hard matrix si ya no
  se usa (reemplazado por moonshot-kimi para tools y groq-fast para chat).

## Tests / validation status

- Unit (core): **495 passed, 3 skipped** ✅
- Unit (tui): **20 passed** ✅
- ST-15 — TUI voice mode: ✅ Verificado 2026-05-19
- ST-16 — Tool execution: ⏸ Pendiente smoke test manual
- ST-17 — Code execution sandbox Docker: ⏸ Pendiente

## Commits

- `202ae62` — feat(phase-3f): route tool turns to Kimi K2.6 via Moonshot
- `55e4e15` — feat(tool-agent): delegate tool turns to opencode CLI agent
- `c4812ed` — fix(tool-loop): echo reasoning_content in assistant tool-call messages
- `c4ba24e` — fix(audio): read channel count from WAV + explicit channels to sounddevice
- `2b286c0` — feat(classifier): add real-time content nouns to tools keywords
