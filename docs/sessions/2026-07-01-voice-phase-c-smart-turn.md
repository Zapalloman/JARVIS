# Session handoff — Voz Fase C paso 2: Smart Turn v3 (fin-de-turno semántico)

## Date
2026-07-01

## Phase / sub-phase
Fase 3 (Capabilities) · **Voz Fase C — turn-taking, paso 2: Smart Turn v3** (plan A→D en
`docs/research/voice-stack-2026.md`; KI-34). Encima del Silero VAD del paso 1.

## Goal of this session
Continuar el trabajo ya decidido: añadir un **detector semántico de fin-de-turno** encima del Silero
VAD para (a) cerrar el turno **antes** cuando la frase suena completa (menos latencia) y (b) **no
cortar** en pausas pensativas. Javier trabaja desde el **notebook** (sin mic/LLMs/modelos) → alcance =
código + tests unitarios; el smoke real (descarga del modelo + validación live) queda diferido al Hub
(coincide con [[project_notebook_env]]).

## What was done
- **Investigación de interfaz (WebFetch/WebSearch a pipecat + HF):** descubrí que **Smart Turn v3**
  (nuevo) es **ONNX-native, solo onnxruntime + numpy** (encoder de Whisper-tiny int8, 8 M params,
  ~8.7 MB, 12 ms CPU, 23 idiomas), y su equipo lo diseñó **para emparejarse con Silero VAD** (lo que ya
  teníamos del paso 1). **v2** en cambio arrastra torch + transformers (~400 MB). → cambio de plan
  aprobado por Javier: **v3, no v2** (mantiene el principio onnxruntime-only del repo).
- **`apps/host-client/src/jarvis_host/_whisper_features.py` (NUEVO):** port **numpy-only** del
  `compute_whisper_log_mel_features` de pipecat (mel Slaney, Hann periódica, STFT reflect-padded via
  `sliding_window_view` + `np.fft.rfft`, log10 clamp+normalize). Sin torch/transformers. Salida
  `(80, 800)` float32. Vendorizado fiel (attribution en el docstring; BSD-2/Apache-2 → MIT OK).
- **`apps/host-client/src/jarvis_host/turn_detector.py` (NUEVO):** `SmartTurnV3` (patrón calcado de
  `vad.py`) + `make_smart_turn()`. `completion_probability(pcm: bytes) -> float`: normaliza int16→
  float32, **recorta a los últimos 8 s** (pad de ceros **al inicio** si es más corto — como se entrenó),
  computa el log-mel, feed `input_features (1,80,800)`, lee la prob sigmoide `outputs[0]` de forma
  defensiva (`reshape(-1)[0]`). **Stateless** (a diferencia de Silero → sin `reset`). Resuelve el nombre
  de input del modelo. `make_smart_turn()` degrada a `None` si falta onnxruntime/el modelo o si
  `load()` falla.
- **`loop.py`:** `VoiceLoop` gana `turn: TurnDetector | None`, `turn_completion_threshold=0.5`,
  `turn_eval_seconds=0.25`, `turn_max_silence_seconds=3.0` (Protocol estructural `TurnDetector` bajo
  TYPE_CHECKING → loop.py sigue testeable sin onnxruntime). Nueva política en `_capture_utterance`: el
  VAD/RMS sigue midiendo el silencio (`silent_streak`); cuando el detector está usable, en el
  **silencio-candidato** (`turn_eval_seconds`) se consulta `_turn_complete(b"".join(chunks))` → **cierra
  ya** si completo (a menudo antes de `silence_seconds` → más rápido), **aguanta** si incompleto, con
  **tope duro** `turn_max_silence_seconds`. Helpers `_turn_is_usable()` / `_turn_complete()`. **Fallback
  en dos niveles** (config + runtime `_turn_broken`, patrón `_vad_broken`) → sin el modelo el loop se
  comporta **exactamente como el paso 1** (cero regresión).
- **`config.py` (HostConfig):** `JARVIS_TURN_DETECTOR_ENABLED` (default true),
  `JARVIS_TURN_COMPLETION_THRESHOLD` (0.5), `JARVIS_TURN_EVAL_SECONDS` (0.25),
  `JARVIS_TURN_MAX_SILENCE_SECONDS` (3.0), `JARVIS_TURN_MODEL_PATH`
  (default `<data_dir>/turn_models/smart-turn-v3.onnx`).
- **Cableado:** `main.py` — helper `_build_turn_detector(host_cfg, data_dir)` (respeta el flag, degrada
  grácil); pasa `turn` + los 3 params al `VoiceLoop`. `voice.py` (TUI) — construye el turn detector en
  `start()`, mismo patrón de degradación que el VAD.
- **Deps:** el comentario de `onnxruntime>=1.17` en `apps/host-client/pyproject.toml` ahora dice
  "Silero VAD + Smart Turn v3" (dep ya estaba desde paso 1; el override mypy la cubre).
- **Docs:** `.env.example` sección Endpointing (comando de descarga del modelo ~8.7 MB de
  `pipecat-ai/smart-turn-v3` + las 5 vars). `docs/known-issues.md` KI-34 → "Fase C paso 1+2 SHIPPED".
  `docs/smoke-test-diary.md` → **ST-18 (Silero VAD) y ST-19 (Smart Turn)** con el how-to del Hub.
- **Tests (todos verdes en el notebook, 20 nuevos):**
  - `test_whisper_features.py` (8) — forma `(80,800)`, pad/trunc, rango normalizado, determinismo,
    `do_normalize`, rechazo 2-D. **Numpy puro → corre en el notebook.**
  - `test_turn_detector.py` (9) — sesión ONNX **inyectada**: feed `input_features (1,80,800)` float32,
    pad de corto / últimos-8s de largo, parse de prob (incl. shape rara), degradación grácil, rechazo
    non-16k.
  - `test_loop.py` (3) — endpoint semántico temprano (con silencio-window desactivado), aguante en pausa
    hasta el tope de silencio, fallback-a-silencio en error de runtime.
  - `test_turn_detector_integration.py` (NUEVO, **Hub-only**) — contra el **modelo real**; se **salta**
    en el notebook (sin modelo/onnxruntime), corre en el Hub y valida la interfaz ONNX asumida.
- **Lever #0 — instrumentación (SHIPPED en la misma sesión):** `loop.py::_capture_utterance` registra
  la **fuente del corte** (`smart_turn`/`silence_window`/`max_silence`/`ptt_release`/`max_capture`), el
  **silencio final medido** (`silent_streak * chunk_dur`, no el valor de config) y el tiempo de captura;
  `_handle_utterance` los vuelca en `TIMING endpoint=… endpoint_wait=… capture=… stt=… audio=…`. Tests:
  `test_loop.py` (3 nuevos: reason smart_turn / max_silence / silence_window + wait medido). Así el Hub
  ve si Smart Turn dispara y cuánto recorta vs el silencio fijo.

## Decisions taken in this session
- **Smart Turn v3 en vez de v2.** Motivo: v3 es onnxruntime-only (8.7 MB) y explícitamente pensado para
  ir sobre Silero VAD; v2 arrastra torch+transformers (~400 MB) y rompía el principio dependency-light
  que motivó Silero. Aprobado por Javier.
- **Audio-native, no basado en texto.** El detector lee el **audio**, no el transcript parcial (que hoy
  no existe: el STT es una sola llamada al final). Encaja con la arquitectura actual y es testeable en el
  notebook. Un detector de texto habría exigido antes streaming STT (Fase D/B).
- **Política = acelerar + guardar pausas, con silencio como red.** SmartTurn puede cerrar antes del
  `silence_seconds` (latencia) y aguantar más (pausas), pero el silencio fijo y un tope duro siguen como
  fallback → nunca cuelga ni regresiona.
- **Fallback en dos niveles** (config + runtime `_turn_broken`), no reemplazo duro — igual que el VAD.
- **Port vendorizado del log-mel** (no depender de transformers) — mantiene el venv ligero; el riesgo de
  fidelidad numérica se cubre con el test de integración en el Hub.
- **Alcance = solo el detector (paso 2).** No metí instrumentación ni Fase B (regla del repo).

## What is NOT done (carry-over)
- **Validación live en el Hub** de VAD (ST-18) + Smart Turn (ST-19): correr
  `test_turn_detector_integration.py` con el modelo, y por voz confirmar que no corta / cierra antes /
  aguanta pausas. **Requiere el setup de abajo.** Es el gate para dar Fase C por cerrada.
- **Lever #0 (parcial):** la **fuente del corte** + **silencio medido** ya se loggean (ver arriba). Falta
  el timestamp **end-to-end** (fin-de-habla→1er-token→1er-audio), que hoy cae fuera del loop cuando el
  TUI usa `text_sink` (LLM+TTS ocurren del lado del TUI) → requiere instrumentar también ese lado.
- **Fase B** — STT local Parakeet-TDT vía sherpa-onnx (D4-limpio, sin red). **Solo-código + tests → se
  puede en el notebook** (mismo patrón ONNX que VAD/Smart Turn).
- **Fase D** — streaming STT→LLM→TTS.
- **Voz final = clonación XTTS-v2** de un sample que dará Javier (a futuro).
- **Pendientes de validación live:** KI-33 (TTS sample rate), KI-35 (brevedad al mostrar correo),
  KI-36 (eco acústico).

## How to retake
**Setup en el Hub antes de validar** (cosas gitignored que NO viajan por git) — ver
`docs/smoke-test-diary.md` §ST-18/ST-19 para el detalle:
1. `cd apps/host-client && uv sync --extra dev` (onnxruntime + pytest).
2. Descargar los modelos: Silero (~2 MB) a `data/vad_models/silero_vad.onnx` y Smart Turn (~8.7 MB) a
   `data/turn_models/smart-turn-v3.onnx` (comandos en el diario / `.env.example`).
3. **Interfaz:** `uv run pytest tests/test_turn_detector_integration.py -v` (con el modelo deja de
   saltarse). Si el orden de outputs difiere → ajustar `turn_detector.py::completion_probability`.
4. **Por voz:** lanzar TUI/host, hablar pausado, confirmar el gate ST-18/ST-19 y mirar los `TIMING`.
   Tunear `JARVIS_TURN_COMPLETION_THRESHOLD` (subir = aguanta más), `JARVIS_TURN_EVAL_SECONDS` (bajar =
   más snappy).

**Siguiente tarea de código (se puede en notebook):** **Fase B — STT local Parakeet-TDT vía
sherpa-onnx** (mismo patrón dependency-light ONNX que VAD/Smart Turn; código + tests con sesión
inyectada, smoke al Hub). Alternativa menor: completar el lever #0 end-to-end (instrumentar el lado
TUI: fin-de-habla→1er-token→1er-audio).

## Risks / surprises
- **Interfaz ONNX de Smart Turn v3 asumida** (input `input_features (1,80,800)`, output = prob sigmoide
  `outputs[0]`) — no verificable en el notebook. Mitigado: nombre de input resuelto dinámicamente +
  `reshape(-1)[0]` defensivo + **fallback grácil** + **`test_turn_detector_integration.py`** que lo
  valida en el Hub. **Confirmar en el Hub.**
- **Fidelidad del log-mel vendorizado:** port fiel de pipecat, pero sin transformers no lo comparé
  numéricamente aquí. Los tests fijan forma/rango; la fidelidad real la da el modelo cargado en el Hub
  (si las features estuvieran mal, la prob saldría sin sentido → se verá en la validación por voz).
- **Rango de features:** un tono puro concentra energía en un bin → el pico del log-mel normalizado sube
  a ~1.64 (no ~1.0); ajusté la cota del test a una banda de cordura (no un valor exacto).
- `test_main.py` sigue sin colectar en el notebook por `ddgs` ausente (preexistente y ajeno).

## Tests / validation status
- **Unit:** ✅ host-client **150 pasan** (+20 nuevos), ignorando `test_main.py` (env sin `ddgs`,
  preexistente). ruff check+format limpios; mypy limpio en el src tocado
  (`turn_detector.py`/`_whisper_features.py`/`loop.py`/`config.py`/`main.py`) y en el test de
  integración. ruff limpio en `voice.py` (TUI).
- **Integration:** `test_turn_detector_integration.py` **se salta** en el notebook (correcto); ⏳ corre
  en el Hub.
- **Manual smoke:** ⏳ diferido al Hub (ST-18/ST-19).

## Smoke tests pendientes (gate para avanzar)
- ST-18 — Silero VAD en el Hub: hablar pausado sin que corte palabras; `TIMING` mejora/igual (⬜ pending)
- ST-19 — Smart Turn v3 en el Hub: `test_turn_detector_integration.py` verde + por voz cierra antes /
  aguanta pausas sin cortar; `TIMING` mejora (⬜ pending)

## Token / time budget used
~1 sesión (< 2h activos). Research de interfaz + implementación v3 + tests unitarios + test de
integración Hub + docs + handoff.
