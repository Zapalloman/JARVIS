# JARVIS — Diagnóstico y plan (10 oct 2026)

Revisé el handoff de GPT, tu copia local en el Mac (`~/JARVIS`, con los commits de septiembre y los 15 archivos sin commit) y la corrí en un entorno limpio: tests, mypy y ruff. No cambié código.

## 1. Resumen en 30 segundos

1. **Tu trabajo de septiembre solo existe en tu Mac.** GitHub está en `e31a7dd` (12 ago). Tu `main` local va **25 commits adelante** y además hay 15 archivos sin commit. Si el disco falla, se pierde un mes de trabajo. Es lo primero que hay que arreglar.
2. **Lo pendiente de GPT vale la pena cerrarlo, pero no seguir por ese camino.** El bloque está casi listo: es cerrarlo, subirlo y pasar a otra cosa. Lo que no conviene es seguir el backlog de GPT, que es agregar reglas a mano para cada frase ("el último", "el anterior", "el siguiente"…). Ese camino no termina nunca.
3. **Creo que la causa principal de que "confunda lo que le pides" es el modelo, no el código.** Tu `.env` tiene `JARVIS_STRICT_LOCAL_FOR_PERSONAL=true` y el modelo local es `qwen2.5:3b`. Así, todo lo personal (correo, cuentas) termina en un modelo de 3B que en la propia evaluación sacó **0/6** en el navegador. El 16/16 que reporta GPT se hizo con un modelo cloud y una página sintética, no con tu configuración real. *(Lo deduje leyendo la config y el router. Hay que confirmarlo con un log de un turno real.)*
4. **La arquitectura se fue llenando de parches.** Hay unas 8 capas distintas que deciden "qué quiere el usuario" antes de que el modelo vea la petición. Cada bug se arregló sumando una capa más, y `orchestrator.py` ya tiene 1.948 líneas.

## 2. Lo que verifiqué

| Qué | Resultado |
|---|---|
| Tests core (con el trabajo pendiente aplicado) | **1.045 pasan**, 7 omitidos, 5 fallan. Los 5 fallos son del entorno: 4 necesitan el modelo de embeddings, que no se pudo descargar en mi contenedor, y 1 es un alias de apps de macOS probado en Linux. Conviene confirmarlo en tu Mac. |
| mypy core | 44 errores. Incluye los **6 nuevos** que menciona el handoff (`tests/llm/test_openai_compatible_provider.py:179-227`). Confirmado. |
| ruff (repo completo) | 14 errores previos, 5 se corrigen solos con `--fix`. |
| Bug del evaluador que menciona GPT | **Confirmado.** En `scripts/evaluate_browser.py:533`, un caso negativo "pasa" si el estado no es `completed`, así que un error del proveedor cuenta como acierto. |
| Push a GitHub | No hay. `origin/main..main` = 25 commits. |

El trabajo de GPT es técnicamente correcto y cuidadoso: contratos claros, tests y privacidad respetada. El problema es la dirección que tomó, no la calidad del código.

## 3. Problemas de fondo (ordenados por impacto)

### 3.1 Modelo débil justo donde más importa
- Las tareas personales con strict-local van a `ollama-local` → `qwen2.5:3b` (`config/providers.yaml:106`).
- Un turno de navegador manda unos **12 KB de system prompt** (persona + reglas + directiva de browser) más ~20 schemas de tools y varios mensajes de sistema extra. Para un 3B eso es demasiado: se confunde, inventa refs y agota las rondas.
- Desde agosto tu hub es un **M4 Pro con 24 GB** (ADR 0002 actualizado). Puede correr un modelo local bastante mejor: Qwen3 14B, o un MoE tipo 30B-A3B si la RAM alcanza junto con la voz. La config sigue con el 3B pensado para la GTX 1650 de 4 GB.

### 3.2 Demasiados "decisores" de intención
Antes de que el LLM vea la petición, pasa por: `extract_override` → `memory_request` → clasificador por reglas → clasificador semántico kNN (213 frases) → detector kNN de intención de navegador (122 frases) → `select_modality` con cues por substring y sesión "pegajosa" → `TurnIntent` con regex ES/EN → rama realtime/CLI → rama bridge. Además el código detecta modo navegador buscando el string `"SUPERVISED_BROWSER"` dentro de los mensajes (`orchestrator.py`, `_run_tool_loop`).

Los known-issues KI-20, 26, 27, 28, 29 y 42 vienen todos de lo mismo: una capa decide mal y la siguiente lo parcha. **Un modelo con buen tool-calling y un prompt corto resuelve casi todo eso solo.** Lo determinista debería quedarse únicamente en lo que de verdad lo necesita: política de privacidad, confirmaciones, negaciones explícitas y verificación de resultados.

### 3.3 Cuatro cerebros en vez de uno
CLI, gateway, TUI y host construyen cada uno su propio `Orchestrator` (`cli.py:310`, `gateway/runtime.py:83`, `tui/app.py:669`, `host-client/main.py:246`). El estado del navegador, las pestañas y la tarea vive dentro de cada proceso. Por eso hay diferencias de tools entre clientes, bugs que aparecen en uno y no en otro, y el 24/7 es difícil. GPT lo dejó en el puesto 5. Yo lo subiría, porque simplifica todo lo demás.

### 3.4 `orchestrator.py` es un nudo
- 1.948 líneas. `process_text` tiene ~280 líneas y `begin_stream` repite casi el mismo ensamblado de contexto y routing.
- Lógica específica del navegador (atajos de abrir/leer, mensajes en español hardcodeados, timeouts) metida en el orquestador genérico.
- Imports dentro de funciones y ramas muertas (`if tool_schemas and (True)`).

### 3.5 Más documentación que producto
Hay ~100 handoffs en `docs/sessions/`, `known-issues.md` con 908 líneas, `roadmap.md` con 920 y el índice del proyecto en JSON. `architecture.md` dice "v0.2, Phase 3 next" (mayo), y `CLAUDE.md` todavía habla de GTX 1650 y systemd. Cada sesión gasta mucho tiempo leyendo y escribiendo docs, y los docs viejos confunden a la IA que trabaje después (le pasó a GPT).

### 3.6 Privacidad declarada pero no verificada
Todos los proveedores cloud de `config/router.yaml` tienen `zero_retention: true`. GPT mismo anotó que eso no se validó contractualmente. Si el router se fía de ese flag, la política de privacidad puede estar dejando pasar más de lo que crees. Hay que marcar como `true` solo lo que esté verificado.

## 4. Plan propuesto

| # | Qué | Por qué | Tamaño |
|---|---|---|---|
| **P0** | Subir tu trabajo a GitHub: los 25 commits, más el bloque pendiente en una rama con PR | Hoy el único respaldo es tu disco | 15 min |
| **P0** | Cerrar el bloque de GPT: arreglar los 6 errores de mypy y el evaluador de negativos, correr tests, commit | Ya está hecho y testeado, sería tonto tirarlo | ~1 h |
| **P1** | **Decidir el modelo para tareas personales** y medirlo con el evaluador que ya existe (`--selection`, `--llm`) | Es la palanca más grande para "que entienda lo que pido" | 1 sesión |
| **P1** | Set de 20–30 escenarios reales tuyos (correo, YouTube, preferencias, seguimientos) con éxito/latencia p50/p95, corrido antes de cada cambio | Sin esto, cada mejora es una sensación | 1 sesión |
| **P2** | Recortar el pipeline de decisión: que el LLM con tools decida y quitar capas (cues, kNN de browser, modality pegajosa) una por una, midiendo con P1 | Elimina la fuente de la mayoría de los KI | 2–3 sesiones |
| **P2** | Prompt corto: persona mínima, tools filtradas por tarea, nada de 12 KB | Mejor precisión y menos latencia, sobre todo con modelos locales | 1 sesión |
| **P3** | Un solo cerebro: el gateway como único proceso; TUI, host y PWA como clientes | Una sola memoria, política y estado de navegador. Base para el 24/7 | 2–3 sesiones |
| **P3** | Partir el orquestador en etapas (contexto → decisión → ejecución → task runner de navegador), con un solo camino para stream y no-stream | Mantenible y testeable | 2 sesiones |
| **P4** | Docs: un `STATUS.md` vivo, archivar handoffs viejos, actualizar CLAUDE.md, ADR 0002/0008 y architecture | Menos ruido para ti y para cualquier IA | 1 sesión |
| **P5** | Recién ahí: tareas durables, rutinas y VPS 24/7 | Sobre una base simple salen mucho más fácil | — |

**Lo que no haría:** reescribir desde cero (hay mucho bueno: memoria cifrada, voz, BrowserOS, política), integrar Jev ahora (suma latencia de red, sin evidencia en español y sin opción local), ni seguir el backlog de 15 áreas de GPT tal cual.

## 5. Decisión que necesito de ti para P1

Para las tareas personales (correo, cuentas) hay dos caminos:

- **A. Local más fuerte:** cambiar `qwen2.5:3b` por un modelo de 14B o un MoE en el M4 Pro. Mantiene la privacidad total. Puede costar algo de latencia y RAM. Hay que medir.
- **B. Cloud con consentimiento:** permitir un proveedor con retención cero verificada solo para tareas de navegador, con redacción. Es más rápido y preciso, pero sale de tu máquina.

Mi recomendación es probar **A primero**, porque respeta tu ADR de privacidad, y usar B solo si A no llega al nivel.

