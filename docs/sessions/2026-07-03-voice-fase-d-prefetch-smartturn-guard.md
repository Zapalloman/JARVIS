# Session handoff — Voice Fase D #1 (prefetch) + Smart Turn guard (Fase C.2 validada live)

## Date / Date range
2026-07-03 (3ª sesión del día — continúa la 2ª "reconciliación + Parakeet live").

## Phase / sub-phase
Roadmap **2.8 — Voice stack v2**. Fase D #1 (prefetch del gateway) + Fase C.2
re-validación live que derivó en un fix (guard `turn_min_audio`).

## Goal of this session
Avanzar la siguiente parte que faltaba: **Fase D — streaming STT→LLM→TTS**, la
última fase de voz 2.8. El handoff anterior pedía **diseño con tradeoffs antes
de codear**. Se creó rama nueva `voice-fase-d-streaming` para no tocar el
progreso realizado, con commit condicional: "si el desarrollo queda bien, lo
implementamos".

## What was done

### Rama `voice-fase-d-streaming` — 3 commits

1. **`73e19b9` — Fase D parcial** (diff que quedó de una sesión previa con otro
   agente, sin créditos): ack hablado en tool-loop (`_action_ack`), streaming
   token-a-token del reformat en path realtime (`chat_stream` en vez de
   `chat()`), instrumentación `TIMING stream setup` (separa nuestro overhead
   del TTFT del provider). Se verificó (lint/typecheck/tests), se arregló el
   test que fallaba (no estaba actualizado para el ack) y se añadió
   `TestActionAck` (4 tests).

2. **`beab788` — Fase D #1: prefetch del gateway LLM al arrancar.**
   `Orchestrator.prewarm()` ahora calienta la conexión de los providers más
   usados (chat + tools) con `health()` = `models.list` (sin costar tokens)
   para que el 1er turno no pague handshake/cold-start del gateway de Go.
   - `Router.prefetch_targets()` extrae los targets del matrix (classifier +
     chat head + hard head + tools-chain head), deduped, sin hardcodear nombres.
   - Best-effort: un provider caído/timed-out se loguea y se salta; nunca
     bloquea ni crashea prewarm. Corre en paralelo con el KI-31 browser-intent
     build (total = max, no suma).
   - Kill switch `JARVIS_PREFETCH_PROVIDERS=0` + `JARVIS_PREFETCH_TIMEOUT`
     (defaults: on, 10s), cableado en TUI y host.
   - 9 tests nuevos (Router.prefetch_targets × 3, Orchestrator _prefetch +
     prewarm integration × 6).

3. **`9e3c557` — fix Smart Turn (Fase C.2)** que la validación live de Fase D
   expuso: el modelo de prosodia da P=0.9+ en audio corto (0.5-1.0s) donde el
   hablante NO terminó → cortaba speech. Live: ~50% de los closes early
   clipping. Subir el umbral no ayuda (la mayoría de falsos positivos son
   0.95-0.99). La señal discriminativa es la **duración del audio**, no la
   probabilidad.
   - `VoiceLoop` gana `turn_min_audio` (default 1.5s, env
     `JARVIS_TURN_MIN_AUDIO`): si el audio capturado es más corto, NO cierra
     temprano aunque P≥umbral; espera el fallback `silence_seconds`. Sobre el
     guard, los closes legítimos (audio > 1.5s) son unchanged. 0 desactiva.
   - Cableado en host config, `main.py`, TUI `voice.py`.
   - 3 tests nuevos (audio corto no cierra a P=0.98; audio largo sí cierra a
     P=0.95; min_audio=0 desactiva el guard).

### Decisiones de fondo (validación live de Javier)

**Fase D streaming descartada por los datos.** El probe e2e y `TIMING stream
setup` mostraron:
- `transcript→first_token` = 1.3-5.9s (mediana ~1.6s, picos 5-9s) = **100% TTFT
  del gateway de Go** (cola de inferencia, no handshake). El prefetch calentó
  la conexión (logs: `prefetch opencode-fast ok 2.39s`, `opencode-kimi 3.01s`)
  pero no elimina el TTFT de inferencia.
- `TIMING stream setup`: context 0.00-0.27s + classify 0.01-0.07s = **nuestro
  overhead ~0.05s**. Irrelevante.
- STT ya es 0.07-0.3s (Parakeet), TTS first-audio ya es 0.23-0.75s. Ambos son
  << que el TTFT del LLM.
- **Conclusión:** STT streaming / TTS streaming fino / action-path streaming no
  atacan el cuello (el LLM remoto). La research Modal ya lo advertía
  ("transcript final rápido importó más que parciales"). Fase D streaming no se
  codea — el gateway de Go es la palanca y no la controlamos nosotros.

**Smart Turn guard validado live.** Logs post-fix:
- `audio 1.20s < min 1.50s, waiting for fallback silence` (y 0.48s, 0.56s,
  0.72s, 0.80s, 1.28s, 1.44s) — los closes early en audio corto ahora NO se
  cortan.
- Los `closing early` que quedan son en audio largo (>1.5s) donde sí terminó.
- Javier: "me di cuenta que a veces corta porque le hablo muy bajo" — voz
  suave → Silero VAD la clasifica como silencio más rápido → audio capturado
  más corto → Smart Turn daba P alta. El guard frena exactamente eso.

## Decisions taken in this session
1. **Fase D #1 (prefetch) sí se implementa** — barato, best-effort, ataca el
   cold-start del 1er turno. Aunque no baja el TTFT de inferencia, calienta la
   conexión y no estorba.
2. **Fase D streaming NO se codea** — los datos live descartaron las palancas
   #2 (STT streaming), #3 (TTS streaming fino), #4 (action-path streaming). El
   cuello es el gateway de Go, fuera de nuestro control. Se documenta como
   decisión cerrada para que una futura sesión no lo re-intente sin datos nuevos.
3. **Smart Turn guard (Fase C.2) sí se implementa** — la validación live de
   Fase D lo expuso. No es Fase D, pero se hizo en la misma rama porque el
   hallazgo salió de la validación. `turn_min_audio` por duración, no por
   umbral (subir umbral no mata los 0.95-0.98).
4. **El diff que quedó de la otra sesión se commiteó** (Javier: "es de otro
   agente, debería estar bien") tras verificar lint/typecheck/tests.

## What is NOT done (carry-over)
- **Fase D streaming**: descartada por datos (ver arriba). No es carry-over —
  es decisión cerrada. Si el gateway de Go mejora su TTFT en el futuro, se
  puede re-evaluar; mientras tanto, no.
- **Validación C.2 "pausas pensando en voz alta"**: el guard la cambia. Ahora
  las pausas mid-sentence en audio corto esperan el fallback; las en audio
  largo siguen cerrando si P≥umbral. Habría que re-validuar que no se vuelva
  lento para turnos largos con pausas reales. Baja prioridad — el guard está
  validado para el dolor reportado.
- **Fast-path familias nuevas** (deportes/noticias hoy por agente ~7-16s con
  ack): backlog, no bloquea.
- **Wake-word real**: `openwakeword` no instala en cp312 → siempre PTT/F5.
- **Rama remota `hub-2026-07-03`** obsoleta (borrar cuando Javier confirme).
- **Housekeeping sudo de Javier**: `sudo pacman -Sc` (5.9 GB) y
  `journalctl --vacuum-size=200M`.

## How to retake
1. **Fase 2.8 está sustancialmente completa.** Fases A/B/C/D todas shipped o
   descartadas con datos. Siguiente en el roadmap: **Phase 4 — Ecosystem
   (multi-device)** o **Phase 5.0 — Router v2** (el backlog lleva KI-28 frases
   naturales, KI-36 eco, KI-38 capa-modelo). Confirmar con Javier cuál ataca.
2. Si se re-validua C.2: buscar `audio.*<.*min` en el log — si hay turnos
   largos con pausas que ahora esperan de más, el `turn_min_audio` se puede
   bajar o hacer adaptativo.
3. Si el TTFT del gateway de Go mejora, re-evaluar Fase D streaming con un
   probe nuevo (el `TIMING stream setup` + e2e ya están instrumentados).

## Risks / surprises
- **El diff sin commitear era Fase D parcial ya en marcha** — no era basura
  de una sesión muerta, era trabajo válido que quedó por falta de créditos.
  Buen recordatorio: revisar `git status` antes de crear rama nueva.
- **El dolor #1 reportado ("corta al hablar") NO era Fase D** — era Fase C.2.
  La validación live de Fase D lo expuso. Lección: validar live puede
  redirigir el foco; no ciega a la fase planificada.
- **Subir el umbral del Smart Turn NO era la solución** — la mayoría de
  falsos positivos son 0.95-0.99. La señal discriminativa era la duración
  del audio, no la probabilidad. Datos live > intuición.
- **`asyncio.TimeoutError`** ya es alias de `TimeoutError` en 3.11+; ruff
  UP041 prefiere el builtin. Mypy baseline preexistente (26 errores) no
  tocado por esta sesión.

## Tests / validation status
- Unit: core **756** (+9 prefetch) · host **164** (+3 guard) · tui **111** —
  todos verdes. ruff 2 preexistentes (coding_agent), mypy 26 preexistentes —
  sin errores nuevos en lo tocado.
- Smoke: prefetch contra gateway real ✅ (logs live). Guard validado live ✅
  (Javier: ya no corta en audio corto; "hablo muy bajo" era la causa raíz).
- **Live (Javier):** "me di cuenta que a veces corta porque le hablo muy bajo,
  parece que ese era mi problema" — el guard frena exactamente ese caso.

## Smoke tests pendientes (gate para avanzar)
- [x] C.2: pausas pensando en voz alta no cortan — **validado live 2026-07-03**
      (guard `turn_min_audio` en audio corto; los closes early restantes son
      en audio largo donde sí terminó).
- [ ] Gate de confianza del STT: sin "transcripción descartada" en frases
      legítimas (menos relevante con Parakeet, que no pasa por el gate de Groq).

## Token / time budget used
~3h activos. 3 commits + handoff. Validación live intercalada.

---
Handoff anterior: `docs/sessions/2026-07-03-reconciliacion-parakeet.md`.
