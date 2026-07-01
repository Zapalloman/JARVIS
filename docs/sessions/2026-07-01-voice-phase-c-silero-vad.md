# Session handoff — Voz Fase C paso 1: Silero VAD (endpointing por probabilidad de habla)

## Date
2026-07-01

## Phase / sub-phase
Fase 3 (Capabilities) · **Voz Fase C — turn-taking, paso 1: Silero VAD** (plan A→D en
`docs/research/voice-stack-2026.md`; KI-34).

## Goal of this session
Retomar el trabajo activo ya decidido con Javier: reemplazar el endpointing por **umbral RMS fijo de
0.8 s** (que corta palabras en consonantes suaves/pausas y mete latencia) por **Silero VAD vía
onnxruntime** (probabilidad de habla por chunk). Javier trabaja desde el **notebook** (sin mic/LLMs) →
alcance = código + tests unitarios; el smoke real (descarga del modelo + validación live) queda
diferido al Hub PC (coincide con [[project_notebook_env]]).

## What was done
- **`apps/host-client/src/jarvis_host/vad.py` (NUEVO):** `SileroVAD` — wrapper del modelo Silero VAD
  v5 ONNX (dependency-light, solo `onnxruntime`, sin torch; matchea el patrón ONNX de Kokoro). Trocea
  los chunks de 1280 muestras/80 ms en **ventanas de 512** (requisito de v5 @ 16 kHz), bufferea el
  remanente entre llamadas, mantiene el **estado recurrente** por enunciado (`reset()` entre turnos),
  y `speech_probability(chunk)` devuelve la **probabilidad máxima** de las ventanas del chunk (cualquier
  ventana con habla marca el chunk como no-silencio → no corta a mitad de palabra). Resuelve los nombres
  de I/O del ONNX dinámicamente (defensivo). `make_silero_vad()` degrada a `None` si falta
  onnxruntime/el modelo o si `load()` falla.
- **`loop.py`:** `_capture_utterance` cierra el turno con el nuevo `_chunk_is_silent()`, que usa el VAD
  si está y **cae a RMS** si (a) no hay VAD configurado o (b) el VAD lanza en runtime (`_vad_broken`,
  patrón `_wakeword_broken`). Al empezar cada captura: `reset()` + "primea" el estado con el audio del
  trigger (`prefix_chunks`) para que el VAD no arranque frío en el 1er chunk nuevo. `VoiceLoop` gana
  `vad: SpeechDetector | None` (Protocol estructural bajo `TYPE_CHECKING` → loop.py sigue testeable sin
  onnxruntime) y `vad_speech_threshold: float = 0.5`. `silence_seconds` sigue rigiendo (nº de chunks de
  silencio para cerrar), ahora medido por el VAD.
- **`config.py` (HostConfig):** `JARVIS_VAD_ENABLED` (default true), `JARVIS_VAD_SPEECH_THRESHOLD`
  (default 0.5), `JARVIS_VAD_MODEL_PATH` (default `<data_dir>/vad_models/silero_vad.onnx`).
- **Cableado:** `main.py` (host) — helper `_build_vad(host_cfg, data_dir)` que respeta `vad_enabled` y
  degrada a RMS; pasa `vad` + `vad_speech_threshold` al `VoiceLoop`. `voice.py` (TUI) — construye el VAD
  en `start()` dentro del try de host_cfg, mismo patrón de degradación grácil que Kokoro→Piper→EdgeTTS.
- **Deps:** `onnxruntime>=1.17` a `apps/host-client/pyproject.toml` + override mypy
  (`ignore_missing_imports`). (En el venv del TUI ya entra vía kokoro-onnx.)
- **Docs:** `.env.example` sección Endpointing (comando de descarga del modelo ~2 MB de
  `snakers4/silero-vad` + las 3 vars). `docs/known-issues.md` KI-34 → "Fase C paso 1 SHIPPED".
- **Tests:** `apps/host-client/tests/test_vad.py` (NUEVO, 13) con sesión ONNX **inyectada** (sin
  onnxruntime real): windowing/buffering, remanente entre chunks, agregación max, estado threaded,
  reset, degradación grácil. `test_loop.py` (2 nuevos): endpointing por VAD + fallback-a-RMS en error.

## Decisions taken in this session
- **VAD → RMS como fallback en dos niveles** (config y runtime), no reemplazo duro. Motivo: sin el
  modelo (p.ej. notebook, o setup nuevo) el loop se comporta **exactamente como antes** (cero
  regresión); y un fallo puntual del VAD no tumba el turno. Alternativa descartada: exigir el VAD
  (rompería el arranque donde el modelo no esté).
- **Probabilidad = max de las ventanas del chunk** (no media ni última). Motivo: el objetivo explícito
  es dejar de cortar palabras; el max es el criterio más conservador para "hay habla aquí".
- **Reset + prime con el audio del trigger** al inicio de cada captura. Motivo: Silero es recurrente;
  sin primar, el estado arrancaría frío y podría leer la cola del habla en curso como silencio.
- **Protocol estructural (`SpeechDetector`) en loop.py bajo TYPE_CHECKING.** Motivo: mantener loop.py y
  sus tests sin dependencia dura de onnxruntime; el fake de test conforma estructuralmente.
- **Alcance = solo VAD (paso 1).** El turn-detector semántico (SmartTurn) queda como paso 2, encima del
  VAD, no en esta sesión (regla del repo: no meter más de lo planeado).

## What is NOT done (carry-over)
- **Validación live en el Hub** del VAD (que ya no corte palabras; medir con los logs `TIMING …` de
  `loop.py`). Requiere el setup de abajo.
- **Fase C paso 2 — turn-detector semántico (SmartTurn)** sobre el transcript parcial, encima del VAD.
  Es solo-código + tests → **se puede hacer en el notebook**.
- **Fase B** — STT local Parakeet-TDT vía sherpa-onnx (D4-limpio, sin red).
- **Fase D** — streaming STT→LLM→TTS.
- **Voz final = clonación XTTS-v2** de un sample que dará Javier (a futuro).
- **Pendientes de validación live:** KI-33 (TTS sample rate), KI-35 (brevedad al mostrar correo),
  KI-36 (eco acústico).

## How to retake
**Setup en el Hub antes de validar el VAD** (cosas gitignored que NO viajan por git):
1. `cd apps/host-client && uv sync` (trae `onnxruntime`).
2. Descargar el modelo (~2 MB) a `data/vad_models/silero_vad.onnx`:
   `mkdir -p data/vad_models && cd data/vad_models && curl -LO https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx`
   (Sin él, el loop cae a RMS — sin regresión.)
3. Lanzar el TUI (`cd apps/tui && uv run jarvis-tui`) o `jarvis-host`, hablar pausado y confirmar por
   log que **no corta palabras**; mirar los `TIMING stt=… audio=… endpoint_wait=…` para el antes/después.
   Tunear `JARVIS_VAD_SPEECH_THRESHOLD` si hace falta (bajar aguanta más el turno).

**Siguiente tarea de código (se puede en notebook):** Fase C paso 2 — turn-detector semántico
(SmartTurn / clasificador de fin-de-turno) que consulte el transcript parcial **encima** del VAD, para
no cerrar en pausas "pensativas". Punto de enganche: la decisión de corte en `_capture_utterance`.

## Risks / surprises
- **Interfaz ONNX de Silero v5 asumida** (inputs `input`/`state`/`sr`, outputs `[prob, stateN]`, estado
  `(2,1,128)`) — no verificable en el notebook (onnxruntime no instalado ahí). Mitigado: nombres de
  input resueltos dinámicamente + fallback grácil a RMS si algo falla al cargar/inferir. **Confirmar en
  el Hub** que carga e infiere (si el orden de outputs difiere, ajustar `_infer`).
- Precisión float32: las probabilidades vuelven como float32 (0.95 → 0.94999…); los tests usan
  `pytest.approx`.
- `test_main.py` no colecta en el notebook por `ddgs` ausente en el venv (dep de jarvis-core no
  instalada) — **preexistente y ajeno**, falla en el import de `jarvis_core.tools.builtins` antes de
  llegar a mi código.

## Tests / validation status
- **Unit:** ✅ host-client **130 pasan** (`test_vad.py` 13 + `test_loop.py` 2 nuevos), ignorando
  `test_main.py` (env sin `ddgs`, preexistente). ruff check+format limpios; mypy limpio en el src tocado
  (`vad.py`/`loop.py`/`config.py`/`main.py`). ruff limpio en `voice.py` (TUI).
- **Integration:** no corrida (requiere modelo/Hub).
- **Manual smoke:** ⏳ diferido al Hub (descarga del modelo + voz).

## Smoke tests pendientes (gate para avanzar)
- ST — Silero VAD en el Hub: hablar pausado sin que corte palabras, y `TIMING` mejora/igual vs RMS (⬜ pending)

## Token / time budget used
~1 sesión (< 2h activos). Lectura de docs + implementación VAD + tests + handoff.
