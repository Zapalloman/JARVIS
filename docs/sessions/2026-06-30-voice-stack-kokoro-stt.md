# Session handoff — Voz Fase A: investigación profunda + STT fix + Kokoro TTS local

## Date
2026-06-30

---

## TL;DR
Javier validó live el navegador (**Gmail y YouTube por voz funcionan** → KI-32 ✅) y reportó 3 dolores
de voz: (1) el STT "saca otro texto parecido", (2) la voz ES de Piper "no pega con Jarvis", (3) la
latencia sigue alta. Encargó **investigación profunda en la web** de cómo lo hacen otros asistentes y
cuál es la mejor solución.

Entregado:
1. **Investigación profunda** → `docs/research/voice-stack-2026.md`. La industria convergió en
   **Parakeet (STT) + Kokoro (TTS) + Silero VAD + turn-detector semántico** (receta Modal: 1 s
   voz-a-voz). Plan priorizado **A→D**. NO migrar a speech-to-speech (rompe local-first/D4/router).
2. **Fase A shipped (código + tests, NO commiteado aún → ver más abajo):**
   - **STT fix** (arregla "texto parecido"): Groq `whisper-large-v3` completo (no `-turbo`) +
     `prompt` de sesgo + `temperature=0`.
   - **TTS Kokoro local** (arregla "no pega"): nuevo `KokoroTTSEngine` (kokoro-onnx, CPU, ~4.5x
     realtime). `voice.py` prefiere **Kokoro → Piper → EdgeTTS**.

**PIVOTE tras feedback live (2026-06-30):** Javier **rechazó todas las voces de catálogo** (Piper,
EdgeTTS, Kokoro ES): "no es lo que busco". Y el STT le cuesta su **acento chileno** (alucina
"parecido"; Whisper ~88-91 % en chileno). **Decisiones:**
1. **Voz final = clonación XTTS-v2** (Javier dará un sample de la voz que elija; cross-lingual) — a futuro.
2. **Usar Jarvis EN INGLÉS mientras tanto** (es bilingüe) → español/chileno aparcado.
3. Voz EN **bm_daniel** (Kokoro, elegida por Javier) como default; `JARVIS_STT_LANGUAGE=en` en `.env`.

---

## What was done

### Investigación (escrita en disco)
`docs/research/voice-stack-2026.md` — panorama 2026 (OpenAI/Gemini/Moshi speech-to-speech;
Pipecat/LiveKit/Modal pipeline modular), benchmarks STT (Parakeet/Whisper/Canary/Moonshine),
comparativa TTS (Kokoro/XTTS/Chatterbox/Piper), turn-taking (VAD fijo vs Silero vs semántico), y un
**plan A→D para Jarvis**. Corrige una suposición de Javier: el `/voice` de Claude Code **no** es
offline (manda audio a Anthropic).

### Código (Fase A)
- **STT** `apps/core/src/jarvis_core/stt/groq_engine.py`: `_DEFAULT_MODEL="whisper-large-v3"`
  (overridable `JARVIS_GROQ_STT_MODEL`), `_DEFAULT_PROMPT` con "Jarvis"+ES/EN (overridable
  `JARVIS_GROQ_STT_PROMPT`, vacío lo desactiva), `temperature=0`. Quitados 2 `type: ignore` muertos.
  Tests nuevos en `apps/core/tests/test_stt.py` (3).
- **TTS** `apps/core/src/jarvis_core/tts/kokoro_engine.py` (NUEVO): wrapper kokoro-onnx → WAV.
  Lazy-load + `prewarm()`. Voces por env `JARVIS_KOKORO_VOICE_ES/_EN`. Defaults: ES `em_alex`,
  EN `bm_george` (británico, mayordomo). Exportado en `tts/__init__.py`. Tests `test_kokoro_tts.py` (7).
- **Wiring** `apps/tui/src/jarvis_tui/voice.py`: cadena de fallback Kokoro→Piper→EdgeTTS; prewarm de
  Kokoro en arranque; log dinámico del modelo STT. (Limpieza: 2 `type: ignore` muertos + `sounddevice`
  al override mypy.)
- **Deps:** `kokoro-onnx>=0.4` al venv del TUI; `numpy>=1.26` declarado en core (lo importa el engine).
  `uv.lock` de core y tui regenerados.
- **Modelos:** `data/tts_models/kokoro/{kokoro-v1.0.onnx, voices-v1.0.bin}` descargados (gitignored,
  bajo `data/`). Verificado `git check-ignore`.

### Verificación
- **Tests:** ✅ core **697** (10 nuevos) · host **123** · tui **98**. ruff/format limpios.
  mypy: **tui limpio**; core limpio en lo tocado (errores restantes de `edge_tts_engine.py`,
  `web_search.py`, `orchestrator.py` son **pre-existentes y ajenos**).
- **Smoke real** del engine Kokoro desde el venv del TUI (modelos reales): sintetiza WAV ES (24 kHz)
  y EN ok. Latencia: 0.86 s para 3.9 s de audio (~4.5x realtime en CPU).
- **Muestras enviadas a Javier:** EdgeTTS (alvaro/jorge/alonso) + Piper davefx (referencia) y luego
  Kokoro ES (em_alex/em_santa/ef_dora). **Sin escuchar aún** ("vamos probándolas luego").

---

## Decisiones de esta sesión
- **Pipeline modular, NO speech-to-speech.** Los s2s (OpenAI/Gemini/Moshi) ganan latencia pero rompen
  local-first, D4 y el router multi-LLM. Optimizamos cada etapa (como Modal/Pipecat/LiveKit).
- **Trío objetivo = Parakeet + Kokoro + Silero/SmartTurn** (la receta Modal de 1 s), por ser a la vez
  el más rápido, preciso y D4-limpio, y caber en la 1650S 4 GB.
- **Kokoro sobre EdgeTTS** para D4: EdgeTTS suena algo mejor pero manda el texto hablado (resúmenes de
  correo) a Microsoft. Kokoro es local. Si Javier no aguanta las 3 voces ES de Kokoro, plan B =
  **Chatterbox** (clona voz, MIT, pide GPU) o aceptar EdgeTTS con el tradeoff explícito.
- **STT: stopgap Groq large-v3 ahora; Parakeet local después (Fase B).** No reescribir el STT hoy.

## Update 2 (misma sesión, tras probar)
Javier reinició y "la voz y el idioma no cambiaron". **Diagnóstico por log** (`/tmp/jarvis-tui.log`):
el STT **sí** pasó a inglés (transcribió "So, Jervis." / "Who are you doing?"), pero **no había TTS**.
**Bug real:** el TUI sintetiza vía `VoiceController.speak_sentences()`/`play_response()` (NO la ruta de
`loop.py`), y ambos tenían `language="es"` fijo → hablaba con voz ES (em_alex) aunque conversaras en
inglés. **Fix (`b9f2bb6`):** `VoiceController._tts_language` se resuelve del STT configurado en
`start()`; ambas rutas TTS lo usan por defecto. English-first → bm_daniel. Tests de regresión (2).
**Fase C arrancada (`b57db70`):** instrumentación de latencia STT en `loop.py` (lever #0): loguea
`TIMING stt=… audio=… (…x realtime) endpoint_wait=…` por turno. Sin cambio de comportamiento.
**✅ VALIDADO LIVE (Javier, 2026-06-30):** "ahora sí en inglés funciona eso." English-first con
bm_daniel operativo.
**Próximo paso Fase C = Silero VAD** para el endpointing (reemplaza el RMS fijo de 0.8 s que corta
palabras). **DECIDIDO con Javier: usar `onnxruntime`-Silero** (ligero, sin torch, ~2 MB, matchea el
patrón ONNX de Kokoro/Parakeet). Toca el proceso de captura (`host-client/capture.py`/`loop.py`).

## What is NOT done (carry-over)
- **TTS final = clonación XTTS-v2** de un sample que dará Javier (no más catálogo). Montar el engine
  cuando lo pase. Cross-lingual → servirá también para español cuando se retome.
- **STT-ES (chileno) diferido** hasta retomar español → entonces Parakeet local / fine-tune LatAm.
  Mientras: inglés (bm_daniel + `JARVIS_STT_LANGUAGE=en`).
- **Fase C — turn-taking** (Silero VAD + turn-detector semántico) — el arreglo de fondo a cortes+latencia.
- **Fase B — STT local Parakeet** (sherpa-onnx, INT8, ES+EN) — D4-limpio, sin red.
- **Fase D — streaming** STT→LLM→TTS.
- **Instrumentar latencia** (lever #0) — medir antes de seguir optimizando.
- **KI-36 (eco)** sigue abierto; **KI-35/KI-33** pendientes de validación live.

## Setup en un DISPOSITIVO NUEVO (importante — cosas gitignored que NO viajan por git)
Al hacer `git pull` en otra máquina faltan 3 cosas locales:
1. **Modelos Kokoro** (gitignored bajo `data/`): descargar a `data/tts_models/kokoro/`:
   - `kokoro-v1.0.onnx` y `voices-v1.0.bin` de
     `https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/`.
   (Sin ellos, el TUI cae a Piper→EdgeTTS.) Los modelos Piper ES/EN siguen en `data/tts_models/`.
2. **`.env`** (gitignored): setear `JARVIS_STT_LANGUAGE=en` (inglés-first) y las keys
   (`GROQ_API_KEY`, `OPENCODE_API_KEY`, etc.). Copiar del dispositivo actual.
3. **Venvs / deps nuevas:** `cd apps/tui && uv sync` (trae `kokoro-onnx`); `cd apps/core && uv sync`
   (trae `numpy`). Patrón por-app [[project_per_app_venvs_extras]].

## How to resume (siguiente sesión)
1. Lee este handoff + `docs/research/voice-stack-2026.md` + `docs/known-issues.md` (KI-34) +
   `docs/sessions/latest.md`.
2. Si es un dispositivo nuevo, haz el "Setup" de arriba primero.
3. **Trabajo activo = Fase C, paso Silero VAD (onnxruntime), YA DECIDIDO:**
   - Añadir `onnxruntime` + el modelo silero_vad ONNX (~2 MB) al venv/data del host-client.
   - Wrapper VAD que dé probabilidad de voz por chunk (captura = 16 kHz, chunks de 1280 muestras/80 ms
     → trocear a ventanas de 512 para Silero v5).
   - En `loop.py::_capture_utterance` reemplazar el corte por RMS (`_rms(chunk) < silence_threshold`)
     por la probabilidad de Silero; mantener RMS como fallback. Usar la instrumentación `TIMING …`
     (ya en `loop.py`) para medir antes/después.
   - Después: turn-detector semántico (SmartTurn) sobre el transcript parcial.
4. Memorias: [[project_voice_stack_target]], [[project_llm_voice_stack]], [[reference_stt_backend]],
   [[reference_tui_logs]], [[feedback_no_claude_in_commits]], [[project_per_app_venvs_extras]].

## Tests / validation status
- Unit: ✅ core 697, host 123, tui 98. ruff/mypy limpios en lo tocado (tui 100%).
- Engine Kokoro: ✅ smoke real ES/EN.
- Live por voz (Javier): ⏳ elegir voz + confirmar STT.
