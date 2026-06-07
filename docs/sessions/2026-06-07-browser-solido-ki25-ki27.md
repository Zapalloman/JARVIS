# Session handoff — "Browser sólido": KI-25 (velocidad) + KI-27 (modalidad pegajosa)

## Date
2026-06-07 (segunda sesión del día; la primera fue 3g.3 CDP + KI-26)

## Phase / sub-phase
Fase **"Browser sólido"**, Paso 2 (velocidad). **KI-25 diagnosticado y degradado**,
**KI-27 NUEVO arreglado+verificado live**. Siguiente: **Paso 3 — BrowserOS** (decidido).

## Goal of this session
Atacar el Paso 2 (velocidad del tool-loop de browser, KI-25). Terminó siendo un
diagnóstico que reorientó el problema: no era velocidad del modelo, era (a) routing
de modalidad no-pegajoso y (b) adivinanza de selectores sobre el DOM de Gmail.

## What was done

### Benchmark de modelos para action turns (KI-25) ✅
- **Nuevo script reutilizable:** `apps/core/scripts/bench_tool_models.py`. Simula un
  flujo de 3 rounds (open→extract→leer) con snapshot **sintético** (sin Chrome ni
  login), mide latencia/round + si el modelo **completa** la tarea. Resiliente
  (try/except por modelo, timeout 90s). Correr: `cd apps/core && uv run python
  scripts/bench_tool_models.py [filtro...]`.
- **Resultado (8 modelos):** el **modelo NO era el cuello**. Mismo Kimi K2.6:
  Moonshot directo **7.5s**, NIM **5.4s** (no los 16/20/30s del log live). Groq-scout
  (1.9s) y Gemini-flash (1.4s) rapidísimos pero **abandonan** la tarea. NIM
  llama/deepseek/nemotron lentos (34-62s, cola del free tier). groq-qwen3 da error
  (no soporta echo de `reasoning_content`).
- **Conclusión:** los 60s live eran el round desperdiciado de `gmail_search`
  (ya resuelto por KI-26) + snapshot real grande. Se mantiene `moonshot-kimi` al
  frente del `tools_chain`.

### ⚠️ NIM free tier DESCARTADO por privacidad (D4)
- NVIDIA NIM free (`build.nvidia.com`/`integrate.api.nvidia.com`) **graba inputs y
  entrena** con ellos; su política dice "no subas datos personales". Los action turns
  ven Gmail → **viola la regla #1 y D4**. NO es zero-retention. NO usar para datos
  personales pese a ser gratis/rápido.
- Memoria nueva: `reference_nim_privacy_no_personal_data` (+ índice MEMORY.md).

### KI-27 — Modalidad pegajosa (NUEVO, arreglado) ✅
- **Root cause:** `select_modality` (router/modality.py) decidía solo con el texto del
  turno actual; sin cue explícito ("en el navegador"), los follow-ups caían a
  `fast_api` → reaparecían `gmail_*` → el modelo reintentaba la API. Por eso "costaba
  2 veces" cada turno de seguimiento. No era el modelo perdiendo contexto, era el
  router saliendo del modo browser.
- **Fix shipped:** modalidad **sticky**. `select_modality` gana
  `active_supervised_session: bool`; si hay sesión supervisada activa y el turno es
  accionable (`needs_action_tool` o `needs_realtime`) → `supervised_browser` aunque
  falte el cue (reason "active supervised browser session (sticky)"). El chat puro
  (modality `None`, ej. "qué hora es") NO queda atrapado.
  `orchestrator._select_and_log_modality` consulta `is_session_active() and
  is_session_supervised()` y lo pasa. Cubre TUI/CLI/bridge (todos pasan por ahí).
- **Tests:** 5 nuevos en `tests/router/test_modality.py` (sticky, realtime sticky,
  no-trap chat, sin-sesión→fast_api, downgrade). Suite: **648 passed, 4 skipped**.
  Ruff limpio. Mypy: solo los 3 preexistentes (orchestrator 656/657/692, intactos).

## Verificación live (Javier, supervisado)
- **KI-26 + KI-27 confirmados:** abrir Gmail (con cue) y abrir el modal de redactar
  correo (sin cue, follow-up) fueron **directo al navegador y rápidos**. El sticky
  funcionó: los follow-ups ya no repiten cue ni caen a la API.
- **Único cuello restante:** "abrir mi último mensaje" **se demoró** — ver abajo.

## Decisiones tomadas
- **No cablear NIM** (gratis pero entrena con datos → D4). Moonshot Kimi se queda al
  frente del `tools_chain` (zero-retention, 7.5s, ~$0.0002/turn).
- **KI-25 degradado a Media:** la causa principal (round desperdiciado) ya la resolvió
  KI-26. Falta solo el snapshot estructurado.
- **El benchmark prueba que el modelo no es el cuello** → no perseguir modelos más
  rápidos; el problema real es el snapshot/selectores.
- **Próximo paso = Paso 3 (BrowserOS)**, NO el snapshot estructurado en Playwright.
  Javier prefiere evaluar BrowserOS-MCP (da snapshots estructurados de fábrica) en vez
  de construir el árbol de accesibilidad a mano en Playwright.

## What is NOT done (carry-over)
1. **Cuello restante — abrir un mensaje concreto es lento (causa de diseño):**
   `browser_extract` devuelve **solo texto plano** (cap 10k chars), sin selectores ni
   handles. Para abrir "el último mensaje" el modelo **adivina** un selector CSS y
   `browser_click` tiene **timeout 10s** → cada adivinanza fallida sobre el DOM opaco
   de Gmail cuesta 10s y se reintenta. Abrir Gmail/modal va rápido (selectores
   obvios); abrir un ítem de lista no.
   - **Quick win descartado por ahora** (bajar timeout click 10s→4s en
     `tools/builtins/browser/click.py:15` `_DEFAULT_TIMEOUT_MS`). Anotado por si urge.
   - **Fix real = snapshot estructurado** (elementos clicables indexados / árbol de
     accesibilidad) → el modelo dice "click [3]" en vez de inventar CSS. Esto es
     justo lo que **BrowserOS-MCP** da nativo.
2. **Paso 3 — BrowserOS (SIGUIENTE SESIÓN):** instalar BrowserOS, conectarlo como
   cliente MCP a Jarvis, comparar contra Playwright+CDP en la tarea real "abrir y leer
   un mensaje". Ver memoria `project_browseros_eval`. Jarvis sigue siendo el único
   cerebro; AGPL por MCP no contamina MIT.
3. **KI-24 — token Gmail expirado:** re-auth de Google. Para el final (si el browser
   queda sólido, varios casos se cubren por navegador).
4. **Gap KI-26:** el bridge path de `process_text` (`use_bridge=True`) corre el
   tool-loop antes de calcular modalidad (TUI/CLI por defecto no lo usan).

## Login de Google (recordatorio operativo)
Chrome 136+ bloquea el sign-in con `--remote-debugging-port` activo ("no es seguro").
Secuencia que funciona: (1) loguear en el perfil dedicado SIN debug port
`google-chrome-stable --user-data-dir="$HOME/.config/jarvis-chrome"`, cerrar; (2)
reabrir CON `--remote-debugging-port=9222 --user-data-dir="$HOME/.config/jarvis-chrome"`.
Jarvis se adjunta y solo lee — nunca ejecuta el sign-in.

## How to retake
1. Lee este handoff + `known-issues.md` (KI-25 Media, KI-27 ✅, KI-24 abierto; KI-23/26
   resueltos) + memoria `project_browseros_eval` y `reference_nim_privacy_no_personal_data`.
2. **Arrancar Paso 3 — BrowserOS:** confirmar con Javier, instalar BrowserOS, conectar
   su MCP a Jarvis, comparar en "abrir/leer un mensaje" contra Playwright+CDP.
   **Requiere discusión de opciones antes de codear** (es swap de backend).
3. Si BrowserOS no convence: caer al snapshot estructurado en Playwright (opción b).

## Tests / validation status
- Unit: ✅ 648 passed, 4 skipped (core). Ruff limpio en archivos tocados.
  Mypy: 0 errores nuevos (3 preexistentes idénticos).
- Live: ✅ KI-26+KI-27 verificados (Gmail + modal redactar vía navegador, follow-ups
  sin repetir cue). ⬜ "abrir un mensaje concreto" lento (cuello de snapshot, → Paso 3).

## Commit
`feat(router): KI-27 sticky supervised-browser modality + KI-25 model benchmark`
(modality.py, orchestrator.py, test_modality.py, known-issues.md, scripts/bench_tool_models.py).
Rama: main (consistente con sesiones previas; no auto-merge para self-mejora).
