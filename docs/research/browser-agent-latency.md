# Research — How agent-browsers stay fast (latency optimization)

> Investigación 2026-06-27 (pedido de Javier tras validar que Gmail abre, pero "abrir el primer
> mensaje se demora un poco"). Objetivo: entender cómo los agent-browsers modernos recortan latencia
> y traducirlo a un plan concreto para nuestro stack. Relacionado con [[KI-25]].

## TL;DR para nuestro caso

Nuestra latencia al "abrir y leer el primer correo" la dominan los **round-trips al LLM** en el
tool-loop: cada acción de navegador (open → snapshot → click → read) es **una llamada al modelo**
(~2-3s a opencode-kimi). El backend (BrowserOS) ya es rápido; el cuello es **cuántas veces
llamamos al modelo y cuántos tokens le mandamos cada vez**. Toda la literatura coincide: **DOM/árbol
de accesibilidad > screenshots**, y la palanca #1 es **reducir pasos y tokens por paso**.

Las tres mejoras de mayor impacto y bajo riesgo para nosotros (detalle abajo):
1. **Devolver el snapshot que `navigate` ya produce** desde `browser_open`/`browser_click` →
   elimina un round-trip completo por acción (el modelo no tiene que llamar `browser_snapshot`).
2. **Modelo más rápido para los pasos mecánicos** del tool-loop (clicks), reservando el modelo
   bueno para la redacción final.
3. **Orden KV-cache-friendly**: historial estable primero, snapshot volátil al final.

## Cómo lo hacen los demás (hallazgos)

### 1. DOM / árbol de accesibilidad, no screenshots
- Cada screenshot añade **~0.8s** de latencia de inferencia (el encoder de imagen) y muchísimos
  tokens. Un formulario que un agente de visión llena en >1 min, con control por DOM se llena en
  ~1s. Una tarea de 30 pasos: 2-3 min (visión) vs segundos (DOM).
- El árbol de accesibilidad da una vista **semántica y de pocos tokens**: ~200-400 tokens/snapshot
  estructurado vs miles para DOM crudo/screenshot.
- **Nosotros ya estamos en el camino rápido**: BrowserOS `snapshot` devuelve árbol de accesibilidad
  con refs `[ref=eN]`; no usamos screenshots. ✅

### 2. Reducir round-trips al LLM (la palanca principal)
- "Cada navegación/acción **añade un snapshot** al contexto" → minimizar navegaciones y colapsar
  el ciclo ver→actuar.
- browser-use (el agente más rápido medido: **~3s/paso, 68s/tarea**, 3-4x más rápido que Gemini
  Computer Use y Claude Sonnet) lo logra con:
  - **KV-cache**: ponen el **historial del agente ANTES del estado del navegador** en el prompt,
    así el prefijo (historial) hace cache-hit y solo el snapshot fresco al final invalida cache.
  - **`extract` consulta el DOM como markdown** y pide *dato concreto* ("¿cuál es el precio?") en
    vez de volcar 20k tokens de página.
  - **Acciones con nombres terse (~10-15 tokens)**: los **tokens de salida cuestan ~215x** más
    tiempo que los de entrada, así que minimizan lo que el modelo genera.
  - **Screenshots selectivos**: solo cuando el árbol no basta.

### 3. Reducir tokens por paso
- Mantener **solo el snapshot más reciente** en contexto (descartar los viejos) → tokens del estado
  de página **constantes** sin importar la duración. **Nosotros ya lo hacemos** (`_prune_stale_snapshots`). ✅
- Tras el primer scan, **mandar solo las regiones que cambiaron** (BrowserOS expone `diff`) →
  hasta **−90% tokens/paso**.
- **Buscar sin volcar la página**: BrowserOS expone `grep` (regex sobre el snapshot, devuelve las
  líneas que matchean **conservando su `[ref=eN]`**). Para "abre el último correo de X" esto evita
  mandar los 5k+ chars de la bandeja entera.
- Cap de tamaño de snapshot + trimming inteligente (p.ej. tope 50k chars). Nosotros capamos a 16k.

### 4. Modelo y orquestación
- **Modelo más barato/rápido** para la tarea mecánica baja costo/latencia mucho (ej. Haiku ~68%
  más barato que el modelo grande para la misma tarea de browser). Para *pasos de navegador* no
  hace falta el modelo más listo; sí para planificar/redactar.
- Tri-agente (planner/generator/healer) y **tools reutilizables minadas offline** (encapsular
  funcionalidad del sitio con schema validado / operaciones a nivel URL) → **1.3-1.4x menos pasos**
  y +10-30% éxito. Encaja con la feature futura de Javier
  [[project_api_first_browser_fallback_autoupgrade]].
- **Persistencia de sesión** (`storageState`/perfil persistente) para no re-autenticar. **Nosotros
  ya usamos perfil persistente** (`data/browser-profile/`). ✅

## Plan concreto para Jarvis (priorizado)

> A discutir antes de implementar (regla del repo). Ninguno implementado aún en esta sesión.

1. ✅ **HECHO (2026-06-27) — Colapsar el ciclo ver→actuar reusando el snapshot de `navigate`/`act`**
   *(mayor impacto, bajo riesgo)*. `browser_open` y `browser_click` ahora devuelven el snapshot
   fresco inline (`session.format_page_view`, untrusted+capado); el pruning de KI-25 se extendió a
   esas tools (`_SNAPSHOT_TOOLS`). El modelo clica sin `browser_snapshot` intermedio → de ~5 a ~3
   rounds para "abre y lee". Verificado end-to-end vivo. Cada round ahorrado ≈ 2-3s.
2. **Tool de búsqueda surgical: exponer `grep`** como `browser_grep(pattern)` (o usarlo internamente
   en `browser_open` cuando el intent trae un término) → el modelo localiza "el último correo de
   Banco X" sin volcar la bandeja. Menos tokens/round = menos prefill = más rápido.
3. **Modelo rápido para el tool-loop de navegador.** Hoy enrutamos los action turns por
   `tools_primary` (opencode-kimi, modelo grande). Probar minimax-m3 (ya en el stack, rápido) para
   los **pasos mecánicos** y dejar kimi solo para el cierre/redacción. **Validar que no abandone la
   tarea** (Groq-scout/Gemini-flash la abandonaban — ver [[KI-25]] benchmark).
4. **Orden KV-cache-friendly**: asegurar que el system/persona + historial van **antes** y el
   snapshot volátil **al final** del array de mensajes, para maximizar cache-hits entre rounds.
   Verificar el ensamblado en `orchestrator`.
5. **Narración de progreso** (`narrate` ya existe en las tools) para que no se *perciba* colgado
   mientras corren los rounds — mejora subjetiva aunque no baje la latencia real.
6. **(Futuro) Operaciones a nivel URL / tools reutilizables por sitio** (Gmail: abrir un mensaje por
   URL evita clicks) → menos pasos. Es el caso degenerado de
   [[project_api_first_browser_fallback_autoupgrade]].

## Fuentes
- browser-use — *Speed Matters: How Browser Use Achieves the Fastest Agent Execution*:
  https://browser-use.com/posts/speed-matters
- Playwright MCP (morphllm) — token/latency levers:
  https://www.morphllm.com/playwright-mcp
- *Revisiting Observation Reduction for Web Agents* (arXiv):
  https://arxiv.org/html/2604.01535
- *Building Browser Agents: Architecture, Security, and Practical Solutions* (arXiv 2511.19477):
  https://arxiv.org/pdf/2511.19477
- rtrvr.ai — *DOM Intelligence Architecture: Why Screenshots Reduce Performance*:
  https://www.rtrvr.ai/blog/dom-intelligence-architecture
- *WALT: Web Agents that Learn Tools* (arXiv 2510.01524): https://arxiv.org/html/2510.01524
