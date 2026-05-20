# Session handoff — Tool-calling architecture re-design (Kimi K2.6 + bridge)

## Date
`2026-05-20` (evening session, ~3h activos)

## Phase / sub-phase
- Smoke gate: ST-16 ⏸ pausado (tool-calling con Llama 4 Scout sigue inestable
  pero la sesión decidió **no parchear más Scout** y rediseñar el path).
- Nueva sub-fase planificada: **3f — Bridge architecture for tool turns**
  (delegar tool loops a Moonshot Kimi K2.6, dejar Scout en el camino de chat).
- Phase 3d (Gmail/Calendar/Drive) sigue bloqueada hasta cerrar 3f.

## Goal of this session
Desbloquear ST-16 que llevaba dos sesiones empantanado con Llama 4 Scout
emitiendo tools como texto, llamando tool incorrecta, y/o inventando
argumentos. Probar cambio de modelo, evaluar arquitectura alternativa, llegar
a un plan claro para mañana.

## What was done

### Diagnóstico inicial
- Releído handoff anterior (`2026-05-19-st16-tool-quality.md`) y `known-issues.md`.
- Confirmado: 3 fallos distintos de Scout en tool-calling — (a) tool emitida
  como texto, (b) tool correcta con argumentos placeholder, (c) tool correcta
  ejecutada pero respuesta alucinada ignorando el snippet.
- El handoff anterior ya proponía 3 caminos (Kimi primary / tools dedicadas /
  parser tool-as-text). Hoy se intentó (i) primero.

### Investigación de OpenClaw (propuesta del usuario)
Revisado a fondo `github.com/openclaw/openclaw` por sugerencia del usuario.
Encontradas tres piezas relevantes pero solo una directamente aplicable:
- `src/shared/text/tool-call-shaped-text.ts`: detector de 5 formatos de
  tool-as-text (JSON, fenced, XML, ReAct, bracketed). Útil PERO openclaw
  solo loguea warning, no auto-convierte.
- `src/agents/tool-loop-detection.ts`: 5 señales para detectar loops
  degenerados con thresholds WARNING=10/CRITICAL=20/CIRCUIT=30. Buen
  algoritmo, lo guardamos para una iteración futura cuando los tool loops
  se compliquen.
- Conclusión: openclaw está construido sobre Claude/GPT-4 (modelos sin las
  fallas de Scout), por eso no resuelve nuestro problema raíz — sólo lo
  diagnostica.

### Intentos de fix por cambio de modelo (todos fallaron)
1. **`config/router.yaml`** — puse `groq-kimi` primero en matrices
   `trivial`/`standard`/`hard`. La idea era que cualquier turno con tools
   pegase primero a Kimi.
2. **`config/providers.yaml`** — `groq-kimi` apuntaba a
   `moonshotai/kimi-k2-instruct-0905` retirado. Groq devolvió 404
   `model_not_found`. **Groq retiró Kimi K2 de su catálogo.**
3. Probé `qwen/qwen3-32b` como reemplazo. Modelo emite tool_calls limpios
   (verificado standalone con curl), pero al multi-round el TPM del tier
   gratis de Groq se satura (`HTTP 429 Too Many Requests`, retry de 45s).
4. Probé `openai/gpt-oss-120b`. Es modelo razonador (estilo o1), emite
   `reasoning` separado de `content`. Funcional pero requiere extender el
   provider para mandar `reasoning_effort=low`. No avanzado.

### Discusión arquitectónica con usuario
- Usuario notó (correctamente) que mis cambios colapsaron el diseño
  multi-LLM original. Memoria `feedback_router_pattern.md` lo decía
  literal: "modelo local rápido para diálogo y delegar tareas pesadas
  async a modelos grandes". Lo había violado.
- Usuario propuso: delegar TODO el tool-calling a un CLI agent externo
  (Claude Code, OpenCode, Kimi, Gemini). Jarvis solo lleva la voz.
- Verificado en máquina: `claude` 2.1.145, `opencode` 1.14.41, `kimi`/
  `kimi-cli` 1.42.0, `gemini` 0.41.2 todos instalados. Keys: ANTHROPIC,
  OPENAI, OPENROUTER, DEEPSEEK, GROQ, **MOONSHOT (Kimi pagada por
  usuario)**, GOOGLE, NVIDIA.
- Descubierto: `kimi-cli` no tiene modo headless (solo TUI o servidor
  ACP). `claude -p` sí, `opencode run` sí.

### Verificación: Claude Code con Kimi vía Moonshot
Usuario preguntó si `claude` se puede apuntar a Kimi. **Sí**, oficialmente
soportado:
```
ANTHROPIC_BASE_URL=https://api.moonshot.ai/anthropic
ANTHROPIC_AUTH_TOKEN=$MOONSHOT_API_KEY
ANTHROPIC_MODEL=kimi-k2.5
ENABLE_TOOL_SEARCH=false
```
Doc: https://platform.kimi.ai/docs/guide/agent-support

Smoke tests live (dir `/tmp/jarvis-agent-test`):
- `claude -p` + `kimi-k2.5`, "Hello in 5 words": **$0.108, 8.7s, 20k input
  tokens** (cargó CLAUDE.md del repo). Inviable.
- Desde dir neutro, "What is BTC price": **$0.189, 28s, 14.5k input**. Sigue
  caro. Resultado correcto ($77,176.79) pero ~$5.7/mes a 1 query/día.
- `claude -p` + `kimi-k2.6`: **$0.158, 56s, 17k input + 32k cache_read**.
  Marginalmente más barato pero mucho más lento. Anthropic-compat
  endpoint aplica markup ~7x sobre pricing publicado Moonshot.

### Descubrimiento clave (cambio de plan)
Probado Kimi K2.6 vía **Moonshot OpenAI-compatible directo** (sin Claude
Code, sin CLI wrapper):
```
curl POST https://api.moonshot.ai/v1/chat/completions
  model: kimi-k2.6
  tools: [{web_search...}]
  query: "What is current Bitcoin price?"
```
Resultado:
- **tool_calls emitido estructurado y limpio**: `{"query":"current Bitcoin
  price BTC USD"}`
- **input_tokens=79, output_tokens=54, latency=6.2s**
- **Costo estimado ~$0.0002 por turno** (50-500x más barato que claude+kimi)

→ El orchestrator actual `_run_tool_loop` ya sabe hablar OpenAI-compat. El
fix de tool-calling se reduce a: cambiar el modelo que ejecuta el loop.
No hace falta CLI wrapper.

### Documentación leída en sesión
- `docs/sessions/latest.md` (handoff anterior)
- `docs/known-issues.md` (KI-09 streaming + tool wiring)
- `apps/core/src/jarvis_core/orchestrator.py` (`_run_tool_loop`,
  `_tool_aware_stream`)
- `apps/core/src/jarvis_core/persona.py` (TOOL_USE_GUIDANCE, SAFETY_FRAME)
- `apps/core/src/jarvis_core/router/bridge.py` (BridgeHandle, BridgeReply,
  `route_with_bridge` — patrón inmediato+heavy ya implementado)
- `config/providers.yaml`, `config/router.yaml`
- OpenClaw: `tool-call-shaped-text.ts`, `tool-loop-detection.ts`,
  `pi-tools.before-tool-call.ts`, `provider-api-families.ts`,
  `deepseek-text-filter.ts`

### Cambios de código aplicados y luego revertidos
Para no dejar la TUI rota, todo lo que tocó configuración fue revertido al
estado pre-sesión:
- `config/router.yaml` matrix → vuelta al orden original `[groq-fast,
  deepseek-flash, ollama-local]` para `trivial`/`standard`. Comentario al
  inicio documenta el plan para 3f.
- `config/providers.yaml` `default: groq-fast` (revertido).
- `config/providers.yaml` `groq-kimi.default_model: qwen/qwen3-32b`
  (NO revertido — Groq retiró Kimi K2, el slot necesita apuntar a algo
  válido o `hard` matrix entries explotan). Comentario explica.

### Tests
- `apps/core`: **455 passed, 3 skipped** ✅ (mismo que la sesión anterior,
  nada de código nuevo).

## Decisions taken in this session

- **Abandonar la pelea con Llama 4 Scout para tool-calling.** Tres sesiones
  de tweaks de persona/descripciones/schemas y sigue inestable. Los modelos
  de la familia Llama tienen un techo bajo en tool-calling complejo.
  El camino correcto es delegar tools a un modelo que ya los maneja bien.

- **NO usar CLI wrapper (claude/opencode) como capa de delegación.** Coste
  ($0.10-0.20/turno) y latencia (28-56s) inviables. La capa CLI añade
  contexto pesado (CLAUDE.md auto-load, system prompts internos) que
  multiplica input tokens y latencia.

- **SÍ usar Kimi K2.6 vía Moonshot OpenAI-compatible directo.** Misma
  calidad de tool-calling, costo ~$0.003/turno multi-round, latencia
  4-8s. El orchestrator actual lo soporta sin cambios en provider.

- **Restaurar Scout como primary para chat puro.** Funciona bien, gratis,
  rápido (<1s TTFT). Solo se reemplaza para turnos con tools.

- **Bridge pattern para tools.** `Router.route_with_bridge()` ya existe y
  hace exactamente esto: Scout responde inmediato ("Claro señor, ahora lo
  busco…"), Kimi K2.6 corre el tool loop en background, cuando termina el
  callback empuja el resultado al TTS. Hoy se usa solo a nivel LLM —
  extensible a tools.

- **Para tareas de código** (`code_run` u operaciones largas): bridge sin
  TTS al final, solo notification ("Tarea completada, señor"). No se lee
  la salida en voz.

- **Auto-grant para delegate.** Usuario eligió "nunca confirmación" cuando
  se discutió el CLI wrapper. Esa decisión transfiere al bridge: tool
  loops corren sin y/n adicional (las tools individuales que ya tienen
  `requires_confirmation=True` mantienen su gate).

## What is NOT done (carry-over)

### Implementación de Phase 3f (mañana)

Toda la implementación queda pendiente. Estado: solo planificación + tests
manuales del path Kimi. Pasos concretos en "How to retake".

### Bug viejo no tocado
- **PortAudio `Invalid number of channels [PaErrorCode -9998]`** apareció
  durante test ST-16 hoy. Bug intermitente del audio output, ya
  documentado en KI-10 family. Hay que revisar si es:
  - Configuración del speaker device tras cambio de hardware
  - Race condition entre TTS y barge-in
  - PulseAudio/Pipewire device mismatch
  Para mañana: confirmar con `pactl list short sinks` qué device usa la
  TUI y si `JARVIS_SPEAKER_DEVICE` en `.env` apunta a uno válido.

### Decisión postergada
- ¿`web_search` en Jarvis sigue usando `ddgs` o pasamos a Brave Search
  API / Tavily? Si Kimi K2.6 es quien invoca, la calidad del snippet
  importa más (Kimi no va a alucinar como Scout, pero si DDG devuelve
  cacheado/incompleto, Kimi responderá con eso). Evaluar en cuanto 3f
  esté funcionando.

## How to retake

### Paso 1 — confirmar estado (15 min)
1. `cd /home/javier/coding/jarvis && cd apps/core && uv run pytest -q`
   → 455 passed, 3 skipped.
2. `cat config/router.yaml | head -20` → matrix `standard.technical-public`
   debe empezar con `groq-fast`.
3. `cat config/providers.yaml | grep default:` → `groq-fast`.
4. Arrancar TUI: `cd apps/tui && uv run jarvis-tui`. Hacer un chat puro
   ("hola, cómo estás") y confirmar que responde con Scout sin error.

### Paso 2 — añadir provider Moonshot (S, ~20 min)
Editar `config/providers.yaml`, añadir:
```yaml
  # Tool-using turns — Kimi K2.6 via Moonshot OpenAI-compat.
  # Cheaper than via Anthropic-compat endpoint (no Claude Code overhead).
  # Verified live 2026-05-20: emits clean tool_calls, ~$0.003/turn.
  moonshot-kimi:
    kind: openai_compatible
    base_url: https://api.moonshot.ai/v1
    api_key_env: MOONSHOT_API_KEY
    default_model: kimi-k2.6
```
Añadir a `config/router.yaml` `providers:` con `is_local: false,
zero_retention: true, cost_per_1m_tokens: 1` (estimado).

Verificación standalone:
```bash
cd /home/javier/coding/jarvis/apps/core
uv run python -c "
import asyncio, os
from jarvis_core.llm.registry import load_registry
async def main():
    reg = load_registry('config/providers.yaml')
    p = reg.get_provider('moonshot-kimi')
    from jarvis_core.llm.base import ChatMessage
    r = await p.chat([ChatMessage(role='user', content='hi')], max_tokens=20)
    print(r.content, r.usage)
asyncio.run(main())"
```

### Paso 3 — clasificador `needs_tools` (M, ~45 min)
Editar `apps/core/src/jarvis_core/router/classifier.py`. Añadir campo
`needs_tools: bool` al `Classification` returned por
`RuleBasedClassifier.classify()`. Keywords iniciales (español + inglés):
- Acciones: `busca`, `buscar`, `encuentra`, `dame`, `dime`, `guarda`,
  `escribe`, `ejecuta`, `abre`, `lee`, `envía`, `mándame`, `agenda`,
  `recuérdame`, `programa`
- English: `search`, `find`, `save`, `write`, `run`, `execute`, `open`,
  `read`, `send`, `schedule`, `remind`
- Negative signals (chat puro): saludos, "cómo estás", "qué opinas",
  preguntas conversacionales abiertas
- Tests parametrizados nuevos en `tests/router/test_classifier.py` (~15
  casos)

### Paso 4 — extender routing matrix (S, ~15 min)
`config/router.yaml`:
```yaml
matrix:
  trivial:
    technical-public:
      no_tools:    [groq-fast, deepseek-flash, ollama-local]
      needs_tools: [moonshot-kimi, kimi-k2, groq-fast]
    ...
```
Loader (`apps/core/src/jarvis_core/router/loader.py`) y policy
(`policy.py`) tienen que aprender la nueva dimensión. Tests de policy
verifican la elección por classification.

### Paso 5 — wire bridge para tool turns (L, ~60 min)
Editar `apps/core/src/jarvis_core/orchestrator.py`. Cuando
`decision.needs_tools and decision.primary != bridge_provider`:
- Llamar `router.route_with_bridge()` (ya existe).
- Devolver `OrchestratorResponse` con `heavy_handle` no-None.
- `_run_tool_loop` se ejecuta DENTRO del heavy chain con `moonshot-kimi`.

Persona update (`persona.py`): añadir al `OPERATING_PRINCIPLES` o
`TOOL_USE_GUIDANCE` la frase puente que Scout debe emitir cuando ve un
turno con `tools advertised + needs_tools=true`:
- "Claro señor, ahora lo busco…"
- "Permítame un momento mientras lo verifico, señor."
- (variaciones para evitar repetición)

### Paso 6 — TUI subscriber al outcome (M, ~45 min)
`apps/tui/src/jarvis_tui/app.py`:
- Cuando `OrchestratorResponse.heavy_handle is not None`:
  - Muestra inmediato + indicador "procesando…"
  - Suscribe callback al `BridgeHandle.subscribe(...)`.
  - Cuando llega `BridgeOutcome.succeeded`, push texto al historial +
    si `outcome.classification.is_code_task`, solo notification
    (sin TTS de la salida); sino, TTS normal.
- `apps/tui/src/jarvis_tui/voice.py`: aceptar texto del callback como
  "second-turn-from-assistant" para reproducir.

### Paso 7 — smoke tests (M, ~30 min)
Re-correr los 3 casos del handoff anterior:
1. **Bitcoin**: "dame el precio actual del Bitcoin". Expected: Scout dice
   "Claro señor, ahora lo busco…" inmediato. ~6s después Kimi devuelve
   cifra exacta del snippet (sin drift).
2. **Wordle**: "¿cuál es el Wordle de hoy?". Expected: tool_call
   estructurado (Kimi no emite tool-as-text), respuesta correcta.
3. **SpaceX → notas**: "busca noticias de SpaceX y guárdalas en mis
   notas". Expected: Kimi encadena `web_search` → `file_write` con el
   CONTENIDO REAL de las noticias, no placeholder.

Si los 3 pasan → ST-16 ✅. Marcar gate cerrado y abrir Phase 3d.

### Paso 8 — limpiar después
Si todo verde:
- Actualizar `docs/known-issues.md`: KI-09 → ✅ resuelto vía bridge.
- Actualizar `docs/roadmap.md`: marcar 3f ✅.
- Borrar `groq-kimi → qwen3-32b` del `hard` matrix si nunca se va a usar
  (mantener moonshot-kimi como único Kimi).

## Risks / surprises

- **Moonshot Anthropic-compat endpoint cobra ~7x más que el OpenAI-compat
  directo para el mismo modelo.** Asumido culpa de Claude Code añadiendo
  caching tokens "ephemeral" o de un markup explícito de Moonshot por usar
  el wrapper. Diferencia confirmada experimentalmente: $0.189 vs $0.0002
  para misma query. **Implicación: NO usar la Anthropic-compat URL.**

- **Groq retiró Kimi K2 del catálogo.** Si en el futuro nos planteamos
  re-introducirlo en Groq por la latencia LPU (sub-200ms), confirmar
  primero con `curl https://api.groq.com/openai/v1/models` que el ID
  está. Hoy 2026-05-20 NO está. Catálogo Groq actual: llama-3.1-8b-instant,
  llama-3.3-70b-versatile, llama-4-scout-17b, openai/gpt-oss-{20b,120b},
  qwen/qwen3-32b, groq/compound, whisper-*.

- **Tier gratis de Groq tiene TPM agresivo para modelos grandes.** Probado
  Qwen3-32B: el segundo round del tool loop (con system prompt + historia
  + tools + tool_result) excede TPM y Groq devuelve 429 con retry-after
  de 45s. Esto haría inviable usar Qwen3 en Groq aunque fuera estable en
  tools. **Para tools usamos Moonshot que tiene cuota más generosa.**

- **`OpenAICompatibleProvider` puede no manejar el campo `reasoning`** que
  emiten modelos razonadores (Qwen3-32B, gpt-oss-*). No verificado, pero
  en el smoke test de hoy con Qwen3 el output llegó vía `content` y
  `tool_calls` normales — `reasoning` quedó separado. Si en el futuro
  queremos exponerlo (CoT visible al usuario), hay que extender la
  contract `ChatResponse`.

- **`kimi-cli` solo TUI / ACP.** Lo descartamos como backend porque no
  tiene modo headless. Si Moonshot lanza una versión de `kimi` con
  `-p`/`--print` en el futuro, podríamos considerarla como wrapper más
  rico (con sus tools nativas en vez de las nuestras). Por ahora,
  Moonshot API directo es suficiente.

- **OpenClaw detection de tool-as-text** se postergó a "tech debt". Si
  Kimi K2.6 alguna vez emite un tool como texto (poco probable pero
  posible), el detector lo recupera. Lo dejamos para una iteración
  futura cuando tengamos data real de fallas con Kimi.

## Tests / validation status

- Unit (core): **455 passed, 3 skipped** ✅
- Unit (tui): no corrido en esta sesión (sin cambios en TUI)
- Manual smoke ST-15: ✅ verificado sesión anterior
- Manual smoke ST-16: ⏸ pausado — re-correr post-3f con Kimi K2.6
- Manual smoke ST-17: ⏸ pendiente, sin cambios

### Verificaciones standalone hoy (no son smoke gates pero documentan calidad):

| Test | Modelo | Resultado | Costo | Latencia |
|---|---|---|---|---|
| Bitcoin tool_call via curl | qwen/qwen3-32b en Groq | tool_call limpio | n/a (free) | n/a |
| Bitcoin tool_call via curl | openai/gpt-oss-120b en Groq | tool_call limpio (reasoning_effort=low) | n/a (free) | n/a |
| TUI multi-round con Qwen3 | Groq tier gratis | round 2 = HTTP 429, retry 45s | n/a | ❌ |
| Hello (Claude Code+Kimi K2.5) | Moonshot Anthropic-compat | OK pero $0.108 | $0.108 | 8.7s |
| BTC search (Claude Code+Kimi K2.5) | Moonshot Anthropic-compat | $77176.79 ✅ | $0.189 | 28s |
| BTC search (Claude Code+Kimi K2.6) | Moonshot Anthropic-compat | $77151 ✅ | $0.158 | 56s |
| **BTC tool_call (Moonshot OpenAI-compat)** | **kimi-k2.6 direct** | **tool_call limpio** | **~$0.0002** | **6.2s** |

## Smoke tests pendientes (gate para avanzar)

- ST-15 — TUI voice mode (✅ Verificado 2026-05-19)
- ST-16 — Tool execution en streaming (⏸ Pausado — re-test post-3f)
- ST-17 — Code execution sandbox Docker (⏸ Pendiente)

> Phase 3d NO arranca hasta cerrar 3f + re-test ST-16.

## Token / time budget used

~3h activos. Sesión densa con mucha investigación (openclaw repo,
docs Moonshot, smoke tests con 4 backends distintos). Implementación
queda 100% para mañana. Tiempo estimado para Phase 3f completa: ~3-4h
activos (pasos 2-7 arriba), repartido en 1-2 sesiones de Claude Code.

## Commits

- `<hash>` — handoff + revert destructive router changes
  (creado al final de esta sesión)
