# Session handoff — Reconciliación de ramas (hub gana voz) + Parakeet validado en hub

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
- **NO se flipeó `JARVIS_STT_BACKEND`** — sigue `groq`. Flipear a `parakeet` es decisión
  de Javier para la próxima validación live (el wiring ya degrada con gracia).

## What is NOT done (carry-over)
- **Todo el carry-over de la 1ª sesión sigue vigente**: KI-30 (prioridad #1, bloqueado en
  TIMING — el log /tmp no existe, sin uso desde reinicio), validación live KI-39, gate de
  confianza, re-validación C.2.
- **Deps de audio en cp312 (trampa de setup):** `uv sync --extra audio` en core **falla en
  el hub** — `openwakeword` exige `tflite-runtime` (solo wheels cp311). Los `sherpa-onnx`
  de core y tui quedaron con `uv pip install` directo → **un `uv sync` los borra** y
  Parakeet degradaría en silencio a Groq. Decidir con Javier: extra por-app
  (`jarvis-core[audio]` en tui, memoria KI-17) o sacar sherpa a su propio extra.
- **Disco al 98 %** (6 GB libres tras el modelo). Liberar antes de bajar más modelos
  (XTTS-v2 futuro, Fase D).
- La rama remota `hub-2026-07-03` quedó obsoleta (su contenido está en main) — borrarla
  cuando Javier confirme.

## How to retake
1. Pregunta a Javier si validó KI-39 (inglés) y si quiere **flipear a Parakeet**
   (`JARVIS_STT_BACKEND=parakeet` en `.env`) para la sesión de voz — el smoke del hub pasó.
2. KI-30 sigue siendo prioridad #1 con sus 4 candidatos (pinear modelo / timeout+retry /
   feedback de progreso / fast-path API). Necesita TIMING del log tras uso real.
3. Resolver la decisión de deps (punto cp312 arriba) ANTES de que un `uv sync` rompa
   Parakeet en silencio.
4. Memorias: [[project_voice_stack_target]], [[feedback_root_cause_first]],
   [[reference_tui_logs]], [[feedback_testing_protocol]].

## Risks / surprises
- El auto-merge de git mezcló silenciosamente los DOS bloques de config VAD/turn (aliases
  duplicados en pydantic) y hunks del probe sin su contraparte — revisar auto-merges de
  config/pydantic a mano en futuros merges largos.
- `Transcription.language` de Parakeet reportó `'es'` para un wav en inglés (default del
  engine, no detección). Igual que con Groq forzado: elige voz TTS — vigilar si Javier usa
  auto-detect.

## Tests / validation status
- Unit: ✅ core **721** (+14) · host **161** (+8) · tui **111** (+7). ruff/mypy limpios en
  lo tocado (2 ruff en coding_agent preexistentes).
- Smoke: integración Parakeet 2/2 en el hub ✅ · mic pipewire (1ª sesión) ✅.
- Live (Javier): KI-39 ⏳ · gate confianza ⏳ · C.2 pausas ⏳ · probe e2e en TUI real ⏳ ·
  Parakeet por voz ⏳.

## Smoke tests pendientes (gate para avanzar)
- [ ] Los 4 de la 1ª sesión (Bitcoin en inglés, sin traducción, sin descartes falsos, pausas).
- [ ] `TIMING e2e` aparece en el log en el primer turno de voz del TUI.
- [ ] (Si se flipea) Parakeet transcribe bien por voz real ES/EN en el hub.
