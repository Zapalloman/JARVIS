# Session handoff — Neural orb (AI presence) + STT root-cause fix (Groq)

## Date
`2026-05-24`

## Phase / sub-phase
- **TUI polish follow-up** (extiende Phase 1.7b): el orbe neural como presencia física de la IA.
- **Voice bug fix**: alucinaciones de Whisper en modo voz (KI-14) — root cause real.
- No es una sub-fase nueva del roadmap; es pulido de 1.7 + un fix de calidad de voz.

## Qué se hizo

### 0. Cierre de cabos de la sesión anterior (1.7b)
El parche de persona (tolerar variantes STT del nombre "Jarvis") estaba implementado
pero **sin commitear** y `latest.md` apuntaba al handoff viejo. Commiteado en `374d0ed`.

### 1. NeuralCore — el "cerebro" animado de Jarvis (commit `dae5947`)
El usuario pidió (con imagen de referencia tipo Stark HUD) una **esfera neural circular**
que respire/brille y se "humanice" según el estado de la IA. Iterado visualmente con
screenshots (`rsvg-convert` sobre SVG de Textual) hasta aprobar el diseño.

- **`widgets/neural_core.py`**: `build_orb(w,h,phase,energy,scale)` — función pura que dibuja
  anillos concéntricos + filamentos radiales (líneas `╱╲│─`) + clusters orgánicos + sinapsis
  titilantes + núcleo `(◉)`, en shades cyan. Widget `NeuralCore(Widget)` con timer ~12fps.
- **Centrado y grande** como presencia principal: ocupa el área central (1fr), conversación
  compacta debajo (`#conversation { height: 34% }`), splash reducido a 1 línea.
- **Estado → animación** (`_STATE_PARAMS`): idle = respiro lento/tenue; processing = rotación
  rápida + brillo (sin pulso de tamaño); speaking = crece/encoge + brillo máximo + más sinapsis.
- **Bug clave encontrado live**: el orbe solo escuchaba al controlador de voz, que en modo
  texto es `None` → se quedaba en idle siempre. Fix: `_neural_state()` combina voz + estado
  del turno de texto; `_drive_neural()` empuja PROCESSING al pensar y SPEAKING al streamear.
- **`set_level()`** dejado como hook para sincronizar el pulso con la amplitud real del TTS
  (plumbing entre procesos pendiente — follow-up).

### 2. SystemPanel: sparkline de tokens + costo acumulado (KI-04, mismo commit)
- `turnos`: sparkline `▁▂▃▄▅▆▇█` de los últimos 14 turnos.
- `costo`: acumulador USD por sesión con `_PRICES_PER_1K` (Groq=$0, OpenRouter/Kimi estimados).
  Sub-cent con 4 decimales.
- De paso: arreglado un `ClassVar` mal usado a nivel de módulo en `system_panel.py`.

### 3. STT: fix de raíz de alucinaciones de Whisper (commit `571be43` + `.env`)
El usuario reportó que en voz Jarvis respondía a basura ("hey" → "¡Suscríbete!").
**Diagnóstico con logs (regla root-cause):**
- Whisper small/cpu recibe ~2s de ruido de sala (con energía suficiente para el VAD por RMS)
  y alucina frases de entrenamiento.
- **El gate de confianza NO sirve para este caso** (datos reales): las alucinaciones tienen
  `no_speech_prob` bajísimo (0.03–0.29) y `avg_logprob` solapado con voz real. Ningún umbral
  los separa. → 2º enfoque fallido en la misma clase → STOP y replanteo.
- **Root cause real: el modelo local small/cpu es demasiado débil** (alucina + transcribe mal).

**Fix en capas:**
1. `whisper.py`: `condition_on_previous_text=False` + `hallucination_silence_threshold=2.0`
   + captura `no_speech_prob`/`avg_logprob` (nuevos campos en `TranscriptionSegment`),
   loggeados en `loop.py` para tuning futuro.
2. `transcript_filter.is_low_confidence()` (gate genérico — solo atrapa silencio puro) +
   deny-list extendido con los outros de YouTube observados.
3. **El fix que resolvió: `JARVIS_STT_BACKEND=groq`** en `.env` → whisper-large-v3-turbo
   (ya implementado en `voice.py`, key ya configurada, $0). Además `JARVIS_STT_LANGUAGE=`
   vacío → auto-detect bilingüe (resuelve el inglés+español del usuario).
   **Verificado live: "ahora sí funciona bien".**

## Decisiones tomadas
- **El orbe es la presencia física de la IA**, no un widget decorativo más. Centrado, siempre
  presente, animado constantemente; humaniza el estado (respira/piensa/habla). Ver `[[project_ui_direction]]`.
- **STT de producción = Groq large-v3**, no local small/cpu. Decisión de proveedor tomada con
  el usuario (D4: voz va a la nube, aceptado). El local queda como fallback privado pero débil.
- **No band-aid**: tras el deny-list (KI-14 v1) y el gate de confianza fallido, se atacó la
  raíz (modelo) en vez de seguir con umbrales. Refuerza `[[feedback_root_cause_first]]`.

## Tests / validación
- Core: **542 passed**, 4 skipped (+2 STT: campos de confianza propagados).
- Host-client: **118 passed** (+9: deny-list nuevo + gate de confianza).
- TUI: **81 passed** (+19: build_orb geometría/determinismo/energía/escala, sparkline, costo).
- **Total: 741 verdes.** ruff limpio; mypy limpio en lo nuevo (quedan 2 errores pre-existentes
  ambientales en `voice.py`/`groq_engine.py` por stubs de `sounddevice`/`groq`).

## Commits
- `374d0ed` feat(persona): ignore STT mispronunciations of "Jarvis" + close 1.7b
- `dae5947` feat(tui): NeuralCore orb — Jarvis's animated brain + token sparkline + cost
- `571be43` fix(stt): reject Whisper hallucinations via confidence gate, not just deny-list
- `.env` (no commiteado, gitignored): `JARVIS_STT_BACKEND=groq`, `JARVIS_STT_LANGUAGE=`

## What is NOT done (carry-over)
### Follow-ups del orbe (cosméticos, no bloquean)
- Sincronizar el pulso de "speaking" con la **amplitud real del TTS** (`set_level()` ya existe;
  falta que el host-client emita niveles de audio al TUI).
- Posibles ajustes finos: distinguir aún más "pensando" de "hablando" si se confunden.

### STT
- Mover el **ambient stream** también a Groq large-v3 (KI-11) si se reportan transcripciones raras.
- Tunear umbrales de `is_low_confidence` con datos reales si se vuelve al backend local.

### Próxima fase sugerida: **Phase 3d — Productividad (Gmail/Calendar/Drive)**
Es la sub-fase más baja sin hacer del roadmap. Vía MCP connectors o delegación a opencode con OAuth.

## How to retake
```bash
cd apps/core && uv run pytest -q        # 542 passed
cd ../host-client && uv run pytest -q   # 118 passed
cd ../tui && uv run pytest -q           # 81 passed
cd ../tui && uv run jarvis-tui          # orbe centrado animado; voz vía Groq large-v3
```
El log al arrancar voz debe decir `STT: Groq whisper-large-v3-turbo`.
