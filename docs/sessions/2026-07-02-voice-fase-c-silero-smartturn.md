# Session handoff — Voz Fase C completa (Silero VAD + Smart Turn) + 3 crashes cazados live

## Date
2026-07-02

## Phase / sub-phase
Roadmap **2.8 — Voice stack v2 (KI-34)**, Fase C (turn-taking) — partes C.1 y C.2 shipped.

## TL;DR
Sesión en el hub PC. Se completó **Fase C entera** del plan de voz:
1. **C.1 Silero VAD** (`ef3bd97`): el fin de turno se decide por probabilidad de habla (onnxruntime,
   ~0.4 ms/chunk) en vez del RMS fijo. **✅ Validado live por Javier** ("funcionaron las pruebas
   bien"), junto con KI-33 (audio suena ✅) y KI-35 (respuesta breve en browser ✅).
2. **C.2 Smart Turn v3** (`bb2de10` + fix `0b092b4`): a los 0.24 s de pausa un modelo de prosodia
   (pipecat, ONNX 8 MB, ~80 ms CPU) decide si terminaste → cierra a ~0.32 s (ahorra ~0.5 s/turno)
   o espera el fallback de 0.8 s. **Bug cazado en la 1ª prueba live:** el output "logits" ya trae
   sigmoid; la doble sigmoid comprimía todo a p∈[0.5,0.73] y **cortaba a Javier en cada pausa**.
   Arreglado y verificado **bit-exacto contra la referencia pipecat** (completa 0.928 / incompleta
   0.012, audio sintetizado con Kokoro). **Pendiente re-validación live.**

Además, 3 bugs live diagnosticados por evidencia (coredump/log) y arreglados:
- **KI-37** (`8a92aae`): barge-in mataba el proceso (`free(): invalid pointer` en `snd_pcm_close`,
  confirmado por coredump). Causa: `sd.stop()` cross-thread sobre el stream global de sounddevice.
  Fix: `OutputStream` dedicado por reproducción + señal de aborto (corta en ≤50 ms, smoke 0.12 s).
- **KI-38** (`9f164d2` + `0b092b4`): salida del modelo con corchetes reventaba el render
  (`MarkupError`). El 1er fix (rich escape) **falló live** — Textual parsea SU markup y ni su propio
  `escape()` protege `[url=…>`. Fix real: texto no confiable envuelto en `Content()`, nunca parseado.
- **Roadmap sincronizado** (`da1ff1a`): BrowserOS supersede Playwright (3b.2), 3g ✅, nueva sección
  2.8 (voz A→D), Router v2 estado al día, modelos ejemplo → OpenCode Go, XTTS en Phase 7.

**Reporte final de Javier antes de irse (→ trabajo próximo):** (a) el lookup realtime (Bitcoin)
tarda mucho a veces (59 s una vez, → KI-30); (b) **KI-39 NUEVO**: a veces el STT traduce EN→ES y
Jarvis contesta en español; (c) el STT entiende mal ~1/6 sesiones.

## What was done
- `apps/host-client/src/jarvis_host/vad.py` (NUEVO): `SileroVAD` streaming (ventanas 512 con buffer
  desde chunks de 1280, estado LSTM + contexto 64). Modelo en `data/vad_models/silero/` (gitignored).
- `apps/host-client/src/jarvis_host/turn.py` (NUEVO): `SmartTurnDetector` (últimos 8 s, zero-pad al
  inicio, salida = probabilidad directa — **NO aplicar sigmoid**). Modelo v3.2-cpu en
  `data/turn_models/smart-turn/` (gitignored).
- `apps/host-client/src/jarvis_host/_whisper_features.py` (NUEVO, vendoreado de pipecat, BSD-2):
  log-mel Whisper en numpy puro, sin `transformers`.
- `loop.py::_capture_utterance`: corte por VAD con fallback RMS; probe Smart Turn en la racha de
  silencio (una vez por pausa, re-arma al volver la voz); `TIMING … endpoint=silero|rms` + `TURN p=…`.
- `player.py`: `_play_blocking` reescrito con `OutputStream` propio + `abort` Event por bloque de
  50 ms; `AudioPlayer.stop()`. `voice.py` (TUI): `interrupt()`/`shutdown()` usan `player.stop()`.
- `conversation.py`/`log_drawer.py` (TUI): todo texto no confiable via `Content()` (sin parser).
- Config nuevo (env): `JARVIS_VAD_BACKEND/SPEECH_THRESHOLD/MODEL_PATH`,
  `JARVIS_TURN_DETECTOR/PROBE_SECONDS/THRESHOLD/MODEL_PATH` — documentado en `.env.example`.
- Deps: `onnxruntime>=1.18` en host-client (fluye al TUI).
- Commits: `ef3bd97` `9ec6542` `8a92aae` `da1ff1a` `bb2de10` `9f164d2` `0b092b4`.

## Decisiones de esta sesión
- **Smart Turn v3 (audio/prosodia) en vez de turn-detector "semántico" sobre transcript**: sin STT
  streaming (Fase B/D) no hay transcript parcial; la receta pipecat es audio-nativa y cabe (8 MB).
- **Probe único por pausa a 0.24 s, umbral 0.5, fallback 0.8 s intacto** — peor caso = comportamiento
  anterior.
- **Nunca parsear texto no confiable en el TUI** (ni con escape) — markup solo para labels literales.
- **Validar contra implementación de referencia antes de calibrar umbrales** — la comparación con
  pipecat encontró la doble sigmoid en minutos; calibrar a ciegas habría enmascarado el bug.

## Known issues después de esta sesión
- **KI-39 (NUEVO, Alta)**: STT traduce EN→ES a veces + mishears ~1/6. Plan de ataque escrito en
  `docs/known-issues.md` (sospecha #1: `_DEFAULT_PROMPT` bilingüe de `groq_engine.py` sesga; fix
  candidato: prompt monolingüe cuando `language` forzado; A/B con prompt vacío).
- **KI-34 C.2**: pendiente **re-validación live** del fix doble-sigmoid (hablar con pausas: debe
  aparecer `TURN p=… waiting for fallback silence` al pensar en voz alta, y no cortar).
- **KI-37**: pendiente validación live (interrumpir a Jarvis hablando varias veces, no debe morir).
- **KI-38 capa modelo**: minimax emite pseudo tool-calls en la redacción de turnos realtime
  (2 ocurrencias). Ya no es fatal. Si repite: reforzar `CHAT_ONLY_GUIDANCE` o sanitizar el stream.
- **KI-30**: `run_opencode` con varianza brutal (8 s → 59 s el mismo query). Sin streaming del
  cli-agent el usuario espera a ciegas. Candidatos: timeout + reintento, modelo alternativo de Go,
  o feedback de progreso al TUI.
- **KI-36 (eco)** sigue abierto.

## How to resume (próxima sesión)
1. Lee este handoff + `docs/known-issues.md` (KI-39, KI-34, KI-38, KI-30) + `PROGRESS.md`.
2. **Primero: pruebas live pendientes de Javier** (5 min): pausas al hablar (C.2 re-validación),
   interrumpir a Jarvis (KI-37), y mirar `TURN p=` en `/tmp/jarvis-tui.log`.
3. **Trabajo prioritario = errores reportados por Javier:**
   a. **KI-39 (STT traduce/entiende mal)** — empezar por el prompt monolingüe en
      `apps/core/src/jarvis_core/stt/groq_engine.py` + WARN si `transcription.language` ≠ forzado.
   b. **KI-30 (lookup realtime lento)** — medir/instrumentar `run_opencode` (timeout, reintento,
      o modelo más rápido de Go para el wrapper realtime).
4. **Después (roadmap 2.8):** Fase B — STT local Parakeet (sherpa-onnx INT8, ES+EN; también ataca
   KI-39-B de raíz) → luego Fase D (streaming).
5. Memorias: [[project_voice_stack_target]], [[reference_tui_logs]], [[feedback_root_cause_first]],
   [[feedback_no_claude_in_commits]], [[project_per_app_venvs_extras]].

## Setup en un DISPOSITIVO NUEVO (delta vs 2026-06-30)
Además de lo listado en el handoff anterior (modelos Kokoro, `.env`, `uv sync`):
- **Modelo Silero VAD**: `data/vad_models/silero/silero_vad.onnx` —
  `https://github.com/snakers4/silero-vad/raw/v5.1.2/src/silero_vad/data/silero_vad.onnx`
- **Modelo Smart Turn**: `data/turn_models/smart-turn/smart-turn-v3.2-cpu.onnx` —
  `https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/main/smart-turn-v3.2-cpu.onnx`
- (Ambos comandos exactos en `.env.example`. Sin ellos, cae a RMS/silencio-fijo, no rompe.)

## Tests / validation status
- Unit: ✅ core 697 · host **150** (24 nuevos) · tui **103** (7 nuevos). ruff/mypy limpios en lo tocado.
- Smoke real: Silero (silencio p≈0.003 / ruido p≈0.01-0.2), Smart Turn **bit-exacto vs pipecat**,
  playback + aborto 0.12 s en device real.
- Live (Javier): C.1+KI-33+KI-35 ✅ · C.2 fix, KI-37, KI-38 ⏳ pendientes de re-validación.
