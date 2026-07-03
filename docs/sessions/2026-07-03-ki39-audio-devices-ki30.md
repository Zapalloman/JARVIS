# Session handoff — Reconciliación + Parakeet live + KI-39 resuelto + KI-30 fast-path (validado por Javier)

## Date
2026-07-03 (2ª sesión del día; la 1ª fue KI-39/audio-devices/KI-30)

## Phase / sub-phase
Roadmap **2.8 — Voice stack v2**. Reconciliación de la divergencia hub/notebook + smoke
ST-20 de la Fase B (Parakeet) en el hub.

## Goal of this session
Ejecutar la tarea bloqueante del handoff anterior: reconciliar `hub-2026-07-03` (línea del
hub, validada live) con `origin/main` (línea del notebook con Fase C paralela + Fase B
Parakeet + probe e2e + dereg Google). Javier no respondió la pregunta de estrategia (AFK);
se procedió con la opción recomendada: **el hub gana el stack de voz**.

**La sesión siguió tras la reconciliación** (Javier: "dale, avancemos") y cerró con su
validación live: **"está funcionando como corresponde"**. Además de lo de abajo:
- **Disco 98 %→89 %** (cachés uv/pip/npm/spotify/yay; quedan `sudo pacman -Sc` y vacuum).
- **Deps durables** (`9e291c5`): sherpa-onnx(+core) per-app; `uv sync` ya no rompe Parakeet.
- **STT flipeado a `parakeet`** en `.env` y validado por voz (stt=0.07-0.3 s live).
- **KI-30 ✅**: ack hablado inmediato (`dbe51e4`) + fast-path API (`59a2e14`, cripto 0.2 s /
  clima 1.9 s con desambiguación por timezone). A/B 12 runs: pinear modelo no ayuda (piso ~7 s).
- **KI-39 causa 3 ✅** (`c29a006`): regla dura de idioma en persona + fechas bilingües
  (contexto y get_time) — mató el arrastre a español que Javier reportó con screenshots.
- Suites finales: core **743** · host **161** · tui **111**.

## TL;DR
1. **Merge `9650f68`** — hub ganó `vad.py`/`turn.py`/`loop.py`/`main.py`/`config.py`/tui
   `voice.py` (validados live + fixes KI-37/38/39/30 + doble-sigmoid encima). Borrados los
   duplicados del notebook (`turn_detector.py` + tests + campos config + sección .env).
   Integrado del notebook: **Parakeet (core)**, skip Gmail cp-extra, **dereg de tools
   mutantes de Google** (browser-first), docs/sesiones, smoke-diary.
   `test_whisper_features.py` del notebook adoptado contra el módulo del hub
   (se añadió `_CHUNK_SAMPLES`). Nada se perdió: ambas historias están en el merge.
2. **Port Parakeet wiring `f5a7abf`** — host `main.py` y tui `voice.py` construyen el STT
   con cadena **parakeet → groq → whisper** + prewarm off-hot-path (~620 MB encoder).
   Comportamiento intacto salvo `JARVIS_STT_BACKEND=parakeet`.
3. **Port probe e2e `ed79625`** — `loop.last_speech_end` (fin de captura − silencio final)
   + `LatencyProbe` en tui/voice.py + hooks en app.py (watcher ancla turno, stream marca
   1er token, speak_sentences marca 1er audio) → `TIMING e2e …` una vez por turno.
   Guard anti-carrera de barge-in. + fixes del mismo commit del notebook que aplicaban al
   hub: MicCapture con `sample_rate`/`chunk_samples` del host config; div-by-zero en
   `_record_seconds` con `JARVIS_ENROLL_DURATION < 0.8s`.
4. **Smoke ST-20 (Parakeet en hub) ✅** — modelo int8 (641 MB) descargado a
   `data/stt_models/`, `test_stt_parakeet_integration.py` **2/2 pass**, y medición manual:
   **load=1.8 s, transcribe=0.18 s** para un wav de ~5 s, transcripción perfecta.
   (Vs Groq: ~300 ms + red + dependencia de nube.)

## Decisiones de esta sesión
- **Hub gana el stack de voz** (tomada de forma autónoma tras 60 s sin respuesta, era la
  opción recomendada): la Fase C del hub es la única validada live y llevaba 4 sesiones de
  fixes encima; la del notebook, aunque más configurable, duplicaba módulos y no pisó el
  hardware real. Los aportes únicos del notebook se portaron todos.
- Los ports se hicieron en **commits separados del merge** para mantener el merge legible
  y bisectable.
- **`JARVIS_STT_BACKEND=parakeet` flipeado más tarde en la misma sesión** (tras el smoke
  verde y sin respuesta de Javier en 60 s; opción recomendada) y **validado live por él**.
- **Fast-path API en vez de pinear modelo** (KI-30): el A/B (12 lookups) mostró piso ~7 s y
  picos 15-16 s con TODOS los modelos → la palanca era evitar el agente, no cambiarlo.
- **Open-Meteo sobre wttr.in** para clima: su geocoder expone el timezone de cada candidato
  → desambiguación de "Santiago" contra el timezone del dueño (clase Santiago-de-España).

## What is NOT done (carry-over)
- **Fase D — streaming STT→LLM→TTS** (última fase de voz 2.8): NO iniciada; diseño con
  tradeoffs primero. El cuello medido es transcript→first_token (TTFT chat 1.3-5.9 s).
- **Validación C.2** (pausas pensando en voz alta; `TURN p=… waiting`) — 2 min live.
- Fast-path solo cubre cripto+clima; deportes/noticias siguen por agente (~7-16 s, con ack).
- Wake-word real: `openwakeword` no instala en cp312 (tflite cp311-only) → siempre PTT/F5.
- Rama remota `hub-2026-07-03` obsoleta (contenido ya en main) — borrar cuando Javier confirme.
- Housekeeping sudo de Javier: `sudo pacman -Sc` (5.9 GB) y `journalctl --vacuum-size=200M`.

## How to retake
1. **Fase D (streaming)**: presentar diseño con tradeoffs ANTES de codear — streaming del
   provider LLM + Kokoro streaming; objetivo TTFB de voz ~1 s (receta Modal).
2. Validar C.2 con Javier (2 min) y mirar `grep "TIMING fastpath" /tmp/jarvis-tui.log`
   para confirmar hits del fast-path en uso real.
3. Si aparecen queries frecuentes fuera del fast-path que duelan, añadir familia nueva en
   `tools/realtime_fast.py` (patrón listo).
4. Memorias: [[project_voice_stack_target]], [[project-audio-extra-cp312-trap]],
   [[reference_tui_logs]], [[feedback_testing_protocol]].

## Risks / surprises
- El auto-merge de git mezcló silenciosamente los DOS bloques de config VAD/turn (aliases
  duplicados en pydantic) y hunks del probe sin su contraparte — revisar auto-merges de
  config/pydantic a mano en futuros merges largos.
- `Transcription.language` de Parakeet reportó `'es'` para un wav en inglés (default del
  engine, no detección). Igual que con Groq forzado: elige voz TTS — vigilar si Javier usa
  auto-detect.

## Tests / validation status
- Unit final: ✅ core **743** · host **161** · tui **111**. ruff/mypy limpios en lo tocado
  (2 ruff coding_agent + 3 mypy orchestrator preexistentes).
- Smoke: integración Parakeet 2/2 ✅ · fast-path contra APIs reales ✅ (bitcoin 0.2 s,
  Santiago de Chile correcto, London ✓, miss limpio) · A/B opencode 12 runs ✅.
- **Live (Javier, cierre de sesión): "está funcionando como corresponde"** — Parakeet por
  voz ✅ · KI-39 idioma ✅ · ack + fast-path ✅ · probe e2e emitiendo TIMING ✅.

## Smoke tests pendientes (gate para avanzar)
- [ ] C.2: pausas pensando en voz alta no cortan (`TURN p=… waiting for fallback silence`).
- [ ] Gate de confianza del STT: sin "transcripción descartada" en frases legítimas
      (menos relevante ya con Parakeet, que no pasa por el gate de Groq).
