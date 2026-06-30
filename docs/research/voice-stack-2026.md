# Research — Mejor stack de voz local 2026 (STT + TTS + turn-taking)

> Investigación profunda 2026-06-30 (pedido de Javier tras validar Gmail/YouTube por voz): el STT
> "le cuesta comprender, sale otro texto parecido"; la voz ES de Piper (`es_ES-davefx`) "no pega con
> Jarvis"; y la latencia de respuesta sigue alta. Encargo explícito: investigar a fondo cómo lo
> hacen otros asistentes de voz (empresas grandes y proyectos OSS), qué STT/TTS son los mejores hoy,
> y cuál es **la mejor solución que exista** para optimizar Jarvis. Complementa
> `voice-latency.md` (presupuesto de latencia) y se enlaza con [[KI-34]], [[KI-33]], [[KI-30]].

## TL;DR — la respuesta

La industria convergió en 2026 en una arquitectura de pipeline que **mapea exactamente** a lo que
Jarvis necesita. El caso de referencia más limpio es el bot de voz de **Modal** (1 s voz-a-voz, a la
par de servicios propietarios), que usa **Parakeet-TDT-v3 (STT) + LLM chico vía vLLM + Kokoro (TTS)
+ Silero VAD + SmartTurn**. Ese mismo trío de motores es el que recomiendo para Jarvis, porque además
es **offline y D4-limpio** y **cabe en la GTX 1650 4 GB**:

| Pieza | Hoy en Jarvis | Recomendado | Por qué |
|-------|---------------|-------------|---------|
| **STT** | Groq `whisper-large-v3-turbo` (cloud) | **Parakeet-TDT-0.6b-v3** (sherpa-onnx, INT8, GPU) | Offline, ES+EN, ~680 MB, corre en 4 GB, muy preciso y rápido. Mata el "texto parecido" y la red. |
| **TTS** | Piper `es_ES-davefx` (local, robótico) | **Kokoro-82M** (ONNX, CPU) | #1 en TTS Arena ene-2026, español incluido, *faster-than-realtime* en CPU (libera la GPU), Apache-2.0, salida en streaming (TTFB bajo). |
| **Turn-taking** | Silencio fijo `silence_seconds=0.8` | **Silero VAD + turn-detector semántico** (SmartTurn-style) | El silencio fijo o corta palabras (precisión STT) o añade ~1 s. El semántico dispara *antes* del silencio sin cortar. Arregla precisión **y** latencia a la vez. |

Y un dato que corrige una suposición: **el `/voice` de Claude Code NO es offline** — manda el audio a
los servidores de Anthropic. Lo "offline bueno" de la comunidad sale de herramientas locales
(RealtimeSTT, whisper.cpp, VoiceMode) montadas sobre Whisper/Parakeet propios.

---

## 1. Cómo lo hacen los demás (panorama 2026)

### Empresas grandes / speech-to-speech (full-duplex)
- **OpenAI Realtime API / Advanced Voice**, **Gemini Live**: modelos *speech-to-speech* nativos
  (sin pipeline STT→LLM→TTS explícito) → latencia ~300 ms y barge-in natural, pero **cloud, caja
  negra, no encaja con D4** ni con nuestro router multi-LLM.
- **Moshi / Kyutai (Gradium)**: modelo full-duplex 7B, ~160 ms, streaming real. Ahora con APIs
  comerciales (EN/FR/ES/PT/DE). Interesante a futuro, pero 7B no cabe local y rompe la arquitectura
  de router. Lo dejo como *radar*, no como camino.

**Lección:** los speech-to-speech ganan en latencia/naturalidad, pero **sacrifican control,
privacidad y modularidad**. Jarvis es local-first + multi-LLM + automodificable → el **pipeline
modular** (STT/LLM/TTS intercambiables) es la decisión correcta; lo que hay que hacer es **optimizar
cada etapa** como hacen Pipecat/LiveKit/Modal, no migrar a speech-to-speech.

### Frameworks OSS de referencia (de dónde copiar patrones)
- **Pipecat** (frame-based, 68+ integraciones) y **LiveKit Agents** (WebRTC + turn-detector
  semántico, P99 <75 ms): el estándar de facto. Pipeline `Audio→VAD→STT→LLM→TTS→Audio`, cada etapa
  *streaming* concurrente bajo un presupuesto de ~300 ms, con turn-detection e interrupciones.
- **Modal low-latency voice bot** (1 s voz-a-voz): receta concreta = **Parakeet-TDT-v3 + Qwen3-4B
  (vLLM) + Kokoro + Silero VAD + SmartTurn**. Hallazgo clave: para el STT, **el transcript final
  rápido importó más que el streaming de parciales** ("pasar VAD+turn-detection local a Parakeet fue
  más rápido que las implementaciones de streaming open-weights").
- **RealtimeSTT** (KoljaB): arquitectura local lista (Silero VAD + wake word + faster-whisper). En
  Linux (lo nuestro) NeMo/Parakeet sí corre; el bloqueo que reportan es Windows-only.

---

## 2. STT — el detalle (arregla "texto parecido")

**Por qué falla hoy:** usamos `whisper-large-v3-turbo` (más rápido pero **menos preciso** que el
`large-v3` completo: 7.75 % vs 7.4 % WER), **sin `prompt`** (no sesga vocabulario: "Jarvis", nombres)
y **sin `temperature=0`** (deja margen a inventar). Encima el endpointing a 0.8 s puede cortar la
última palabra → Whisper transcribe audio incompleto. Todo eso produce "algo parecido pero no lo que
dije".

**Benchmarks relevantes (Open ASR / Northflank 2026):**

| Modelo | WER | Velocidad (RTFx) | VRAM | Idiomas | Nota |
|--------|-----|------------------|------|---------|------|
| Whisper large-v3 | 7.4 % | ~o.de.m. > realtime | ~10 GB | 99 | no cabe en 4 GB sin cuantizar |
| Whisper large-v3-**turbo** (hoy, vía Groq) | 7.75 % | 216x | ~6 GB | 99 | menos preciso = nuestro bug |
| **Parakeet-TDT-0.6b-v3** | top-tier | muy alto (familia TDT >2000x) | **~0.7–1.5 GB (INT8 ~680 MB)** | **25 europeos incl. ES** | **cabe en 4 GB, offline** |
| Canary-Qwen-2.5B | 5.63 % (líder) | 418x | alto | EN | el más preciso, pero EN-only y pesado |
| Moonshine | ≈ Whisper small/tiny | — | mínima (27 MB) | EN | edge devices |

**Recomendación STT:**
1. **Stopgap inmediato (cero infra):** en `groq_engine.py`, volver a **`whisper-large-v3`** (completo),
   añadir **`prompt`** con contexto ("Jarvis", ES/EN, términos del dueño) y **`temperature=0`**. Mejora
   la precisión ya, sin tocar arquitectura. (La memoria de producción ya decía large-v3, no turbo.)
2. **Objetivo D4-limpio:** **Parakeet-TDT-0.6b-v3 vía `sherpa-onnx`** (INT8, GPU). Offline, ES+EN,
   ~680 MB → cabe junto al embedder de [[KI-28]]. Elimina la nube (la voz del dueño deja de salir a
   Groq), elimina la latencia de red del STT, y es más preciso que turbo. `sherpa-onnx` es un runtime
   ONNX ligero (sin las deps pesadas de NeMo) — encaja con el patrón de venvs por-app [[KI-17]].

> VRAM 4 GB: Parakeet INT8 (~1 GB) en GPU + embedder KI-28 (~0.4 GB) + **Kokoro en CPU** → cabe. El
> LLM es remoto (OpenCode Go [[project_llm_voice_stack]]) → no compite por VRAM.

---

## 3. TTS — el detalle (arregla "no pega con Jarvis")

**Kokoro-82M** es el ganador claro para nuestro caso (confirmado por TTS Arena #1 ene-2026, Modal,
y comparativas Kokoro/XTTS/Chatterbox):
- Español incluido (10 idiomas, 54 voces fijas), calidad **casi neuronal** (muy por encima de Piper,
  que suena audiblemente sintético).
- **Faster-than-realtime en CPU** (3–11x; 36x–210x en GPU) → lo corremos en **CPU y dejamos la GPU
  libre** para Parakeet/embedder.
- **Apache-2.0** (D10-OK), **ONNX** (`kokoro-onnx`), **salida en streaming** → TTFB bajo (clave para
  latencia percibida: empezar a hablar antes de generar toda la frase).
- Sin clonación de voz (da 54 voces prefijadas). Si algún día queremos *la* voz de Jarvis (clonar a
  Paul Bettany), el camino sería **Chatterbox** (MIT, clona con ~5 s, dial de emoción) — pero pide
  GPU y rompe el "GPU libre". Lo dejo como opción futura, no ahora.

**Recomendación TTS:** migrar Piper → **Kokoro-82M (kokoro-onnx, CPU)**. Elegir entre sus voces ES la
que mejor pegue con el mayordomo (probar `ef_*`/`em_*` español y comparar como hicimos con EdgeTTS).
Mantener Piper como fallback duro. D4-limpio, sin red, sin ffmpeg.

---

## 4. Turn-taking / latencia (arregla cortes + lentitud, KI-34)

El silencio fijo es el villano doble: a 0.8 s **corta palabras** (daña STT); subirlo a ~1.5 s **añade
casi 1 s** a cada respuesta. La salida industrial es **detección de fin-de-turno semántica**:
- **Silero VAD** (clasifica voz/silencio por frame, ~10–50 ms, robusto a ruido) como base.
- **Turn-detector semántico** (SmartTurn / LiveKit): lee el transcript parcial y predice fin-de-turno
  por significado → **puede disparar antes de que empiece el silencio** sin cortar frases. LiveKit
  reporta P99 <75 ms; es "lo mejor disponible a inicios de 2026".
- Modal lo resume: Silero VAD + SmartTurn dan "conversación natural: el bot cede a interrupciones
  pero no responde en pausas breves de media frase".

**Recomendación:** instrumentar primero (lever #0 de `voice-latency.md`), luego **Silero VAD + un
turn-detector semántico ligero** reemplazando `silence_seconds` fijo. Esto ataca **a la vez** el
corte de palabras (precisión STT) y la latencia.

---

## 5. Plan priorizado para Jarvis (propuesto, a discutir)

| Fase | Qué | Arregla | Riesgo |
|------|-----|---------|--------|
| **A. TTS Kokoro** | Migrar Piper → Kokoro-82M (kokoro-onnx, CPU); elegir voz ES | "la voz no pega" | bajo |
| **A'. STT stopgap** | Groq `large-v3` completo + `prompt` + `temperature=0` | "texto parecido" (parcial), ya | trivial |
| **B. STT local** | Parakeet-TDT-0.6b-v3 vía sherpa-onnx (GPU, INT8) | precisión + nube + latencia red | medio |
| **C. Turn-taking** | Instrumentar + Silero VAD + turn-detector semántico | cortes + latencia (KI-34) | medio |
| **D. Streaming** | Solapar STT→LLM→TTS; Kokoro streaming (TTFB) | latencia percibida | medio-alto |

Orden sugerido: **A + A'** (impacto inmediato, riesgo bajo, ataca las 2 quejas visibles) → **C**
(instrumentar + turn-taking) → **B** (STT local D4-limpio) → **D** (streaming). Cada una cabe en una
sub-fase <2 h con su handoff.

## Decisión de fondo
- **NO migrar a speech-to-speech** (OpenAI/Gemini/Moshi): rompe local-first, D4 y router multi-LLM.
- **SÍ adoptar el trío de motores de la receta Modal/Pipecat** (Parakeet + Kokoro + Silero/SmartTurn),
  que es a la vez el más rápido, el más preciso *y* el más D4-limpio para nuestro hardware.

## Fuentes
- Northflank — *Best open source STT 2026 (benchmarks)*
- onresonant / Gladia / AssemblyAI — comparativas STT 2026 (Moonshine/Parakeet/Whisper)
- HuggingFace `nvidia/parakeet-tdt-0.6b-v3`; sherpa-onnx docs (NeMo transducer, 25 idiomas incl. ES)
- localaimaster — *Kokoro vs XTTS vs Chatterbox*; codesota TTS leaderboard; TTS Arena
- Modal — *One-second voice-to-voice latency* (Parakeet+Qwen3-4B+Kokoro+Silero+SmartTurn)
- LiveKit — *Turn detection: VAD, endpointing, model-based*; *Sequential pipeline architecture*
- Kyutai/Gradium — Moshi (full-duplex, radar)
- Claude Code docs — *Voice dictation* (confirma: audio va a Anthropic, no offline)
