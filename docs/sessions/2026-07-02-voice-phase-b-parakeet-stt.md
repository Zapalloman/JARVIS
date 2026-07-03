# Session handoff — Voz Fase B: Parakeet-TDT STT local (sherpa-onnx) + lever #0 e2e

## Date
2026-07-02

## Phase / sub-phase
Fase 3 (Capabilities) · **Voz Fase B — STT local Parakeet-TDT-0.6b-v3 vía sherpa-onnx** (plan A→D en
`docs/research/voice-stack-2026.md`; KI-34). Con esto quedan A, A', B y C shipped; solo falta D
(streaming). Sesión desde el **notebook** (sin modelos) → alcance = código + tests unitarios; smoke
real diferido al Hub (ST-20).

## Goal of this session
Reemplazar la dependencia de nube del STT (Groq) por **Parakeet-TDT-0.6b-v3** local vía
**sherpa-onnx** — D4-limpio, sin latencia de red, top-tier en precisión, 25 idiomas incl. ES/EN,
int8 ~640 MB (cabe en la 1650S o corre en CPU). Mismo patrón dependency-light + degradación grácil
que Silero VAD / Smart Turn (Fase C).

## What was done
- **Pre-fase — revisión general del repo (pedida por Javier):** las 3 suites verdes (core 696 +
  host-client 157 + tui 100), ruff/mypy limpios en host-client. **Fix commiteado (`c3f4885`):**
  `test_google_gmail.py::test_execute_request_translates_api_not_enabled` importaba
  `googleapiclient` directo y rompía sin el extra `google` → guard `pytest.importorskip` (patrón
  del skip de spaCy). **Hallazgos propuestos (NO implementados):** (1) throttlear la evaluación de
  Smart Turn (hoy ~cada 80 ms en silencio; medido ~11 ms el log-mel + ~12 ms ONNX → ~25-30 % de un
  core durante pausas, sync en el event loop) — validar primero en Hub con TIMING; (2) `voice.py`
  construye `MicCapture` sin `sample_rate`/`chunk_samples` del config (inconsistente con `main.py`)
  y su `except Exception` genérico resetea el config de mic si algo lanza; (3) nit:
  `_record_seconds` divide por cero si `JARVIS_ENROLL_DURATION < 0.8s`. **Carry-over muerto:** el
  problema de `ddgs`/`test_main.py` del handoff anterior ya no se reproduce (6 tests pasan).
- **Research de interfaz (WebFetch a k2-fsa):** modelo oficial
  `sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2` (releases `asr-models` de k2-fsa/sherpa-onnx;
  encoder 622 MB + decoder + joiner + tokens.txt + `test_wavs/`). API:
  `OfflineRecognizer.from_transducer(encoder, decoder, joiner, tokens, num_threads, provider,
  model_type="nemo_transducer", decoding_method="greedy_search")` → `create_stream()` →
  `accept_waveform(rate, float32[-1,1])` → `decode_stream()` → `stream.result.text`. El
  `model_type` explícito es crítico (el default asume zipformer y no carga).
- **`apps/core/src/jarvis_core/stt/parakeet.py` (NUEVO):** `ParakeetSTTEngine(STTEngine)` —
  recognizer **inyectable** (tests sin sherpa/modelo), lazy `load()` público (para prewarm),
  `_decode_wav` (WAV 16-bit → float32 mono, downmix estéreo, rate passthrough — sherpa resamplea),
  resolución de archivos int8-preferido/fp32-fallback, transducer sin señales de confianza →
  `no_speech_prob/avg_logprob = None` (el gate anti-alucinación los ignora; Parakeet no comparte el
  modo de fallo de Whisper). `make_parakeet_stt()` → `None` si falta sherpa-onnx o el modelo
  (contrato de `make_silero_vad`/`make_smart_turn`).
- **`config.py` (core Settings):** `JARVIS_STT_BACKEND` acepta `parakeet`;
  `JARVIS_PARAKEET_MODEL_DIR` (default `<data_dir>/stt_models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8`),
  `JARVIS_PARAKEET_PROVIDER` (cpu|cuda), `JARVIS_PARAKEET_NUM_THREADS` (2). Helper
  `resolved_parakeet_model_dir()`.
- **Cableado:** `voice.py` (TUI) — cadena **parakeet → groq → whisper** (parakeet solo si el
  backend lo pide; groq/whisper idénticos a antes → cero regresión) + prewarm del encoder off el
  hot path (con try/except logueado). `main.py` (host) — mismo patrón, prewarm vía
  `_background_tasks`.
- **Deps:** `sherpa-onnx>=1.10` en el extra `audio` de core (wheel CPU; CUDA es build aparte, ver
  ST-20) + override mypy `sherpa_onnx`.
- **Docs:** `.env.example` sección STT (backend + comando de descarga + 3 vars);
  `docs/known-issues.md` KI-34 → Fase B SHIPPED; `docs/smoke-test-diary.md` → **ST-20** con el
  how-to del Hub (uv sync --extra audio, tarball, test de integración, gate por voz, nota GPU);
  README status.
- **Tests (todos verdes en el notebook):**
  - `test_stt_parakeet.py` (15) — fake recognizer: texto/idioma/duración, fallback de idioma,
    tag `<|en|>` limpiado, float32 normalizado + rate passthrough, downmix estéreo, rechazo
    no-16-bit, texto vacío pasa vacío, disponibilidad/degradación, resolución int8/fp32/tokens.
  - `test_stt_parakeet_integration.py` (2, **Hub-only**) — contra el modelo real: carga con
    `nemo_transducer` y transcribe un WAV de `test_wavs/` del tarball con texto no vacío. Se
    **salta** en el notebook.
- **Lever #0 end-to-end (SHIPPED, segunda mitad de la sesión):** el tramo LLM+TTS que corre del lado
  TUI (vía `text_sink`) ahora se mide. `loop.py` expone **`last_speech_end`** (fin de captura −
  silencio final medido); nueva **`LatencyProbe`** en `tui/voice.py` (reloj inyectable, marcas
  idempotentes, guard anti-carrera: audio TTS de un turno barged-in no estampa el nuevo turno);
  `app.py::_voice_watcher` ancla el turno, el `async for chunk` marca el 1er token y
  `speak_sentences` marca el 1er audio y loggea **una vez** por turno:
  `TIMING e2e speech_end→transcript=… transcript→first_token=… first_token→first_audio=…
  speech_end→first_audio=…`. En el Hub, junto con el `TIMING` del loop, queda visible el presupuesto
  completo de latencia por turno.
- **Fixes de la revisión (SHIPPED):** (1) `tui/voice.py` ahora pasa `sample_rate`/`chunk_samples`
  del host-config a `MicCapture` (antes usaba defaults, inconsistente con `main.py`) y la
  construcción de VAD/Smart Turn vive en su **propio try/except** — un detector que lance ya no
  resetea silenciosamente el config de mic; (2) `host/main.py::_record_seconds` ya no divide por
  cero con `JARVIS_ENROLL_DURATION < 0.8s` (`max(1, total_chunks // 10)`).
- **Depuración de docs vs realidad (tercer bloque, pedida por Javier):** al proponer trabajo sobre
  los KIs abiertos, Javier corrigió: **la política vigente es browser-first** ("todo por el
  browser, nada por APIs — solo para sacar info, no manejar nada") y varios KIs estaban
  desactualizados. Aplicado: **roadmap §3g marcado ✅ shipped** (3g.1/3g.2/3g.3 + migración
  BrowserOS-MCP, mayo-junio — el roadmap no se había marcado) con la nota del pivote; **KI-28**
  (líneas de fix API→browser obsoletas; queda solo revalidación live, prioridad Alta→Media);
  **KI-24** (casi obsoleto bajo browser-first, Media→Baja); **KI-21** (extracción PDF/DOCX por API
  solo si se mantiene la lectura API, Media→Baja). Política guardada en memoria
  (`project_browser_first_policy`).

## Decisions taken in this session
- **Engine en `jarvis_core/stt/` (no en host-client):** ahí viven todos los STT engines y así lo
  usan TUI y host sin duplicación.
- **Cadena de fallback parakeet → groq → whisper** en vez de reemplazo duro: con
  `JARVIS_STT_BACKEND=parakeet` y el modelo ausente, la voz sigue funcionando exactamente como hoy.
  El backend default sigue siendo el actual (`groq` en el .env de Javier) hasta validar ST-20.
- **sherpa-onnx en el extra `audio` de core** (no dependencia dura): wheel autocontenido, CPU por
  default; CUDA queda como paso opcional del Hub documentado en ST-20.
- **`rate` passthrough en `accept_waveform`** (no resamplear a mano): sherpa-onnx resamplea
  internamente al rate del feature extractor; nuestro pipeline emite 16 kHz igualmente.
- **Sin señales de confianza** (transducer): se deja `None` y el gate del loop los ignora — no se
  inventan valores.

## What is NOT done (carry-over)
- **ST-20 en el Hub** (gate de Fase B): descargar el tarball (~640 MB), correr
  `test_stt_parakeet_integration.py`, poner `JARVIS_STT_BACKEND=parakeet` y validar por voz ES/EN
  + mirar `TIMING stt=…` vs Groq. GPU (provider cuda) opcional después de que CPU funcione.
- **ST-18/ST-19 en el Hub** (gate de Fase C, sesión anterior): siguen pendientes; conviene validar
  los tres en la misma sesión de Hub.
- **Fase D — streaming** STT→LLM→TTS (última del plan de voz).
- **Throttle de Smart Turn** (hallazgo de la revisión): decidir DESPUÉS de ver los TIMING del Hub;
  hoy evalúa ~cada 80 ms de silencio (~20-25 ms/eval en CPU).
- ~~Alinear el registro de tools con browser-first~~ **HECHO (mismo 2026-07-02, Javier
  confirmó):** mutadores API (`gmail_send`/`gmail_draft`/`calendar_create_event`)
  **desregistrados** de `cli.py` + `tui/app.py`; las read-only (`gmail_search/read`,
  `calendar_list_events`, `drive_*`) se quedan como camino rápido de info. Las clases siguen en
  `builtins` (con sus tests) por si la política cambia. KI-24 aplica ahora solo a la lectura.
- **Voz final = clonación XTTS-v2** (sample de Javier, a futuro).
- Pendientes live previos: KI-33 (TTS sample rate), KI-35 (brevedad correo), KI-36 (eco).

## How to retake
1. **En el Hub:** seguir `docs/smoke-test-diary.md` §ST-18/ST-19 (Fase C) y **§ST-20** (Fase B).
   Los tres smoke tests comparten sesión cómodamente. Antes: `git pull` (el notebook pushea esta
   sesión).
2. Si ST-20 pasa → cambiar `JARVIS_STT_BACKEND=parakeet` en el `.env` del Hub y medir unos días.
3. **Siguiente código (notebook-viable):** Fase D (streaming) es la única fase de voz restante,
   pero es medio-alta en riesgo y conviene tener B+C validadas primero. Alternativa fuera de voz:
   Fase 3g del roadmap (modalidad de ejecución) — la sub-fase más baja sin terminar.

## Risks / surprises
- **Interfaz sherpa-onnx asumida de docs oficiales** (no ejecutada aquí: el notebook no tiene la
  lib ni el modelo). Mitigado: firma verificada contra el código fuente de
  `offline_recognizer.py` upstream + test de integración Hub-only que transcribe audio real del
  tarball. Si `from_transducer` difiere en la versión instalada → ajustar `parakeet.py::load`.
- **`uv run` re-sincroniza el venv al tocar pyproject** y desinstala extras no pedidos (me pasó:
  se cayó `dev` al añadir sherpa-onnx). En el Hub usar `uv sync --extra audio --extra dev` para
  tener ambos.
- **Latencia de carga:** el encoder int8 (~620 MB) tarda segundos en cargar → prewarm en
  background en ambos clientes; si el prewarm falla, la primera transcripción reintenta y muestra
  el error.
- El wheel pip de sherpa-onnx es **CPU-only**; `provider=cuda` sin el build CUDA cae a CPU con
  warning de onnxruntime (no crashea), pero hay que instalarlo aparte para GPU real.

## Tests / validation status
- **Unit:** ✅ core **710 pasan** (+15 nuevos, y el fix de Gmail pasa de failed a skip correcto en
  el notebook), host-client **158** (+1 `last_speech_end`), tui **107** (+7 `LatencyProbe`/e2e).
  ruff check+format limpios en todo lo tocado; mypy limpio en `parakeet.py`, `config.py`, ambos
  tests nuevos, `main.py` (host) y todo `src/` de host-client.
- **Integration:** `test_stt_parakeet_integration.py` **se salta** en el notebook (correcto);
  ⏳ corre en el Hub.
- **Manual smoke:** ⏳ diferido al Hub (ST-20, junto con ST-18/ST-19).

## Smoke tests pendientes (gate para avanzar)
- ST-18 — Silero VAD en el Hub (⬜ pending)
- ST-19 — Smart Turn v3 en el Hub (⬜ pending)
- ST-20 — Parakeet-TDT STT local en el Hub: integración verde + voz ES/EN correcta + `TIMING stt`
  ≤ Groq + degradación grácil sin modelo (⬜ pending)

## Token / time budget used
~1 sesión. Revisión general del repo + fix test env + research sherpa-onnx + engine + cableado +
tests + docs + handoff.
