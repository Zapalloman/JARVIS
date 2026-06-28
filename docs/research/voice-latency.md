# Research — Voice pipeline latency (STT/TTS)

> Investigación 2026-06-28 (pedido de Javier tras cerrar la latencia del LLM y del navegador:
> "STT y TTS no es muy rápido; he visto asistentes mucho más rápidos, al parecer hay mejor opción
> que Groq"). Objetivo: entender dónde está la latencia real del pipeline de voz y trazar un plan
> priorizado, igual que `browser-agent-latency.md`. Relacionado con [[KI-34]] (y [[KI-30]] para el
> TTFT del LLM, que es aparte). Métrica objetivo: **fin-de-habla → primer audio de respuesta**.

## TL;DR para nuestro caso

La latencia percibida por voz **no la domina Groq**. El presupuesto fin-de-habla → primer audio se
reparte aprox. así (medido a ojo, falta instrumentar — ver lever #0):

| Etapa | Coste actual aprox. | Qué es |
|-------|--------------------|--------|
| **1. Endpointing (VAD)** | **~1.5 s** | `silence_seconds=1.5` en `loop.py`: esperamos 1.5 s de silencio sostenido **antes** de cerrar la frase y disparar el STT. Coste **fijo** en cada turno. |
| 2. STT | ~0.4–0.9 s | Subimos el WAV completo a Groq `whisper-large-v3-turbo` (red + inferencia). No es streaming: empieza recién al terminar (1). |
| 3. LLM TTFT | ~2 s | gateway de OpenCode Go ([[KI-30]], aparte de esto). |
| 4. TTS 1ª frase | ~0.4–0.7 s | EdgeTTS (cloud) → MP3 → **subprocess ffmpeg** MP3→WAV por frase → resample. |
| 5. Playback | ~ms | `sd.play` (ya resampleado, [[KI-33]]). |

**La palanca #1 es el endpointing (1.5 s fijos), no el motor de STT.** Bajar ese silencio y/o usar
detección de fin-de-turno real recorta ~0.7–0.9 s en **todos** los turnos, gratis. La #2 es **TTS
local** (Piper ya está cableado, solo faltan los modelos) → elimina red + ffmpeg. La #3 es decidir
STT local-GPU vs cloud, con el filtro de **D4** (privacidad) por delante.

## Restricciones nuestras (no las pierdas de vista)

- **D4 / privacidad:** STT y TTS de contenido personal (dictar correos, leer banca) **envían voz/texto
  a un tercero** si son cloud. Groq y EdgeTTS no son zero-retention garantizado. El camino D4-limpio
  es **local**. Igual que descartamos NIM para Gmail ([[reference_nim_privacy_no_personal_data]]),
  STT/TTS cloud de contenido sensible es un riesgo a sopesar, no un default.
- **Hardware (D2):** GTX 1650 Super **4 GB** (hoy ~3.4 GB libres) + Ryzen 7 5800X. Alcanza para
  faster-whisper `small`/`distil-large-v3` int8 en GPU (large-v3 int8 ≈ 2.5 GB en otras GPUs) y para
  Kokoro-82M (<1 GB). La 1650S es **lenta** comparada con una 40xx → hay que medir el RTF real, no
  asumir los números de los blogs (hechos en 3090/4070/5090).
- **Bilingüe ES/EN (D5):** cualquier reemplazo debe mantener ES+EN. Piper tiene voces ES/EN (ya
  configuradas: `es_ES-davefx-medium`/`en_US-lessac-medium`); Kokoro v1 soporta ES; Groq/Deepgram/
  AssemblyAI son multilingües.

## Estado actual del pipeline (lo que ya tenemos)

- **STT:** `GroqSTTEngine` (`whisper-large-v3-turbo`, cloud). Existe también `WhisperSTTEngine`
  (faster-whisper) pero `voice.py` lo instancia en **`small`/`cpu`/`int8`** (lento y alucina,
  [[KI-14]]) — el default de la clase es `cuda`/`int8_float16`, **nunca lo usamos en GPU**.
- **TTS:** `voice.py` **prefiere Piper (local)** si hay modelos en `data/tts_models/`, si no cae a
  `EdgeTTSEngine` (cloud). Hoy no hay modelos → siempre EdgeTTS. EdgeTTS hace MP3→WAV con un
  **subprocess ffmpeg por frase**.
- **TTS ya es streaming por frase:** `speak_sentences` sintetiza y reproduce frase-a-frase mientras
  el LLM aún genera ✅. El primer audio sale tras la 1ª frase, no tras la respuesta completa.
- **Endpointing:** RMS casero en `loop.py` (`silence_threshold=0.01`, `silence_seconds=1.5`), no un
  VAD neuronal. faster-whisper trae Silero VAD pero solo lo usamos como filtro dentro del STT, no
  para cerrar el turno.

## Hallazgos del mercado (2026)

### STT
- **Streaming + fin-de-turno integrado es lo nuevo.** Deepgram **Flux** (abr-2026) es "conversational
  STT" con **end-of-turn detection** integrado, EOT mediana **<300 ms** — justamente lo que nuestro
  `silence_seconds=1.5` hace a mano y lento. AssemblyAI Universal-3 Pro Streaming ~150 ms P50;
  ElevenLabs Scribe v2 Realtime ~150 ms; OpenAI Realtime ~300 ms+. Todos **cloud** (ojo D4).
- **Groq** sigue siendo el **más rápido para batch** (no-streaming): whisper-large-v3 10–20× RT,
  ~$0.04/h. Para nuestro patrón (frase corta, transcribir al terminar) es razonable; el problema no
  es Groq, es que arranca recién tras los 1.5 s de silencio + la subida del WAV entero.
- **Local-GPU:** faster-whisper (CTranslate2 int8) ≈ 4× vs OpenAI y ~40% menos VRAM; `distil-large-v3`
  es el checkpoint *latency-critical* y es compatible con faster-whisper. En 4 GB caben `small`/`base`
  (rapidísimos) o `distil-large-v3` int8 ajustado. whisper.cpp `--stream` y faster-whisper+Silero VAD
  permiten transcripción incremental (~0.5–2 s detrás del habla según modelo).

### TTS
- **Kokoro-82M** es el rey de la latencia: ~28 ms al primer audio en RTX 5090, RTF 0.03 en 3090,
  <1 GB VRAM, streaming por chunks. Soporta ES. Mejor calidad/latencia que Piper **si** hay GPU.
- **Piper** es 2º en velocidad, **CPU-first**, ya integrado en nuestro código, voces ES/EN listas.
  Self-host elimina los 50–200 ms de red del cloud y, en nuestro caso, **el subprocess ffmpeg**.
- **EdgeTTS** (lo actual): gratis y buena voz, pero **cloud** (red + D4) y con el coste extra del
  ffmpeg por frase.

## Plan concreto para Jarvis (priorizado)

> A discutir antes de implementar (regla del repo). Nada implementado en esta sesión.

0. **Instrumentar primero (barato, habilita todo lo demás).** Añadir timestamps al pipeline:
   fin-de-habla → STT-listo → 1er-token-LLM → 1er-audio. Sin medición real estamos optimizando a
   ciegas (la tabla de arriba es estimada). Un script tipo `bench_voice_latency.py` o logs con
   deltas. **Hacer antes de cambiar motores.**

1. ✅ **HECHO (2026-06-28) — Bajar el endpointing.** `silence_seconds` default 1.5 → **0.8 s**
   (`host-client/config.py`, env `JARVIS_SILENCE_SECONDS`) y **cableado en el TUI** (`voice.py` no lo
   pasaba → usaba 1.5; ahora lee `host_cfg.silence_seconds/threshold`). El host-client standalone ya
   lo pasaba. Recorta ~0.7 s en cada turno. Riesgo: cortar a quien habla pausado → subible por env.
   Test: `host-client/tests/test_config.py`. **Siguiente nivel (no hecho):** **Silero VAD** (ya
   disponible vía faster-whisper) para cerrar el turno por probabilidad de habla en vez de RMS+tiempo
   fijo — más robusto que un umbral fijo.

2. ✅ **HECHO (2026-06-28) — TTS local con Piper.** Descargados los modelos ES/EN a `data/tts_models/`
   (`es_ES-davefx-medium`, `en_US-lessac-medium`, gitignored) → `voice.py` ya prefiere Piper solo.
   Añadido `piper-tts>=1.4` al venv del TUI (faltaba; estaba solo en el extra `audio` de core →
   patrón [[KI-17]]). Elimina la red de EdgeTTS **y** el subprocess ffmpeg por frase, y es
   **D4-limpio**. Verificado: `PiperTTSEngine.synthesize` produce WAV ES/EN. Si la calidad/latencia
   de Piper en CPU no convence, evaluar **Kokoro-82M en GPU** (mejor, pero compite por los 4 GB con
   el STT-GPU y el detector de [[KI-28]] — hay que presupuestar VRAM).

3. **STT: decidir local-GPU vs cloud con D4 por delante.** Benchmarkear `faster-whisper`
   `distil-large-v3`/`small` int8 **en la 1650S (GPU)** contra Groq, midiendo TTFT real y WER ES/EN
   sobre audio tuyo. Si el RTF en la 1650S es aceptable → **local** (D4-limpio, sin red, sin subir el
   WAV). Si la GPU no da → quedarse en Groq para chitchat y reservar lo local solo para contenido
   sensible (correos/banca), o evaluar streaming cloud (Deepgram Flux por su EOT) **asumiendo el
   coste D4**. Reusa el patrón de benchmark del navegador (`bench_tool_models.py`).

4. **STT en streaming (true incremental).** Transcribir mientras el señor habla (whisper.cpp
   `--stream` / faster-whisper incremental / Deepgram Flux) en vez de esperar el fin de la frase.
   Es el cambio más grande de arquitectura del loop de captura; dejarlo para el final, cuando 1–3
   estén validados y medidos.

5. **Pulir el TTS por frase.** Ya es streaming; asegurar que la **1ª frase de la respuesta sea corta**
   (sinergia con [[KI-35]]: en modo navegador la respuesta es 1 frase → primer audio casi inmediato).
   Mantener el cap de número/markdown (`strip_for_tts`) que ya evita cortes raros.

## VRAM budget (4 GB, a vigilar)

Si vamos a STT-GPU **y** TTS-GPU **y** el detector de intención de [[KI-28]] (all-MiniLM, torch),
los tres compiten por ~3.4 GB. Plausible: detector (~0.1 GB) + faster-whisper small int8 (~0.5 GB) +
Kokoro-82M (~1–2 GB con buffers). distil-large-v3 aprieta. Medir uso real antes de comprometer; si no
cabe todo, Piper-CPU para TTS libera la GPU para el STT.

## Fuentes
- Coval — *Best STT Providers 2026: Independent Benchmarks*:
  https://www.coval.ai/blog/best-speech-to-text-providers-in-2026-independent-benchmarks-and-how-to-choose/
- Deepgram — *Best Speech-to-Text APIs in 2026* (Nova-3 / Flux EOT):
  https://deepgram.com/learn/best-speech-to-text-apis-2026
- AssemblyAI — *Best APIs and models for real-time speech recognition 2026*:
  https://www.assemblyai.com/blog/best-api-models-for-real-time-speech-recognition-and-transcription
- Northflank — *Best open-source STT model 2026 (benchmarks)*:
  https://northflank.com/blog/best-open-source-speech-to-text-stt-model-in-2026-benchmarks
- SYSTRAN/faster-whisper (CTranslate2, distil-large-v3, Silero VAD):
  https://github.com/SYSTRAN/faster-whisper
- Modal — *Choosing between Whisper variants (faster-whisper, WhisperX, insanely-fast)*:
  https://modal.com/blog/choosing-whisper-variants
- CodeSOTA — *Best TTS Models 2026* (Kokoro Elo/latency):
  https://www.codesota.com/guides/tts-models
- GIGAGPU — *TTS Latency Benchmarks* (Kokoro 28ms, Piper):
  https://gigagpu.com/tts-latency-benchmarks/
- Spheron — *Deploy Open-Source TTS on GPU Cloud: Kokoro, Fish Speech (2026)*:
  https://www.spheron.network/blog/deploy-open-source-tts-gpu-cloud-2026/
