# Known Issues & Pre-Phase Checklist

> **2026-09-14 update:** the first [persistent-preference slice](memory-preferences.md)
> and actual LLM execution boundary are implemented and tested. The host `hybrid`
> bootstrap, TUI pilot-test isolation and missing `browser_fill` snapshot are repaired.
> KI-18's hash-index and missing automatic-read causes are repaired by
> [semantic history](memory-history.md). Broader relevance/voice UX validation remains.
> **2026-09-15:** the first [browser task contract](browser-tasks.md) now grounds
> references in observations, owns tabs by conversation and bounds execution/effects.
> The real localhost BrowserOS smoke passes. Full semantic postconditions, real-account
> voice/speed evaluation, client parity and broader autonomy remain open.
> **2026-09-21:** exact search/compound evidence and upstream truncation checks
> added; 24/24 real BrowserOS fixture checks and 4/4 grounded continuations pass.
> Local `qwen2.5:3b` still fails the full selection/open/read diagnostic (0/6 final
> turns). This is a measured planning limitation, not resolved autonomy.
> The following audit notice is the pre-implementation baseline.
>
> **2026-09-05 audit:** see the [current findings](reviews/2026-09-05-audit.md) and
> [recovery plan](reviews/2026-09-05-recovery-plan.md). KI-18 has a confirmed cause:
> conversation recall still uses a hash stub, and preference APIs are not wired into chat.
> Routing, client parity and browser contract defects also remain despite historical green
> smoke reports below. This audit did not apply runtime fixes; do not mark these items closed.

> Cosas a verificar/arreglar antes de avanzar a la siguiente fase. Se actualiza cada sesión.
> Última actualización: 2026-07-03 (3ª sesión). **Validado live:** ✅ KI-31, ✅ KI-25 opt #1,
> ✅ **KI-32 (Gmail + YouTube por voz, 2026-06-30)**, ✅ **KI-33 (audio suena)**,
> ✅ **KI-35 (respuesta breve)**, ✅ **KI-34 Fase C.1 (Silero VAD)** — los tres el 2026-07-02.
> ✅ **KI-34 Fase C.2 (Smart Turn guard) — validado live 2026-07-03 (3ª sesión).**
> **Esta sesión (2026-07-03, 3ª):** 🟢 **Fase D #1 (prefetch gateway)** shipped + validado
> live (logs: `prefetch opencode-fast ok 2.39s`). 🟢 **Smart Turn guard** (`turn_min_audio`)
> shipped + validado live — frena los falsos positivos en audio corto que cortaban speech
> (el dolor #1 de Javier: "corta al hablar"; causa raíz: voz suave → VAD cierra antes →
> audio corto → Smart Turn daba P=0.9+). 🔴 **Fase D streaming descartada por datos live:**
> `TIMING stream setup` context+classify = ~0.05s (irrelevante);
> `transcript→first_token` = 1.3-5.9s = 100% TTFT del gateway de Go (cola de inferencia,
> no handshake). STT 0.07-0.3s, TTS first-audio 0.23-0.75s. STT/TTS streaming no atacan el
> cuello — la research Modal ya lo advertía. **Fase 2.8 sustancialmente completa.**
> **Pivote voz (2026-06-30):** Javier rechazó TODAS las voces de catálogo (Piper/EdgeTTS/Kokoro ES) →
> voz final irá por **clonación XTTS-v2** (opcional, al final). **Usa Jarvis en inglés** (bilingüe):
> voz EN **bm_daniel** (Kokoro), `JARVIS_STT_LANGUAGE=en`. Acento **chileno ES aparcado**.
> ✅ **VALIDADO LIVE (notebook): inglés + bm_daniel funciona** (tras fix del bug de idioma TTS `b9f2bb6`).
> **Reconciliación 2026-07-03:** las líneas hub y notebook divergieron (dos Fases C paralelas);
> ganó la **Fase C del hub** (validada live) y del notebook se integraron **Fase B Parakeet**,
> el probe de latencia e2e y el deregistro de tools mutantes de Google (browser-first).
> **Siguiente fase:** elegir con Javier — Phase 4 (Ecosystem) o Phase 5.0 (Router v2).

---

### KI-40 — Mezcla de idiomas en modo auto (texto en un idioma, voz en otro) 🟡 MITIGADO con pin manual (2026-07-05)
**Síntoma (Javier, 2026-07-05, PWA):** hablando en inglés a veces responde en español (y con
la voz ES), y viceversa. Distinto de [[KI-39]] (que era el TUI con idioma forzado): aquí el
path es **auto-detección** — el guess de idioma del STT (stopwords, `stt/language.py`) fija la
voz TTS, pero el **texto** de la respuesta lo decide el LLM, y ambos pueden divergir en frases
cortas o ambiguas.
**Mitigación shipped (4.2.2):** pill Auto/ES/EN en el header de la PWA que fija STT + voz TTS
+ idioma de respuesta (directiva de persona vía campo `language` del WS). Con pin activo no
hay mezcla posible.
**Pendiente:** mejorar el modo auto (¿idioma del *turno* propagado también a la directiva de
respuesta? ¿histéresis de idioma por sesión?). Baja prioridad mientras el pin funcione.

### KI-41 — jarvis-core muere al boot si arranca antes que Tailscale asigne la IP ✅ RESUELTO (2026-07-06, pendiente validar en un boot real)
**Síntoma (logs 2026-07-05 10:07):** `[Errno 99] cannot assign requested address` al bindear
`<tailscale-ip>:8765` → el servicio caía al arrancar el PC y systemd lo relevantaba después.
**Fix (2026-07-06):** el candidato `After=tailscaled.service` NO aplica — la unit es *user* y no
puede ordenarse contra units del sistema. En su lugar, `ExecStartPre=scripts/systemd/
wait-for-host-ip.sh` espera (≤90s) a que la IP de `JARVIS_HOST` exista en alguna interfaz antes
de arrancar el gateway; wildcard/loopback/hostname salen inmediato, y el timeout degrada a
arrancar igual (mismo comportamiento que antes, con `Restart=on-failure` de red de seguridad).
Unit reinstalada y validada con restart en caliente (ExecStartPre `status=0`); falta verlo en un
boot real del PC.

### ~~KI-31 — Primer turno tarda ~30s (cold-load del detector semántico de browser)~~ ✅ RESUELTO (validado live 2026-06-27)
**Validación live (Javier, 2026-06-27):** "el hola ahora es mucho más rápido". Log confirma ~1.6s
(antes ~30s). Carga offline del embedder + detección no bloqueante. Cerrado.
**Root cause REAL (2026-06-27, de `/tmp/jarvis-tui.log`):** el 1er fix (prewarm) no bastó. El log de
"Hola Jarvis" mostró que al cargar `all-MiniLM-L6-v2` —aunque está en caché local— sentence-
transformers/huggingface_hub dispara **~30 peticiones HTTP HEAD/GET a huggingface.co** para
revalidar cada archivo de la caché (307/404, ~5-8s de round-trips), justo en el 1er turno. Además se
cargaba **dos veces en paralelo** (líneas duplicadas en el log): el prewarm y el propio turno
compitiendo, porque el detector se construía bloqueando si aún no estaba listo. (Un fallo de TTS
`PortAudioError: Invalid sample rate` al final infla la latencia percibida — ver KI-33.)
**Re-fix (2026-06-27):**
1. **Carga offline:** `SentenceTransformerEmbedder._load` intenta `SentenceTransformer(model,
   local_files_only=True)` primero (sin red; ~3.5s) y solo descarga online si no está en caché.
   Elimina los ~30 HTTP a HF. Beneficia a memoria/knowledge **y** al detector.
2. **Detección no bloqueante:** `_detect_browser_intent` ya **no** construye el detector en el
   camino del turno; si no está listo devuelve `False` (router usa cues) y dispara el build en
   background (`_start_browser_intent_build`). Ningún turno espera la carga; se auto-cura tras el
   1er turno aunque el prewarm no corra. `prewarm` sigue construyéndolo al arrancar (TUI/host).
Tests: `test_prewarm_*`, `test_detect_browser_intent_is_non_blocking_until_built`. Pendiente: Javier
confirma por voz que "hola" ya es rápido.
**1er fix (insuficiente):** `Orchestrator.prewarm()` en background (TUI `run_worker`, host
`create_task`). Correcto pero no eliminaba ni los HTTP a HF ni la doble carga si el usuario hablaba
antes de terminar el prewarm.
**Síntoma (Javier, smoke live 2026-06-18):** dijo "hola" y Jarvis tardó **~30s** en contestar; se
quedó "procesando/cargando" abajo. El STT fue instantáneo (bien). El turno siguiente ("léeme el
correo") ya fue rápido — confirma que el costo es **una sola vez, en el primer turno**.
**Root cause (alta confianza):** el detector de intención-browser ([[KI-28]], `router/browser_intent.py`)
se construye **lazy en el primer turno** (`orchestrator._detect_browser_intent` → `make_browser_intent_detector`):
carga torch + el modelo `all-MiniLM-L6-v2` (puede descargar ~80MB la 1ª vez) y embebe las ~120 frases
del seed. Eso bloquea ~10-30s. Además se llama **incondicionalmente**, incluso para chitchat como "hola"
(que nunca necesita browser). Como "hola" fue el primer turno, pagó toda la carga fría.
**Líneas de fix (próxima sesión, en orden):**
1. **Warm-up en el arranque:** construir el detector en background al iniciar Jarvis (TUI/host),
   antes del primer turno, para que ningún turno del usuario pague la carga. (Fix principal.)
2. **No correr el detector en chitchat:** saltar `_detect_browser_intent` cuando el turno es
   pure-chat (reusar la señal de `_CHITCHAT_PATTERNS`/`is_chat_only`). Barato y correcto.
3. Considerar cachear el modelo/_embeddings del seed en disco para acelerar cargas posteriores.
**Prioridad:** Alta — es una regresión que yo introduje hoy; el warm-up la elimina.

### KI-32 — No abre Gmail / "la sesión no responde" 🟢 RE-RESUELTO (2026-06-28, 3er flip de API)
**Regresión (Javier, live 2026-06-28):** abre BrowserOS pero "no puede abrir gmail ni nada".
**Causa (reproducida con `session.list_tools()` en vivo):** **BrowserOS volvió a cambiar su API MCP
— 3ª vez.** El servidor vivo ahora expone la API **vieja** (`list_pages`, `navigate_page`,
`take_snapshot`, `click`, `fill`, `get_page_content`, ids enteros `[N]`), pero el código del
2026-06-27 usaba la nueva (`tabs`/`navigate`/`snapshot`/`act`/`read`, `[ref=eN]`) → `MCP error
-32602: Tool tabs not found` → `browser_open` falla → el modelo dice "la sesión no responde". (Los
errores de cancel-scope del log son ruido al cerrar, no la causa.)
**Fix (2026-06-28, commit dialecto):** en vez de re-migrar cada flip, `session.py` **auto-detecta el
dialecto** desde la lista de tools al conectar (`_detect_dialect`) y mapea nuestras operaciones
(`nav_page`/`open_new_tab`/`snapshot_page`/`click_ref`/`fill_ref`/`read_page`) a la API viva. El
`click`/`fill` viejos no devuelven snapshot → `click_ref`/`fill_ref` hacen un snapshot extra (mantiene
KI-25). Descripciones de `ref` y persona neutrales (`[132]` o `[ref=e12]`). **Verificado end-to-end
vivo (dialect=old):** abre Gmail con snapshot inline. Tests: detección + mapeo old. Ver
[[project_browseros_eval]] (BrowserOS = upstream volátil; listar tools reales antes de asumir bug).
**Pendiente:** Javier revalida por voz el flujo completo.

### ~~KI-32 (orig) — Jarvis se cuelga/no abre Gmail tras abrir el navegador~~ ✅ RESUELTO (validado live 2026-06-27)
**Validación live (Javier, 2026-06-27):** "me abrió bien el Gmail". La migración a la API nueva de
BrowserOS lo resolvió. La demora restante al abrir el primer mensaje es latencia del modelo →
[[KI-25]] (ver `docs/research/browser-agent-latency.md`). Cerrado.
**Root cause FINAL (2026-06-27 block 3, reproducido en vivo):** **BrowserOS reescribió por completo
su API MCP** (2ª migración del backend). Los nombres de tools que usaba todo nuestro código
(`list_pages`, `new_page`, `get_active_page`, `navigate_page`, `take_snapshot`, `click`, `fill`,
`get_page_content`) **ya no existen** — el server responde `MCP error -32602: Tool X not found`. Por
eso, una vez que conectaba (BrowserOS ya estaba arriba y sano, GET/POST 200), `browser_open` fallaba
y el modelo decía "No puedo abrir Gmail, la sesión no respondió". La API nueva es: `tabs` (list/new/
close), `navigate`, `snapshot`, `act` (click/type/fill/press…), `read`, `diff`, `grep`, `screenshot`.
Los element ids `[N]` enteros pasaron a refs `[ref=eN]` string; `act` toma `ref`.
**Re-fix 2 (2026-06-27):** migrado todo el layer de tools a la API nueva — `session.py`
(`find_page_for_url`/`get_current_page` vía `tabs list`, regex `^\[(\d+)\]`), `open.py`
(`tabs new` + `navigate`), `snapshot.py` (`snapshot`), `click.py`/`fill.py` (`act`, arg `ref:str`),
`extract.py` (`read`), y el prompt de persona (`[ref=eN]`/`ref`). **Verificado end-to-end contra el
BrowserOS vivo**: `browser_open` abre Gmail e inbox, `browser_snapshot` devuelve el árbol con refs.
Tests del layer actualizados (51 browser). Pendiente: Javier valida el flujo completo por voz.

**Root cause anterior (block 2, de `/tmp/jarvis-tui.log`):** además, antes de reconectarse a un
BrowserOS recién lanzado, el 1er POST MCP devolvía **503** (server inicializando) y `_connect` se
colgaba ~63s. La sonda `_mcp_endpoint_up` declaraba "listo" con solo un **probe TCP**. Fix (sigue
vigente):
**Re-fix (2026-06-27):**
1. **Sonda de readiness HTTP real:** `_mcp_endpoint_up` ahora hace `httpx.get(MCP_URL)` y trata
   **503 (y errores de conexión) como NO listo**; cualquier otro status = sirviendo. Así el poll de
   `_ensure_browseros_running` espera hasta que el server realmente responde, no solo el puerto.
   (Fallback al probe TCP si no hay httpx.)
2. **Timeout en `_connect`:** `async with asyncio.timeout(_CONNECT_TIMEOUT_SECONDS)` (20s, env
   `JARVIS_BROWSEROS_CONNECT_TIMEOUT`) alrededor de `streamablehttp_client`+`initialize`, con
   `aclose()` defensivo, para que un server medio-arriba no cuelgue el turno aunque pase la sonda.
3. **(Defensa en profundidad, del 1er intento) timeout por `call_tool`** (`_CALL_TIMEOUT_SECONDS`,
   45s) — se mantiene por si una llamada concreta se estanca después de conectar.
Tests: `test_mcp_endpoint_up_treats_503_as_not_ready`, `test_mcp_endpoint_up_ready_on_non_503`,
`test_call_tool_times_out_*`. Pendiente: Javier reproduce "abre Gmail y léeme el último correo" por
voz y confirma que ya no queda mudo. (La latencia de lectura ~8-10s del modelo → [[KI-25]].)
**Síntoma (Javier, smoke live 2026-06-18):** pidió "abre Gmail y muéstrame el último correo".
Abrió Gmail en ~2s, tardó ~8-10s en seleccionar el último mensaje (leyó toda la bandeja). Pero
**después de mostrar el Gmail se queda pegado**: no dice nada, parece cargando pero NO muestra
"procesando", y si Javier habla **tampoco pasa nada**. Queda muerto.
**Root cause:** SIN diagnosticar (no hay logs de esa sesión). Hipótesis a revisar:
- El tool-loop del navegador supervisado no devuelve una respuesta final tras leer/seleccionar
  el correo (se queda esperando otra ronda de tools o un final que no llega).
- El estado del orquestador/stream queda bloqueado (no vuelve a estado idle), por eso el siguiente
  turno de voz no se procesa.
- Posible relación con `_apply_supervised_browser_tools` o el tool-loop tras `browser_*`.
**Cómo retomar:** reproducir con logs (`JARVIS_LOG=DEBUG` o equivalente), mirar la última ronda del
tool-loop tras el `browser_snapshot`/`browser_click`, ver si emite respuesta y si el stream cierra.
**Latencia de lectura (~8-10s para seleccionar el mensaje):** es el modelo leyendo el snapshot de la
bandeja — cae bajo [[KI-25]] (latencia del modelo en browser), no es el bug nuevo.
**Prioridad:** Alta — rompe el flujo principal (correo por voz) justo después de entrar.

### ~~KI-33 — TTS falla con `PortAudioError: Invalid sample rate`~~ ✅ RESUELTO (validado live 2026-07-02: "el audio está bien arreglado")
**Síntoma (de `/tmp/jarvis-tui.log`, 2026-06-27):** tras generar la respuesta, la reproducción
falla 3 veces: `jarvis_tui.voice | TTS/playback failed for sentence` → `sounddevice.PortAudioError:
Invalid sample rate [PaErrorCode -9997]` (en `player.py:_play_blocking` → `sd.play`). Jarvis
"responde" (texto) pero **no suena**, e infla la latencia percibida (cada reintento ~1.2s).
**Root cause (confirmado):** EdgeTTS produce audio a **24 kHz** pero el dispositivo de salida solo
acepta su tasa nativa (el default es **HDMI NVidia a 44.1 kHz**); `sd.play(samples, 24000)` la
rechaza con -9997.
**Fix (2026-06-27):** `_play_blocking` ahora consulta la tasa nativa del device
(`_output_samplerate`) y **resamplea** el PCM a esa tasa con `scipy.signal.resample_poly` antes de
`sd.play`. Tests: `TestResampleAndPlay` (4). scipy ya está en ambos venvs (core+tui).
**OJO (config, no bug):** el device default es **HDMI**; si Javier no tiene audio por HDMI no
escuchará aunque ya no crashee. Fijar `JARVIS_SPEAKER_DEVICE` a sus parlantes/auriculares reales
(p.ej. `pulse`). El resampleo es correcto sea cual sea el device.
**Prioridad:** Media — ya no crashea ni mete reintentos; pendiente que Javier confirme que suena.

### KI-34 — STT/TTS lentos + calidad de voz 🟢 FASES A+B+C+D SHIPPED (reconciliado + guard 2026-07-03) — Fase 2.8 sustancialmente completa
**Investigación profunda (2026-06-30, `docs/research/voice-stack-2026.md`):** pedido de Javier de ver
cómo lo hacen otros asistentes (empresas + OSS). **Hallazgo:** la industria convergió en el pipeline
modular **Parakeet (STT) + Kokoro (TTS) + Silero VAD + turn-detector semántico** (receta Modal: 1 s
voz-a-voz); es a la vez el más rápido, preciso **y** D4-limpio, y cabe en la GTX 1650S 4 GB. NO migrar a
speech-to-speech (OpenAI/Gemini/Moshi): rompe local-first, D4 y el router multi-LLM. Dato: el `/voice`
de Claude Code **no** es offline (manda audio a Anthropic). Plan priorizado A→D en la research.
**Shipped Fase A (2026-06-30):**
1. ✅ **STT más preciso (arregla "texto parecido"):** `groq_engine.py` → modelo **`whisper-large-v3`
   completo** (no `-turbo`), **`prompt`** de sesgo de vocabulario ("Jarvis", ES/EN) y
   **`temperature=0`**. Overridable por env (`JARVIS_GROQ_STT_MODEL/_PROMPT`). Tests en `test_stt.py`.
2. ✅ **TTS Kokoro local (arregla "la voz no pega"):** nuevo `KokoroTTSEngine` (kokoro-onnx, CPU,
   ~4.5x realtime → libera GPU). `voice.py` prefiere **Kokoro → Piper → EdgeTTS**. Modelo en
   `data/tts_models/kokoro/` (gitignored). Voces ES: em_alex (default)/em_santa/ef_dora — **Javier
   elige** (muestras enviadas). Voz por env `JARVIS_KOKORO_VOICE_ES/_EN`. Tests `test_kokoro_tts.py`.
   Prewarm del modelo en arranque. EN default `bm_george` (británico, mayordomo).
**Shipped Fase C parte 1 (2026-07-02, línea hub — la que ganó la reconciliación):**
3a. ✅ **Silero VAD (onnxruntime) para el endpointing:** nuevo `jarvis_host/vad.py` (`SileroVAD`,
    modelo v5 ONNX ~2.3 MB en `data/vad_models/silero/`, gitignored; ventanas de 512 muestras con
    buffering desde chunks de 1280). `loop.py::_capture_utterance` cierra el turno por **probabilidad
    de habla** (default 0.5, env `JARVIS_VAD_SPEECH_THRESHOLD`) en vez del RMS fijo que cortaba voz
    suave y no cerraba con ruido de fondo. RMS queda como fallback automático (sin modelo, error, o
    `JARVIS_VAD_BACKEND=rms`). La línea `TIMING` loguea `endpoint=silero|rms`. Wired en TUI y
    jarvis-host. Smoke real: silencio p≈0.003, ruido blanco p≈0.01-0.2 (el RMS lo habría llamado voz),
    0.4 ms/chunk CPU. Tests: `test_vad.py` (9) + 4 en `test_loop.py`. ✅ **Validado live (2026-07-02):**
    "funcionaron las pruebas bien". Nota: la 1ª petición tras abrir BrowserOS tarda (cold start, →
    [[KI-25]]); luego todo ok.
    **BUG live + fix (misma noche):** el turn-detector C.2 **cortaba al hablar** ("el audio como que
    se corta"): las 19 probes del log cerraron temprano (p=0.52-0.73, nunca <0.5). Root cause: el
    tensor de salida se llama `logits` pero el grafo **ya trae la sigmoid** — le aplicábamos sigmoid
    encima y comprimía todo a ~[0.5, 0.73]. Verificado contra la implementación de referencia de
    pipecat (mismo modelo v3.2-cpu que bundlea pipecat 1.4.0): tras quitar la doble sigmoid, match
    exacto — completa 0.928 / incompleta 0.012 / saludo 0.661 (audio sintetizado con Kokoro).
    Umbral 0.5 correcto. Pendiente re-validación live.
**Shipped Fase C parte 2 (2026-07-02) + guard (2026-07-03, 3ª sesión):**
3b. ✅ **Turn-detector Smart Turn v3 (prosodia, ONNX):** nuevo `jarvis_host/turn.py`
    (`SmartTurnDetector`, modelo pipecat-ai v3.2-cpu int8 ~8 MB en `data/turn_models/smart-turn/`,
    gitignored; features Whisper log-mel vendoreadas en `_whisper_features.py`, BSD-2, sin
    `transformers`). En `_capture_utterance`: a los **0.24 s** de pausa (`JARVIS_TURN_PROBE_SECONDS`)
    el modelo evalúa el audio (últimos 8 s) → si P(turno completo) ≥ 0.5 (`JARVIS_TURN_THRESHOLD`)
    **cierra ya** (~0.32 s vs 0.8 s → ahorra ~0.5 s/turno); si no, espera el fallback
    `JARVIS_SILENCE_SECONDS` (pensar en voz alta no corta). `JARVIS_TURN_DETECTOR=off` lo apaga;
    error/modelo ausente → comportamiento C.1. Probe ~75-80 ms CPU, 1 vez por pausa. Log `TURN p=…`.
    Tests: `test_turn.py` (8) + 4 en `test_loop.py`.
    **GUARD `turn_min_audio` (2026-07-03, 3ª sesión — validado live):** el modelo de prosodia da
    P=0.9+ en audio corto (0.5-1.0s) donde el hablante NO terminó → cortaba speech. Live: ~50% de
    los closes early clipping. Subir el umbral no ayuda (la mayoría de falsos positivos son
    0.95-0.99). `VoiceLoop` gana `turn_min_audio` (default 1.5s, env `JARVIS_TURN_MIN_AUDIO`): si el
    audio capturado es más corto, NO cierra temprano aunque P≥umbral; espera el fallback
    `silence_seconds`. Sobre el guard, los closes legítimos (audio > 1.5s) son unchanged. 0
    desactiva. La señal discriminativa es la **duración del audio**, no la probabilidad. Causa raíz
    del dolor de Javier ("corta al hablar"): voz suave → Silero VAD la clasifica como silencio más
    rápido → audio capturado más corto → Smart Turn daba P alta. El guard frena exactamente eso.
    Logs post-fix: `audio 1.20s < min 1.50s, waiting for fallback silence` (y 0.48s, 0.56s, 0.72s,
    0.80s, 1.28s, 1.44s) → ya no corta en audio corto. Tests: `test_loop.py` (+3).
**Fase B SHIPPED (2026-07-02 línea notebook; integrada al hub en la reconciliación 2026-07-03 —
validada en Hub, ST-20):**
✅ **Parakeet-TDT-0.6b-v3 vía sherpa-onnx** — STT local D4-limpio (INT8 ~640 MB, 25 idiomas incl.
ES/EN) → elimina la nube de Groq y su latencia de red. Nuevo `core/stt/parakeet.py`
(`ParakeetSTTEngine` + `make_parakeet_stt`, recognizer inyectable, prewarm off-hot-path). Backend
`JARVIS_STT_BACKEND=parakeet` con **cadena de fallback parakeet → groq → whisper** (cero regresión
con el modelo ausente). Config `JARVIS_PARAKEET_MODEL_DIR/_PROVIDER/_NUM_THREADS`. Cableado en
`voice.py` (TUI) + `main.py` (host). Dep `sherpa-onnx` en el extra `audio` de core. Tests:
`test_stt_parakeet.py` (15, fake recognizer) + `test_stt_parakeet_integration.py` (Hub-only, valida
la API real con los `test_wavs/` del tarball). **Modelo (~640 MB, gitignored) a descargar en el
Hub** (ver `.env.example` / diario ST-20).
**Lever #0 end-to-end (probe de latencia, línea notebook — porteado al loop del hub en la
reconciliación 2026-07-03):** `LatencyProbe` en `tui/voice.py` mide el tramo que el loop no ve
(LLM+TTS vía `text_sink`): `loop.py` expone `last_speech_end`, el watcher del TUI ancla el turno, el
stream marca el 1er token y `speak_sentences` el 1er audio → una línea
`TIMING e2e speech_end→transcript=… transcript→first_token=… first_token→first_audio=…
speech_end→first_audio=…`. Guard anti-carrera: audio de un turno anterior (barge-in) no estampa el nuevo.
**Fase D #1 SHIPPED (2026-07-03, 3ª sesión — validado live):**
✅ **Prefetch del gateway LLM al arrancar:** `Orchestrator.prewarm()` calienta `health()` (=
`models.list`, sin costar tokens) de los providers más usados (chat + tools) para que el 1er turno
no pague handshake/cold-start del gateway de Go. `Router.prefetch_targets()` (del matrix, sin
hardcodear nombres: classifier + chat head + hard head + tools-chain head). Best-effort (no crashea
si gateway caído; timeout `JARVIS_PREFETCH_TIMEOUT`). Paralelo al KI-31 browser-intent build. Kill
switch `JARVIS_PREFETCH_PROVIDERS=0`. Logs live: `prefetch opencode-fast ok 2.39s`,
`opencode-kimi 3.01s`. Tests: Router.prefetch_targets (3) + Orchestrator _prefetch + prewarm
integration (6).
**Fase D streaming DESCARTADA por datos live (2026-07-03, 3ª sesión):**
- `TIMING stream setup` (commiteado en el diff parcial): context 0.00-0.27s + classify 0.01-0.07s =
  **nuestro overhead ~0.05s**. Irrelevante.
- `TIMING e2e transcript→first_token` = 1.3-5.9s (mediana ~1.6s, picos 5-9s) = **100% TTFT del
  gateway de Go** (cola de inferencia, no handshake — el prefetch calentó la conexión pero no baja
  el TTFT de inferencia).
- STT 0.07-0.3s (Parakeet), TTS first-audio 0.23-0.75s. Ambos << que el TTFT del LLM.
- **Conclusión:** STT streaming / TTS streaming fino / action-path streaming no atacan el cuello
  (el LLM remoto). La research Modal ya lo advertía ("transcript final rápido importó más que
  parciales"). Fase D streaming NO se codea — el gateway de Go es la palanca y no la controlamos
  nosotros. Se re-evalúa solo si el gateway mejora su TTFT (el probe ya está instrumentado).
**VRAM (4 GB):** plan = Parakeet INT8 en GPU + Kokoro en CPU + embedder [[KI-28]]; LLM remoto → cabe.
**PIVOTE live (2026-06-30):** Javier **rechazó todas las voces de catálogo** (Piper davefx, EdgeTTS,
Kokoro ES) → la voz final de Jarvis irá por **clonación XTTS-v2** (él dará un sample; cross-lingual;
a futuro). Y el STT **chileno** alucina "parecido" (Whisper ~88-91 % en chileno, peor con audio
cortado) → **decisión: usar Jarvis EN INGLÉS mientras tanto** (bilingüe), español aparcado. Aplicado:
voz EN **bm_daniel** (default en `kokoro_engine.py`, elegida por Javier) + `JARVIS_STT_LANGUAGE=en`.
Próximo: montar engine de clonación XTTS-v2 cuando Javier pase el sample; STT-ES (Parakeet/fine-tune
LatAm) al retomar español. Ver [[project_voice_stack_target]].

---

### KI-34 (research previa) — endpointing y quick wins 2026-06-28
**Research (2026-06-28):** `docs/research/voice-latency.md`. **Hallazgo clave: el cuello NO es Groq,
es el endpointing.** El loop esperaba `silence_seconds=1.5` de silencio fijo antes de disparar el STT
→ ~1.5 s en CADA turno. Presupuesto fin-de-habla→primer-audio: ~1.5 s (VAD) + ~0.5 s (Groq) + ~2 s
(LLM TTFT, [[KI-30]], aparte) + ~0.5 s (EdgeTTS+ffmpeg).
**Shipped (2026-06-28):**
1. ✅ **Endpointing 1.5→0.8 s.** `host-client/config.py` default + env `JARVIS_SILENCE_SECONDS`, y
   **cableado en el TUI** (`voice.py` no lo pasaba al `VoiceLoop` → usaba 1.5; ahora lee el config).
   Recorta ~0.7 s por turno. Test `host-client/tests/test_config.py`. Subible por env si corta al
   hablar pausado.
2. ✅ **TTS local Piper.** Modelos ES/EN descargados a `data/tts_models/` (gitignored) + `piper-tts`
   añadido al venv del TUI (faltaba, patrón [[KI-17]]) → `voice.py` ya prefiere Piper. Elimina red
   EdgeTTS + subprocess ffmpeg, D4-limpio. Verificado synth ES/EN.
**Pendiente (no hecho):**
0. **Instrumentar** (timestamps fin-de-habla→STT→1er-token→1er-audio) para medir el efecto real.
3. **Silero VAD** para cerrar el turno por probabilidad de habla (más robusto que el umbral fijo).
4. **STT local-GPU vs cloud con D4 por delante:** benchmark faster-whisper distil-large-v3/small int8
   en la 1650S vs Groq (TTFT+WER reales); si la GPU da, ir local (sin red, D4-limpio).
5. **STT en streaming** (whisper.cpp `--stream` / Deepgram Flux con EOT <300 ms) — cambio grande.
   **OJO D4:** STT/TTS cloud de contenido sensible (correos/banca) manda voz a terceros.
**VRAM (4 GB):** si STT-GPU + TTS-GPU + detector [[KI-28]] compiten, medir antes; Piper-CPU libera GPU.
**Validación live pendiente:** Javier confirma que (a) la voz responde más rápido y (b) suena con voz
Piper (es-davefx). Si Piper no carga, cae a EdgeTTS automáticamente.
**Pedido (Javier, 2026-06-27):** "STT y TTS no es muy rápido; he visto asistentes mucho más rápidos,
al parecer hay mejor opción que Groq." (Lo de abajo es el detalle original del backlog.)
**Pedido (Javier, 2026-06-27):** "STT y TTS no es muy rápido; he visto en la web gente que se hace
asistentes mucho más rápidos que el mío, quiero optimizar eso lo más posible (al parecer hay una
opción mejor que Groq)." El cuello de la latencia percibida por voz, ahora que el LLM y el navegador
están rápidos, es el **pipeline de voz** (STT al subir/transcribir + TTS al generar/reproducir).
**Estado actual:** STT = Groq whisper-large-v3 (red); TTS = EdgeTTS (red) — ver
[[project_llm_voice_stack]] y [[reference_stt_backend]] (que hoy recomienda Groq).
**A investigar (research + benchmark, como hicimos con el navegador):**
- **STT más rápido:** STT en streaming (transcribir mientras habla, no al terminar); local con
  GPU (faster-whisper / distil-whisper / whisper.cpp en la 1650S) vs servicios realtime
  (Deepgram, AssemblyAI realtime, Groq). Medir TTFT y WER. Cuidado D4 (privacidad) si es cloud.
- **TTS más rápido:** TTS en streaming por frases (ya hay `speak_sentences`); local con GPU
  (Piper, Kokoro, XTTS) vs EdgeTTS; emitir audio en cuanto llega la 1ª frase.
- **Métricas objetivo:** tiempo desde fin-de-habla → primer audio de respuesta. Documentar en
  `docs/research/voice-latency.md` (paralelo a `browser-agent-latency.md`).
**Relación:** combina con KI-30 (TTFT del LLM) para la latencia total por turno.

### ~~KI-39 — STT inglés-first: traducía EN→ES / contestaba en español~~ ✅ RESUELTO (3 causas; validado live 2026-07-03)
**Validación live (Javier, 2026-07-03 tarde, con Parakeet + persona nueva): "está funcionando como corresponde".**
**CAUSA 3 encontrada live y arreglada (2026-07-03 2ª sesión, `c29a006` — el screenshot de Javier:
"What time is it?" → "13:04, señor." y de ahí TODO siguió en español):** el path de CHAT normal
(sin realtime) nunca tuvo ancla de idioma — la regla de la persona era una frase blanda enterrada
en un prompt 100 % ES, la fecha/hora del contexto se inyectaba SOLO en español (el modelo la cita
literal: "Viernes 3 de julio de 2026, señor.") y una vez que una respuesta sale en ES, el
historial arrastra las siguientes. Fixes: REGLA DE IDIOMA dura en CORE_PERSONA (el ÚLTIMO mensaje
del señor manda, inmune al momentum), fecha bilingüe ES/EN en el contexto de persona y en
`get_time` (`human_date_en`). Con STT=parakeet la causa 1 (Whisper traduce) muere de raíz.
**CAUSA 2 encontrada y arreglada live (2026-07-03, `6090ff6`):** el síntoma "Jarvis contesta en
español" tiene una segunda vía que NO es el STT: en turnos realtime el transcript salió bien en
inglés pero **opencode devolvió el dato ya en español** (visible gracias al TIMING de KI-30:
`answer='Bitcoin está en $61.642 USD.'`). La directiva decía "in the user's language" y el user
context dice Santiago, Chile → el modelo infirió español; el reformat ("en el idioma del señor",
bloque todo en ES) lo mantuvo. Ambos prompts ahora anclan el idioma al de la PREGUNTA original
(la ubicación es solo para desambiguar lugares). Pendiente validación live.
**Fix shipped (2026-07-03, `groq_engine.py`):**
1. **Prompt monolingüe cuando `language` está forzado** (hipótesis #1 confirmada como candidata):
   con `language=en` el prompt de sesgo es EN-only ("Conversation with Jarvis, a personal
   assistant."); el bilingüe queda solo para auto-detect. Idioma forzado desconocido → sin prompt.
   `JARVIS_GROQ_STT_PROMPT` sigue ganando si está seteado (vacío = desactivar).
2. **`response_format=verbose_json`**: ahora se lee el idioma REAL detectado por Whisper
   ("English"→"en") y la confianza por segmento. Antes el engine usaba "json" plano →
   `no_speech_prob`/`avg_logprob` siempre None → **el gate anti-alucinación de `loop.py` era un
   no-op con el backend groq** (explica parte del síntoma B: transcripciones basura pasaban sin
   filtro). Ahora el gate funciona también con groq.
3. **WARN de mismatch**: si Whisper detecta un idioma ≠ al forzado, log
   `STT language mismatch (KI-39): forced=… detected=…` — mide la frecuencia real del síntoma A.
   `Transcription.language` sigue reportando el forzado (elige la voz TTS; no cambia routing).
4. Verificado en el `.env` del hub: `JARVIS_STT_LANGUAGE=en` sí está seteado (hipótesis #2
   descartada — el hint llega).
**Validación live pendiente:** hablar en inglés varias sesiones; si reaparece la traducción, buscar
el WARN de mismatch en `/tmp/jarvis-tui.log` y capturar `Transcribed:` + `STT confidence:`.
**Riesgo a vigilar:** el gate de confianza recién activado usa umbrales calibrados con
faster-whisper local (`no_speech_prob>0.60` o `avg_logprob<-1.0`); si Groq large-v3 reporta valores
distintos y empieza a descartar frases legítimas ("transcripción descartada (silencio detectado)"),
recalibrar en `transcript_filter.py` con los datos del log.
**Síntoma B de raíz** lo ataca Fase B (Parakeet local).

**Reporte original (2026-07-02):**
**Síntoma A (Javier, live 2026-07-02):** "algunas veces le hablo (en inglés) y traduce lo que dije
a español por algún motivo, haciendo que Jarvis hable en español." El transcript sale EN→ES
traducido → el LLM responde en ES → la voz EN (bm_daniel) lee español.
**Síntoma B:** "le hablo y entiende algo que no es (el STT), eso pasa como 1/6 sesiones."
**Hipótesis (por orden de sospecha):**
1. **El prompt de sesgo es bilingüe:** `groq_engine.py::_DEFAULT_PROMPT` mezcla vocabulario ES+EN
   ("Jarvis" + palabras en ambos idiomas). Con Whisper, el idioma del prompt sesga el idioma de
   salida — un prompt con ES puede empujar a large-v3 a emitir español aunque `language=en`.
2. **¿Llega el hint?** Verificar que `language="en"` llega de verdad al request de Groq en TODAS
   las rutas (TUI pasa `stt_language` del config; revisar valor real en runtime y si
   `JARVIS_STT_LANGUAGE` está seteado en el `.env` de esta máquina).
3. Síntoma B = precisión general de Whisper-cloud con audio de mic (ruido/eco) — lo ataca de raíz
   **Fase B (Parakeet local)**; puede mejorar algo con el fix del prompt (1).
**Cómo atacarlo (próxima sesión):**
- Cuando ocurra: capturar del log el `Transcribed:` + `STT confidence:` del turno malo.
- Fix candidato barato: en `groq_engine.py`, cuando `language` está forzado, usar un prompt
  monolingüe de ese idioma (EN-only para 'en'); dejar el bilingüe solo para auto-detect.
  Test A/B: `JARVIS_GROQ_STT_PROMPT=` (vacío) unas sesiones para aislar si el prompt es la causa.
- Guard adicional posible: si `transcription.language` ≠ idioma forzado → log WARN (instrumentar
  frecuencia real).
**Prioridad:** Alta — rompe la experiencia English-first (pivote KI-34).

### KI-38 — Respuesta del modelo con corchetes rompía el render del TUI (`MarkupError`) 🟡 RENDER FIX v2 SHIPPED · modelo en observación (2 ocurrencias)
**Síntoma (Javier, live 2026-07-02, 2 veces):** "price of Bitcoin" → el turno muere con
`error: Expected markup value` (payloads: `>]<]minimax[>[<url>…</invoke>` y luego `[…>\n`).
**Dos capas:**
1. **Render (RESUELTO, 2º intento):** el TUI interpolaba texto no confiable (salida del LLM,
   transcripciones, excepciones) crudo dentro de markup. **Intento 1 (falló live):**
   `rich.markup.escape()` — insuficiente porque `Static.update` parsea markup de **Textual**, y ni
   el escape de rich ni el de textual protegen strings tipo `[url=https://x>\n` (los dejan intactos
   y el parser igual revienta; el test usaba el parser equivocado). **Fix real:** el texto no
   confiable se envuelve en `Content()` y **nunca pasa por el parser**; el markup queda solo para
   nuestras etiquetas literales vía `Content.from_markup` (conversation.py, log_drawer.py). Tests
   `TestMarkupSafety` con ambos payloads live verbatim.
2. **Modelo (ABIERTO, 2 ocurrencias):** minimax-m3 emite pseudo tool-calls (`<url>…</invoke>`,
   `[url=…>`) en la redacción final de turnos realtime — misma clase que los phantom tool-calls de
   Scout (3f). El dato del cli-agent llega bien; la basura sale en el `chat_stream` de redacción.
   Ya no es fatal (se ve como texto feo y el TTS lo leería). **Próximo paso si molesta:** reforzar
   `CHAT_ONLY_GUIDANCE` para minimax o sanitizar pseudo-XML en el stream de redacción.
**Dato conexo (2026-07-02):** el mismo turno tardó **59 s en `run_opencode`** (vs ~8 s el intento
anterior) — varianza del CLI de opencode/Go, cae bajo [[KI-30]]; sin streaming del cli-agent el
usuario espera a ciegas.
**Prioridad:** render Alta (resuelto) / modelo Media (en observación).

### KI-37 — Crash `free(): invalid pointer` al hacer barge-in durante el TTS 🟡 FIX SHIPPED (pendiente validación live)
**Síntoma (Javier, live 2026-07-02):** tras un rato de conversación por voz, el TUI se queda pegado
mostrando `free(): invalid pointer` en el footer (SIGABRT, proceso muerto).
**Root cause (confirmado por coredump `coredumpctl info 50311`):** abort dentro de
`snd_pcm_close` (ALSA) ← PortAudio ← cffi, en un thread worker. El playback usaba el **stream global**
de sounddevice (`sd.play`/`sd.wait` en un `asyncio.to_thread`) y el barge-in llamaba **`sd.stop()`
desde otro thread**; cancelar `asyncio.to_thread` no mata al thread, así que dos threads terminaban
cerrando/usando el mismo stream global → doble `snd_pcm_close` → heap corruption. Los 2 SIGSEGV del
2026-06-30 (coredumps 77017/83876) encajan con la misma race; el Silero VAD (más sensible → más
barge-ins) solo la hizo más frecuente.
**Fix (2026-07-02):** `player.py::_play_blocking` usa un **`sd.OutputStream` dedicado por
reproducción**, escrito en bloques de 50 ms y chequeando un `threading.Event` de aborto — el stream
lo abre/escribe/cierra siempre el mismo thread. `AudioPlayer.stop()` solo señala el evento (fresco
por play, sin resurrecciones). `voice.py::interrupt()`/`shutdown()` ya no llaman `sd.stop()`. Corte
del barge-in ≤50 ms. Tests: `TestAbortablePlayback` (4). Smoke real: play completo ok; aborto a
mitad corta en 0.12 s.
**Prioridad:** Alta (era crash total). Pendiente que Javier converse con barge-ins y confirme que no
vuelve a morir.

### KI-36 — Eco acústico: el mic capta el TTS del parlante y Jarvis se repite 🔵 ABIERTO (Media — reportado 2026-06-28)
**Síntoma (Javier, live 2026-06-28):** "el audio sale de mi parlante de monitor (lo dejé así a
propósito) pero hace eco con el micrófono y Jarvis repite lo que dice el TTS." (Javier: "no sé cómo
arreglarlo, solo informo".)
**Root cause:** sin auriculares, el TTS suena por el parlante y el mic lo capta. La única mitigación
actual es subir el umbral VAD ×3 mientras suena el TTS (`loop.py`, `effective_threshold`), pero un
parlante de monitor supera ×3 → se dispara la captura → el STT transcribe el propio TTS → turno-eco.
**Opciones de fix (a discutir):**
1. **Supresión de auto-eco por transcript (recomendada, preserva barge-in):** la UI/loop recuerda el
   texto que el TTS acaba de decir y, si una transcripción nueva (dentro de ~unos s) es muy similar,
   la descarta. Quirúrgico contra el síntoma exacto, no estorba al barge-in real.
2. **Multiplicador de barge-in configurable** (`JARVIS_BARGE_IN_MULTIPLIER`, subir ×3→×5/×6) —
   mitigación barata e inmediata, pero también dificulta interrumpir hablando.
3. **Supresión total del mic durante el TTS + cola de ~300-500 ms** — elimina el eco pero pierde el
   barge-in por voz.
4. **AEC real** (webrtc/speexdsp) — correcto pero pesado.
**Prioridad:** Media. Javier lo bajó a "solo informo"; afecta UX con parlante abierto. Mientras: usar
auriculares lo evita por completo.

### ~~KI-35 — Al "mostrar el correo" el TTS lee TODO el contenido (rompe la persona breve)~~ ✅ RESUELTO (validado live 2026-07-02)
**Fix (2026-06-28):** endurecido `SUPERVISED_BROWSER_DIRECTIVE` (persona.py) con una regla explícita
de **respuesta hablada brevísima**: el señor está mirando el navegador, así que el modelo NO debe
narrar/recitar el contenido de la página (correo, bandeja, documento); la respuesta final es UNA
frase de confirmación (o 1-2 si pidió resumen), salvo que pida explícitamente "léemelo en voz alta".
Test: `test_supervised_browser_directive_enforces_brief_spoken_reply`. El cap duro de longitud del
TTS en turnos de navegador queda como fallback **si** la prueba live muestra que el prompt no basta.
Pendiente: Javier valida por voz que al "muéstrame mi correo" Jarvis responde 1 frase y no lo recita.
**Síntoma (Javier, 2026-06-27):** "si le pido que me muestre mi correo, igual me dice textualmente
todo lo que está dentro. No quiero eso: que me lo **muestre en el navegador** (eso está bien) pero
el TTS me habla demasiado, en contra de la personalidad que pedí (resumida y concisa)."
**Root cause (hipótesis):** en modalidad `supervised_browser`, el modelo lee la página
(`browser_extract`/`read` o el snapshot) y luego **vuelca todo el contenido en la respuesta final**,
que el TTS narra entero. El dueño YA está viendo el navegador, así que la respuesta hablada debería
ser una **confirmación/resumen de una línea**, no el correo completo.
**Líneas de fix (a implementar):**
1. **`SUPERVISED_BROWSER_DIRECTIVE` (persona.py):** instruir explícitamente que, cuando opera el
   navegador y el dueño ve la pantalla, la respuesta hablada sea **brevísima** ("Aquí está tu
   último correo, señor" o un resumen de 1 frase) y **NO** recite el contenido de la página.
2. Opcional: cap duro de longitud para el TTS en turnos de navegador (truncar/resumir antes de
   sintetizar).
**Relación:** refuerza [[feedback_persona_brevity]] (CORE_PERSONA ya pide mínimo indispensable, pero
el turno de navegador lo desborda). Barato y de alto impacto en UX.

---

## Migración del backend de navegador → BrowserOS-MCP (2026-06-08) ✅

El backend de browser **dejó de ser Playwright+CDP** y ahora es **BrowserOS-MCP**: Jarvis
es cliente del servidor MCP local de BrowserOS (fork de Chromium) y opera el navegador
**real** del usuario. Esto resuelve el cuello de diseño de [[KI-25]] (abrir un ítem concreto
era lento por adivinar selectores CSS): `take_snapshot` da un **árbol de elementos
indexados `[id]`** → el modelo hace `browser_click(element_id=N)` sin inventar CSS ni comer
timeouts de 10s. Verificado live (Javier, 2026-06-08): abre/lee un correo, pestaña rápida.
- **Tools:** `browser_open`, **`browser_snapshot` (nuevo)**, `browser_click(element_id)`,
  `browser_fill(element_id,value)`, `browser_extract`, `browser_close`.
- **Setup:** correr `~/apps/BrowserOS.AppImage`, loguear sitios, activar MCP en
  `chrome://browseros/mcp`, copiar URL → `JARVIS_BROWSEROS_MCP_URL` (default `:9000`).
- **Deps:** extra `mcp` en `apps/core` Y en `apps/tui` (`jarvis-core[google,mcp]`) — patrón
  de [[KI-17]] (cada app su venv).
- **Detalle menor abierto:** sin sesión activa, `browser_open` abre una **pestaña nueva**
  en vez de reusar una ya abierta (p.ej. Gmail). Dentro de una sesión sí reusa. Ajustable.

---

## Críticos (bloquean funcionalidad real)

### KI-28 — No entra al navegador con lenguaje natural ("no tengo acceso a tu correo") 🔴 ABIERTO (Alta — dolor #1 del usuario, 2026-06-17)
**Síntoma (Javier, 2026-06-17):** "le sigue costando un montón entender que quiero que haga las cosas en el navegador, me dice que no tiene acceso a mi correo, y le tengo que especificar 3 veces para que entienda que debe abrir el browser." **Es lo que más cuesta — peor que la latencia ([[KI-25]]).**
**Root cause:** la detección de `supervised_browser` en `router/modality.py` depende de **cues explícitos por substring** (`_DEFAULT_BROWSER_CUES`: "entra a mi correo", "abre el navegador", …). Una petición natural como "léeme el último correo" / "revisa mi correo" **no matchea ningún cue** → `explicit_browser=False`; sin sesión activa el sticky ([[KI-27]]) no aplica; como existe `gmail_search` (`has_api_tool=True`) cae a **`fast_api`** → la API de Gmail con token expirado ([[KI-24]]) → narra "no tengo acceso a tu correo". El usuario repite hasta que un substring matchea. KI-26/27 arreglaron el **tool-set una vez detectada** la modalidad, pero **la detección misma es el agujero**: el primer turno sin cue literal nunca entra al navegador.
**Líneas de fix (a discutir — NO implementado):**
1. **Fallback API→browser automático:** cuando una tool de API (`gmail_*`/`calendar_*`/`drive_*`) falla (token expirado/errores de auth), reintentar la acción por el navegador en el mismo turno en vez de rendirse. Es el caso degenerado de la feature futura de Javier (API-first → browser fallback) y lo que evita el "no tengo acceso". Probablemente el mayor impacto.
2. **Detección de intención de browser más robusta** que la lista de substrings: que pedir correo/banca/cuentas personales sesgue a `supervised_browser` por defecto (clasificador, no whack-a-mole de frases), o bajar el umbral de cues.
3. Mientras: ampliar `_DEFAULT_BROWSER_CUES` con más formas naturales ("lee mi correo", "revisa mi correo", "mis correos", "mi bandeja", …) — parche rápido, frágil.
**Relación:** agravado por [[KI-24]] (API rota). Si la API de Gmail funcionara, el `fast_api` no narraría "no tengo acceso" — pero el usuario igual quiere que vaya al navegador. El fallback (línea 1) cubre ambos.
**Actualización 2026-06-17 (decisión):** KI-28 se resolverá **dentro de Router v2 (Phase 5.0)**,
no como parche aislado. Es el mismo problema de fondo: clasificación de intención frágil por
keywords. El **clasificador semántico** de Router v2 entiende "léeme el correo" → intención
browser sin substrings literales. Plan: arrancar Router v2 por el clasificador semántico
sembrado con las peticiones reales de Javier (incluida intención de browser). Ver `docs/roadmap.md`
§5.0 y `PROGRESS.md`.
**Actualización 2026-06-18 (sub-fase a SHIPPED, pendiente validación final):** detector semántico
de intención-browser construido y cableado. `router/browser_intent.py` (kNN sobre embeddings del
seed `router/seeds/browser_intent_seed.jsonl`, ~120 frases ES/EN); `make_browser_intent_detector()`
→ `None` si no hay torch (degrada a cues). `modality.py` gana `semantic_browser_intent` (razón
"semantic browser intent"); `orchestrator._detect_browser_intent` lo construye lazy y lo pasa.
Verificado offline con el modelo real: "léeme el último correo"/"revisa mis notas"/"abre mi
calendario" → browser; "qué temperatura hace"/"cuánto está el dólar"/"cómo estás" → other.
**Smoke live de Javier (2026-06-18):** abrió Gmail al pedírselo con lenguaje natural (¡entra!), pero
aparecieron [[KI-31]] (1er turno 30s = cold-load del detector) y [[KI-32]] (se cuelga tras abrir
Gmail). **KI-28 NO se cierra hasta que el flujo completo (entrar + leer + responder) funcione sin
colgarse — depende de arreglar KI-32.**
**Actualización 2026-07-02 (browser-first — limpieza de líneas obsoletas):** las "líneas de fix"
1-3 de arriba quedaron **obsoletas**: la política vigente (pivote de junio, reafirmada por Javier
2026-07-02) es **browser-first** — las acciones sobre cuentas del usuario van SIEMPRE por el
navegador supervisado (BrowserOS) y las APIs de Google quedan solo para lectura de info; además la
detección semántica ya está shipped (2026-06-18) y KI-32 re-resuelto (2026-06-28, dialecto). Lo
único pendiente de este KI: **revalidación live en el Hub** del flujo completo por voz (entrar +
leer + responder) sin colgarse.
**Prioridad:** **Media — detección y flujo arreglados en código; solo falta la revalidación live.**

### ~~KI-29 — Chitchat con palabra temporal ("¿cómo estás hoy?") se iba al CLI realtime (~20s)~~ ✅ RESUELTO (2026-06-17)
**Síntoma (Javier, prueba live 2026-06-17):** "¿cómo estás hoy?" tardó **~20s en responder "bien"**.
**Root cause:** el clasificador rule-based marcaba `needs_realtime=True` porque "hoy" está en
`_REALTIME_TEMPORAL`; el orquestador delegaba ese chitchat al **CLI de opencode** (`_cli_agent_stream`),
que arranca un agente entero. Un marcador temporal suelto no es una consulta de datos.
**Fix shipped (`b726196`):** `_CHITCHAT_PATTERNS` en `classifier.py` (substrings accent-folded:
"como estas", "que tal", "how are you", …) marcan el turno chat-only → suprime realtime/action.
Quirúrgico: "Wordle de hoy"/"dólar ahora" siguen clasificando realtime. 4 tests de regresión.
**Nota:** Router v2 (5.0) elimina esta clase de parche con clasificación semántica.

### KI-30 — Latencia realtime/chat 🟢 LOOKUPS RESUELTOS (fast-path + ack, validado live 2026-07-03) — queda TTFT de chat (~1.3-5.9 s) como mejora menor
**Validación live (Javier, 2026-07-03): "está funcionando como corresponde"** — cripto/clima
van por fast-path (0.2-1.9 s), el resto por agente con ack hablado. Lo único abierto de este
KI es el TTFT del path de CHAT normal (transcript→first_token=1.3-5.9 s medido por el probe
e2e) — palanca futura: streaming del provider / Fase D.
**Pedido de Javier (2026-07-03, cierre):** "buscar información (ej. Bitcoin) se demora demasiado;
no es cómodo para el usuario estar esperando tanto por algo tan simple". Dato del día: 23 s total
para un precio (lookup=20.8 s + reformat=2.4 s). Atacar en la próxima sesión (candidatos abajo +
fast-path sin agente para queries comunes, ver handoff 2026-07-03).
**Síntoma nuevo (Javier, 2026-07-02):** el lookup realtime (Bitcoin) tarda mucho a veces — **8 s a
59 s el MISMO query**. Sin streaming del cli-agent, el usuario espera a ciegas.
**Instrumentación shipped (2026-07-03, `4ef6c74`):** antes no había NINGÚN dato (ni duración, ni
stderr, ni qué modelo usa opencode — su default no está pineado en `opencode.jsonc`):
- `cli_agent.py` loguea `TIMING opencode=…s outcome=ok|no_data|timeout` + stderr tail en fallos.
- El orchestrator loguea el split `TIMING realtime turn: lookup=…s reformat=…s`.
- `JARVIS_OPENCODE_MODEL` pinea el modelo (`opencode run -m provider/model`) para A/B;
  `JARVIS_OPENCODE_DEADLINE` controla el kill (default 90 s).
**FAST-PATH API shipped (2026-07-03, `59a2e14`) — el fix principal:** A/B con 12 lookups
probó que el piso del agente es ~7 s y los picos (15-16.5 s) aparecen con CUALQUIER modelo
(default/minimax-m3/deepseek-v4-flash) → pinear modelo es callejón sin salida. Nuevo
`tools/realtime_fast.py`: cripto via CoinGecko (~0.2 s) y clima via Open-Meteo (~1.9 s,
geocoding desambiguado por el timezone del dueño — mata la clase de bug Santiago-de-España),
con fallback total al agente en cualquier miss/fallo. Kill switch `JARVIS_REALTIME_FASTPATH=0`.
Bitcoin: de 7-23 s a **0.2 s + reformat**. Queda el agente para el resto de queries (deportes,
noticias) — ahí el ack cubre la espera.
**UX ack shipped (2026-07-03, 2ª sesión):** `_cli_agent_stream` emite de inmediato
"Déjame verificarlo, señor." / "Let me check, sir." (idioma de la pregunta, heurística de
marcadores — el idioma de la RESPUESTA sigue anclado por las injections, KI-39) como primer
chunk del stream → el pane lo muestra y el TTS lo habla mientras opencode corre. El usuario
ya no espera 20 s en silencio. La latencia real del lookup sigue abierta (candidatos abajo).
**Próximo paso:** usar unos días, recolectar `TIMING` del log y decidir con datos: (a) pinear el
modelo más rápido, (b) timeout corto + reintento, (c) feedback de progreso al TUI.
**Síntoma original (2026-06-17):** TTFT de **~2s** (minimax-m3) en chat por voz vs **sub-200ms**
de Groq LPU. Root cause: latencia de cola/red del **gateway** de OpenCode Go.
**Restricción:** NO se resuelve metiendo Groq como LLM (decisión de Javier: Groq solo para STT).
Router v2 tampoco la baja (optimiza qué modelo/path, no el TTFT base).

### ~~KI-12 — Llama 4 Scout (groq-fast) inestable en tool-calling~~ ✅ RESUELTO (2026-05-23)
**Fix shipped:** Phase 3f con pivot a opencode CLI delegation (no Kimi como se planeó originalmente). Scout ya nunca ve tool schemas en turnos realtime — opencode hace toda la búsqueda con APIs reales y Scout solo reformatea en voz Jarvis. Para chat puro Scout usa persona variant `CHAT_ONLY_GUIDANCE` que prohíbe explícitamente sintaxis de tool-call en texto.
**Verificación live 2026-05-23:** "qué temperatura en Santiago" → 7°C real (era 35°C inventado); "precio Bitcoin" → $76,793.51 (1¢ de delta); "Wordle de hoy" → palabra real; "y ethereum" (chat puro) → "no puedo verificar ese dato" (no más raw function calls).

### ~~KI-09 — Tool calls no funcionan en path streaming (TUI/voz)~~ ✅ RESUELTO (2026-05-23)
**Fix shipped:** Phase 3f. El path streaming (`begin_stream`) tiene routing 3-way:
1. `needs_realtime=True` → `_cli_agent_stream` (opencode + Scout reformat con dato inyectado).
2. `needs_action_tool=True` → `_tool_aware_stream` (tool loop con dispatcher local).
3. Pure chat → `provider.chat_stream` SIN tool schemas + persona tool-less.

Tools locales (`get_time`, `recall`, `file_read/write`, `app_launch`, `knowledge_search`, `coding_agent`) funcionan en streaming vía path #2. Tools de búsqueda externa delegadas a opencode en path #1.

---

## Menores (no bloquean pero degradan experiencia)

### ~~KI-01 — Tool-call loop no implementado~~ ✅ RESUELTO (path no-streaming)
Implementado en `orchestrator._run_tool_loop()`. El LLM ahora puede invocar herramientas realmente vía `process_text`. Streaming path queda como KI-09.

### ~~KI-02 — Voz no conectada al TUI~~ ✅ RESUELTO
Phase 2 completa. STT (Groq), TTS (EdgeTTS streaming sentence-by-sentence), continuous VAD, barge-in (3× threshold + interrupt), autostart. Ver handoff 2026-05-18.

### ~~KI-03 — Personalidad: ajustes pendientes del usuario~~ ✅ RESUELTO (2026-05-18)
Modismos chilenos eliminados. Regla de brevedad explícita (1-2 frases por defecto). Voz TTS masculina (`es-ES-AlvaroNeural`). D9 en memoria + `CLAUDE.md` actualizados.

### ~~KI-04 — Cost tracking acumulativo no implementado~~ ✅ RESUELTO (2026-05-24)
**Fix shipped:** `SystemPanel` (sección SISTEMA) ahora muestra `costo $X` acumulado por sesión con tabla de precios por modelo (`_PRICES_PER_1K`, Groq=$0) + un sparkline `turnos` de tokens de los últimos 14 turnos. Sub-cent se imprime con 4 decimales.

### KI-05 — `jarvis-tui` requiere `uv run` + `cd`
**Detalle:** Para lanzar el TUI hay que hacer `cd apps/tui && uv run jarvis-tui`. No hay alias global ni servicio.
**Solución propuesta:** Instalar en el venv del sistema (`uv tool install`) o crear un script wrapper en `~/bin/jarvis-tui`.
**Prioridad:** Baja (calidad de vida).

### ~~KI-06 — LLM puede alucinar tool calls (no wired)~~ ⤴ MIGRADO a KI-09
Mismo síntoma; KI-09 es la versión actualizada con root cause concreto (streaming sin tool wiring) y plan.

### ~~KI-07 — Browser session no persiste entre sesiones CLI~~ ✅ RESUELTO (2026-06-02)
**Fix shipped (Phase 3g.2):** `launch_persistent_context(user_data_dir="data/browser-profile/", headless=False)` en modo supervisado. El perfil de Chromium persiste en disco entre reinicios de Jarvis. Login cookies sobreviven al proceso.
**Archivo:** `apps/core/src/jarvis_core/tools/builtins/browser/session.py`

### ~~KI-23 — Google bloquea login en Playwright Chromium (detección de automatización)~~ ✅ RESUELTO (2026-06-06)
**Síntoma (2026-06-02):** al intentar iniciar sesión en Gmail/Google desde el browser supervisado, Google muestra "este navegador no es seguro" o bloquea el login. Playwright Chromium es detectable como browser automatizado.
**Root cause:** el Chromium que lanza Playwright expone flags de automatización en las APIs de JavaScript (`navigator.webdriver`, `window.cdc_*`). Google y otros sitios importantes los detectan.
**Fix shipped (Phase 3g.3):** conexión CDP en `session.py`. En modo supervisado, `_launch` intenta primero `chromium.connect_over_cdp(JARVIS_BROWSER_CDP_URL)` (default `http://localhost:9222`) y reusa el contexto/página existentes del Chrome real del usuario (cookies y sesión vivas, sin fingerprints de automatización). Si el endpoint no responde → fallback a `launch_persistent_context` (Chromium propio, 3g.2). `close_session` nunca cierra el Chrome del usuario en modo CDP: solo desconecta vía `playwright.stop()`. Toggle `JARVIS_BROWSER_CDP=0` para desactivar el intento. El usuario arranca un Chrome con perfil **dedicado** (Chrome 136+ bloquea `--remote-debugging-port` en el perfil por defecto): `google-chrome-stable --remote-debugging-port=9222 --user-data-dir="$HOME/.config/jarvis-chrome"` e inicia sesión una vez ahí.
**Archivos:** `apps/core/src/jarvis_core/tools/builtins/browser/session.py` (+ 6 tests), `.env.example`.
**OBSOLETO (2026-06-08):** el backend Playwright+CDP fue **reemplazado por BrowserOS-MCP** (ver nota de migración arriba). BrowserOS ES el navegador real del usuario, así que no hay fingerprints de automatización y el login a Gmail/banca funciona out-of-the-box — sin el dolor del puerto 9222 / perfil dedicado / restricción Chrome 136+. Las vars `JARVIS_BROWSER_CDP*` ya no se usan.

### ~~KI-08 — mypy error pre-existente en embedder.py~~ ✅ RESUELTO
`cast(list[float], vec.tolist())` aplicado en `embedder.py:57`.

### KI-10 — `pipewire-alsa` no instalado en hub silenciosamente rompe device 8 🟡 NUEVO
**Detalle:** Al setup nuevo de cualquier nodo, si `pipewire-alsa` no está instalado, `sounddevice` enumera el device `pipewire` (idx típico 8) pero **devuelve rms=0** sin error visible. La voz parece "no detectar audio".
**Diagnóstico rápido:** `pactl info | grep Default` y luego `python -c "import sounddevice as sd, numpy as np; r=sd.rec(int(2*16000), 16000, 1, 'float32', device=8); sd.wait(); print(np.sqrt(np.mean(r**2)))"`. Si rms=0 → falta el bridge.
**Soluciones:**
1. `sudo pacman -S pipewire-alsa` (Arch) o equivalente.
2. Usar device `pulse` (idx típico 9) que viene con `pipewire-pulse`. Aplicado en este hub vía `JARVIS_MIC_DEVICE=9 / JARVIS_SPEAKER_DEVICE=9`.
**Prioridad:** Documentar en `README.md` o setup checklist.

### ~~KI-13 — PortAudio `Invalid number of channels [PaErrorCode -9998]`~~ ✅ RESUELTO (2026-05-23)
**Root cause confirmado:** `JARVIS_SPEAKER_DEVICE=9` (spdif) tiene 2 canales IN y **0 canales OUT** — funciona para el mic pero rompe TTS. PortAudio rechaza cualquier `channels>0` en un device sin salida.
**Fix shipped:** `player._resolve_output_device()` consulta `sd.query_devices(idx)` al construir `AudioPlayer` y si `max_output_channels==0` cae a `None` (default del sistema) con un warning único — en vez de explotar por cada frase de TTS.
**`.env` actualizado:** `JARVIS_SPEAKER_DEVICE=14` (pulse, 32 canales out).

### ~~KI-14 — Whisper alucina sobre silencio/ruido~~ ✅ RESUELTO (2026-05-24)
**Detalle:** Whisper small/cpu insertaba frases de su entrenamiento (Amara.org, outros de YouTube "nos vemos en el próximo vídeo / hasta la próxima", "¡Suscríbete!", "¡Belá!") sobre ruido de sala. Cada una disparaba un turn falso.
**Root cause real (diagnosticado con logs 2026-05-24):** el modelo **local small/cpu es demasiado débil** — alucina Y transcribe mal voz real ("Jarvis"→"Yorvi"). El gate de confianza (`no_speech_prob`/`avg_logprob`) **no separa**: las alucinaciones tienen `no_speech_prob` bajísimo (0.03–0.29) y `avg_logprob` solapado con voz real.
**Fix shipped (en capas):**
1. `whisper.py`: `condition_on_previous_text=False` + `hallucination_silence_threshold=2.0` + captura de `no_speech_prob`/`avg_logprob` por segmento (loggeados para tuning).
2. `transcript_filter.is_low_confidence()` (gate genérico, solo atrapa silencio puro) + deny-list extendido.
3. **El fix real: `JARVIS_STT_BACKEND=groq`** → whisper-large-v3-turbo en la nube. Alucinaciones desaparecen, calidad sube, bilingüe funciona. Verificado live por el usuario 2026-05-24.

### ~~KI-15 — TUI no podía conceder consentimiento de routing (personal-sensitive → nube)~~ ✅ RESUELTO (2026-05-26)
**Síntoma:** en el TUI, cualquier consulta `personal-sensitive` (ej. "envíame un correo a **mi** correo") con `JARVIS_STRICT_LOCAL_FOR_PERSONAL=false` reventaba con `error: consent required to route to groq-fast for personal-sensitive`. El TUI pasaba `consent_granted=False` hardcodeado y no tenía UI para concederlo.
**Fix shipped:** consentimiento persistido (ADR 0004 + preferencia de autonomía). `jarvis_core/consent.py` + settings `consent_personal_cloud` / `consent_state_path` (default `data/consent.json`, gitignored). El TUI captura `ConsentRequiredError` en `begin_stream`, pregunta y/n **una sola vez** reusando `_confirm_pending`, **recuerda** el grant en disco y reintenta — turnos siguientes y reinicios rutean sin re-preguntar. El CLI también lee el grant persistido (autónomo sin `--consent`). `begin_stream` ahora persiste el turno del usuario *después* del gate de consent (sin doble-persist al reintentar).

### ~~KI-16 — Confirmación de tools (y/n) se rompía en modo voz~~ ✅ RESUELTO (2026-05-26)
**Síntoma:** al pedir una acción `confirm`/`dangerous` (ej. `gmail_send`) en el TUI con voz activa, aparecía la compuerta "escribe y para confirmar", pero al dar `y` no se ejecutaba nada y la compuerta quedaba huérfana. El correo "se enviaba" solo en la narración del modelo (alucinación).
**Root cause:** `_send_message` es `@work(exclusive=True)`. Mientras la compuerta esperaba la confirmación (worker bloqueado en `_confirm_pending`), el watcher de voz reenviaba **cualquier** transcript (ruido ambiente o el "sí" hablado) a `_send_message` → al ser *exclusive*, **cancelaba el worker bloqueado** → la confirmación moría y el tool nunca corría. Incluso el `y` tipeado fallaba porque el ruido ya había cancelado el worker (dejando `_confirm_pending=None`).
**Fix shipped:** `_consume_for_pending_confirm()` — mientras hay una confirmación pendiente, **todo** input (tecla o voz) lo consume la compuerta y nunca arranca un worker nuevo. Solo un sí/no claro la resuelve; lo ambiguo se ignora (loggeado). Cableado en `handle_submit` y en `_run_voice_watcher`. Ahora el "sí" hablado también confirma. Backend de envío verificado independientemente (GmailClient envió un correo real id `19e631fb…`). 10 tests nuevos.

### ~~KI-17 — TUI: "No puedo enviar correos" sin compuerta (envío no ocurre)~~ ✅ RESUELTO (2026-05-26)
**Síntoma (2026-05-26):** en el TUI, "envíame un correo a mí mismo" → Jarvis respondía "No puedo enviar correos sin la configuración adecuada de Google", **sin** compuerta de confirmación y sin enviar.
**Root cause real: el venv de `apps/tui` no tenía el extra `google`** de `jarvis-core`. Las deps de Google (`google-api-python-client`, `google-auth`, `google-auth-oauthlib`) están declaradas como `optional-dependencies` en `apps/core`; `apps/tui` dependía de `jarvis-core` **sin** el extra, así que su venv no las instalaba. El CLI funcionaba porque corre desde el venv de `apps/core` (que sí trae el extra).
**Cadena del bug (de los logs `/tmp/jarvis-tui.log`):** el clasificador **sí** rutea a tools (`stream action turn`), Scout **sí** llama `gmail_send` en round 1 (`tool_calls=1`), pero la ejecución lanza `GoogleAuthError: "Falta la dependencia de Google…"` → `ToolError` → `_execute_tool_call` devuelve `"error: …"` → en round 2 Scout reacciona al error rehusando ("no puedo enviar correos directamente"). No salió compuerta porque `gmail_send` ya tenía **consentimiento recordado** (`data/consent.json`) → `_tui_confirm` auto-aprueba sin prompt → ejecuta → error (15 ms, sin intervención humana).
**Fix shipped:** `apps/tui/pyproject.toml` ahora depende de `jarvis-core[google]`; `uv sync` instala las deps en el venv del TUI. Verificado: `GmailClient.send_message` desde el venv de `apps/tui` envía un correo real (id `19e6641c…`).
**Fix secundario (diagnóstico):** `jarvis_tui.main._configure_logging` forzaba `root.setLevel(INFO)` e **ignoraba** `JARVIS_LOG_LEVEL` — por eso el `_log.debug("tool … raised")` de `_execute_tool_call` quedaba silenciado y el error de la tool no aparecía en el log. Ahora respeta `JARVIS_LOG_LEVEL` (default INFO).
**Lección:** la hipótesis inicial "proceso viejo" era falsa; el log mostró que la tool **sí** se llamaba. La evidencia (log → `gmail_send` llamado; envío directo desde el venv del TUI → `GoogleAuthError`) apuntó al venv sin el extra. Root-cause-first: leer el log antes de concluir.
**Descartado previamente con evidencia:** token OK, Gmail API habilitada, backend envía, compuerta funciona (pilot tests verdes), clasificador rutea a tools, CLI envía.

### KI-11 — Ambient stream STT sin language hint 🟡
**Detalle:** `apps/host-client/src/jarvis_host/ambient/transcript_stream.py:139` llama `self._stt.transcribe(wav)` sin idioma. Whisper autodetect funciona bien para audios largos (modo meeting) pero podría alucinar en silencios.
**Update 2026-05-24:** el path de **requests** (no ambient) ahora usa Groq large-v3 con `JARVIS_STT_LANGUAGE=` vacío → auto-detect bilingüe fiable. El ambient stream sigue con su propio path; revalidar si hay transcripciones extrañas en sesiones ambient (y considerar moverlo también a Groq).
**Prioridad:** Baja.

### KI-18 — `recall` no recupera bien la memoria 🟡 CORE REPAIRED; UX VALIDATION OPEN

**2026-09-14:** hash recall replaced with a versioned local multilingual index;
automatic prompt retrieval in both paths, bounded relevance, validated backup and
resumable SQL repair. See [current contract](memory-history.md). Synthetic local
model/LLM and real index counts pass; broad owner voice/workflow validation remains.
The following description is the historical symptom.

**Síntoma (2026-05-26, reportado por el usuario):** al pedir recordar cosas, el `recall`/memoria no trae lo esperado de forma fiable. Falta optimizar la recuperación.
**Sospechas a investigar:** embeddings (`StubEmbedder` vs `make_embedder` real en la ruta del TUI), `top_k`/umbral de similitud, qué turnos se indexan vs se consultan, y si el slice de contexto compite con la búsqueda semántica.
**Prioridad:** Media. Pendiente de fase propia (no bloquea 3d.3).

### KI-19 — STT escribe mal el cuerpo de algunos correos 🟡 ABIERTO
**Síntoma (2026-05-26, reportado por el usuario):** al dictar un correo por voz, el cuerpo sale con errores de transcripción. Es principalmente calidad de STT, no del path de envío (que ya funciona, ver KI-17).
**Relación:** [[KI-11]] (STT language hint en ambient). Considerar revisar el path de requests con Groq large-v3 y/o un paso de limpieza/confirmación del borrador antes de enviar.
**Prioridad:** Baja-Media. Pendiente.

### KI-20 — Confirmaciones de seguimiento ("sí") pierden la intención de acción 🔴 ABIERTO
**Síntoma (2026-05-26):** "resúmeme mi CV del drive" → Jarvis hace `drive_search`, encuentra el archivo y ofrece "¿Desea que lea su contenido?". El usuario responde **"si"** → Jarvis **alucina** el resumen sin leer el archivo.
**Root cause (confirmado en `/tmp/jarvis-tui.log`):** el clasificador es *stateless por turno*. "si" (1 palabra) → `is_chat_only=True` → `needs_action_tool=False` → path de **chat puro sin tools**. Scout no llama `drive_read`; genera la respuesta desde el nombre del archivo que quedó en el historial → inventa el contenido. El log lo prueba: tras la respuesta del search NO hay "stream action turn" ni "tool-loop" para el turno "si", solo un POST a groq (chat_stream).
**Clase:** es el hueco cross-cutting de routing conversacional ya anotado para **Router v2 (Phase 5.0)**: el clasificador no ve el contexto, así que una confirmación a una acción propuesta cae fuera del tool-loop.
**Opciones de fix:** (a) que el orquestador detecte una acción propuesta pendiente + turno afirmativo y reentre al tool-loop; (b) Router v2 con clasificación consciente del contexto; (c) que el tool-loop ejecute la lectura en el mismo turno del search en vez de ofrecer y esperar "sí".
**Mitigación shipped (2026-05-26):** regla anti-fabricación en la persona (`OPERATING_PRINCIPLES` + `CHAT_ONLY_GUIDANCE`): el modelo ya no inventa el contenido de un archivo/correo/documento que no leyó — dice "necesito leerlo primero" y guía al señor a pedir la lectura explícita. Verificado en vivo 3/3 con el caso del CV (antes: "empresa XXX"; ahora: "necesito leer el archivo para resumirlo"). NO resuelve el routing en sí (el "sí" sigue cayendo a chat puro), pero elimina el síntoma peligroso (alucinación) y reencauza al flujo de acción.
**Prioridad:** el routing real sigue Alta → Router v2. El síntoma de alucinación: **mitigado**.

### KI-21 — `drive_read` no extrae contenido de PDF/DOCX (solo metadata) 🟡 ABIERTO
**Síntoma:** un CV típico es PDF o `.docx`. Por la decisión de 3d.3 (solo metadata para binarios; export solo para Google-native Docs/Sheets/Slides), `drive_read` de un PDF/DOCX devuelve `content=None` + nota → el modelo no tiene contenido y tiende a alucinar.
**Decisión original (2026-05-26):** el usuario eligió "export texto + metadata, sin extracción de PDF" — esto es esa limitación, no un bug. Pero hace `drive_read` poco útil para el caso real más común (CVs, informes).
**Opciones:** añadir extracción de texto para `.docx` (python-docx) y/o PDF (pypdf) al extra `google`; o documentar que solo soporta Docs nativos/texto.
**Mitigación shipped (2026-05-26):** la nota de `drive_read` para binarios ahora es directiva ("NO resumas ni inventes su contenido — informa al señor que aún no puedes leer este tipo de archivo") + la regla anti-fabricación de [[KI-20]]. Así, ante un PDF/DOCX el modelo informa la limitación en vez de alucinar. La extracción real sigue pendiente.
**Usabilidad shipped (2026-05-26):** `drive_read` ahora acepta `name` (nombre o fragmento) además de `file_id` — busca y lee la mejor coincidencia en un solo paso. Antes exigía el ID exacto (de `drive_search`), inviable por voz. Reduce el encadenado frágil search→read que Scout malformaba (ver [[KI-22]]).
**Actualización 2026-07-02 (browser-first):** `drive_read` es lectura de info, así que sigue
permitido bajo la política browser-first — pero el navegador supervisado también cubre "léeme el
CV" abriendo el archivo en Drive. La extracción PDF/DOCX por API solo vale la pena si la lectura
API se mantiene como camino rápido.
**Prioridad:** Baja (era Media). Decidir junto con [[KI-24]] el destino de las tools API read-only.

### ~~KI-22 — Error 400 `tool_use_failed` crudo llegaba al usuario~~ ✅ RESUELTO (2026-05-26)
**Síntoma:** "lee el archivo X" → el TUI mostraba `error: groq-fast chat failed: Error code: 400 - tool call validation failed... 'file_id': expected string, but got object`. Scout (Llama 4 Scout) emitió una tool call malformada (`drive_read` con `file_id` como objeto — una `drive_search` anidada); el `LLMProviderError` resultante no se capturaba en `_run_tool_loop` y el 400 crudo llegaba al usuario.
**Fix shipped:** `_chat_with_tool_retry` en el orquestador — ante un error de validación de tool-call (`_is_tool_validation_error`: detecta `tool_use_failed`/`tool call validation failed`/`did not match schema`), reintenta una vez con tools y, si vuelve a fallar, hace un fallback sin tools para dar una respuesta en prosa coherente (la regla anti-fabricación de [[KI-20]] la mantiene honesta). Nunca un 400 crudo al usuario. Errores no relacionados con tools siguen propagándose. Combinado con `drive_read` por nombre ([[KI-21]]), el encadenado frágil casi desaparece. 2 tests nuevos.

### KI-24 — Gmail API token expirado (la API directa falla, cae al navegador) 🟡 ABIERTO
**Síntoma (2026-06-07, verificado en log live):** al pedir "entra a mi correo", el tool-loop intenta primero `gmail_search` (API directa) y falla; el modelo narra "la integración directa con Gmail tiene el token expirado. Voy a intentar por el navegador".
**Root cause:** el token OAuth de Google (`data/google-token...`) caducó y no se refrescó. Afecta a `gmail_*`, `calendar_*`, `drive_*`.
**Fix propuesto:** re-ejecutar el flujo de auth de Google para regenerar el token. Revisar si el refresh-token sigue válido o hay que re-consentir.
**Actualización 2026-07-02 (browser-first):** bajo la política vigente (acciones por navegador
supervisado; APIs solo lectura de info) este KI queda **casi obsoleto**: el flujo principal de
correo/calendario ya no depende de la API. Solo importa si se re-usa la lectura API (`gmail_search`
/`drive_read` para info rápida) — en ese caso basta re-correr `jarvis google-auth`.
**Prioridad:** Baja (era Media). Cerrar del todo cuando se decida el destino de las tools API
read-only.

### KI-25 — Latencia del tool-loop de browser (≈15s por mensaje) 🟡 ABIERTO (Media — es el modelo, no el backend)
**Síntoma original (2026-06-07):** "entra a mi correo y muéstrame el último mensaje" → rounds de 16/20/30s+ sin terminar. **Confirmado resuelto el cuello de diseño:** tras migrar a BrowserOS-MCP (2026-06-08), abrir/leer un mensaje concreto va en **~15s** y la pestaña abre rápido. Ya NO hay timeouts de 10s adivinando selectores CSS (el snapshot indexado lo elimina).
**Root cause de los ~15s restantes:** es **latencia del modelo** (`moonshot-kimi`), no el backend. El flujo son ~3 rounds (snapshot → click-by-id → leer), cada uno ~5s de Kimi. El benchmark ya lo probó: el modelo es el cuello, no la red ni los selectores.
**Benchmark (2026-06-07, `apps/core/scripts/bench_tool_models.py`):** Moonshot Kimi 7.5s, NIM 5.4s; Groq-scout/Gemini-flash rápidos pero **abandonan** la tarea. **NIM descartado** pese a gratis/rápido: entrena con los inputs → viola D4 con contenido de Gmail (ver [[reference_nim_privacy_no_personal_data]]).
**Avances (2026-06-17):**
1. ✅ **Poda de snapshots viejos** (commit `a889992`): `orchestrator._prune_stale_snapshots()` reemplaza cada `browser_snapshot` del historial salvo el último por un placeholder antes de cada round (sus ids quedan obsoletos al cambiar de página). `browser_extract`/contenido real nunca se toca. **−66% del historial** en el caso típico de 3 rounds; validado live (BrowserOS+Moonshot: la poda dispara y la tarea completa correcta).
2. ❌ **Filtrar estructura del snapshot — descartado.** Validación live mostró que `take_snapshot` **ya devuelve una lista plana** `[id] role "label"` (una por línea, sin líneas contenedoras que podar; el árbol indentado es `take_enhanced_snapshot`, ya descartado). El filtro era un no-op → revertido. Solo quedó `raw_chars` (observabilidad) + comentario del formato real.
**Hallazgo clave de la validación live (2026-06-17):** la latencia la dominan los **rounds × ~5s de Kimi**, NO el tamaño del historial. La poda ahorra tokens/contexto (garantizado, sin riesgo) pero **no es la bala de plata de los ~15s**.
**Investigación web (2026-06-27):** ver `docs/research/browser-agent-latency.md` — cómo los
agent-browsers modernos recortan latencia (DOM>screenshots, menos rounds, menos tokens/round,
KV-cache, modelo rápido para pasos mecánicos). Confirma que la palanca es **rounds × latencia del
modelo**, no el backend.
**Pendientes para recortar latencia (priorizado, validado contra la literatura):**
1. ✅ **HECHO (2026-06-27) — Menos rounds: reusar el snapshot que devuelve la API nueva.**
   `browser_open` (vía `navigate`) y `browser_click` (vía `act`) ahora **devuelven el snapshot
   fresco inline** (helper `session.format_page_view`, envuelto untrusted, capado a 16k). El modelo
   actúa sobre los refs sin un `browser_snapshot` aparte → colapsa snapshot→acción→snapshot
   (~5→~3 rounds). El prompt de persona lo refleja. El pruning de KI-25 se extendió a
   `browser_open`/`browser_click` (`_SNAPSHOT_TOOLS`) para no acumular snapshots viejos. Verificado
   end-to-end vivo (open de Gmail trae el snapshot del inbox con refs). Tests:
   `test_browser_open_returns_inline_snapshot`, `test_browser_click_returns_inline_snapshot`,
   `test_prune_covers_open_and_click_snapshots`.
2. **`grep` surgical** (`browser_grep`): localizar el ítem (p.ej. "último correo de X") sin volcar
   la bandeja entera → menos tokens/round. (SIGUIENTE)
3. **Modelo rápido para el tool-loop** (minimax-m3 para clicks, kimi solo para redactar) — validar
   que no abandone la tarea (Groq-scout/Gemini-flash la abandonan).
4. **Orden KV-cache-friendly** (historial antes, snapshot al final) + **narración de progreso**
   (`narrate` ya existe) para que no se perciba colgado.
**Prioridad:** Media — funciona, solo es lento. Tras cerrar [[KI-28]]/[[KI-32]] (ya resueltos), esta
es la siguiente palanca de UX del navegador. `moonshot-kimi` se queda al frente del `tools_chain`
por ahora.

### ~~KI-26 — Modalidad `supervised_browser` no fuerza browser tools (el modelo elige la API)~~ ✅ RESUELTO (2026-06-07, paths principales)
**Síntoma (2026-06-07, log live):** aun pidiendo explícitamente "abre el navegador, entra a mi correo", el routing eligió bien `modality: supervised_browser (explicit browser cue)`, pero el modelo (Kimi) llamó `gmail_search` (API) en el round 1 en vez de las browser tools. Solo cayó al navegador en round 2, tras fallar la API ([[KI-24]]).
**Root cause:** la modalidad se loggea y activa el modo supervisado, pero **no restringía el tool-set ni sesgaba el prompt** hacia las browser tools. El modelo veía las 22 tools (incluidas `gmail_*`) y elegía la API por costumbre.
**Fix shipped:** `orchestrator._apply_supervised_browser_tools()` — cuando `modality == supervised_browser`, (a) **oculta** las tools `gmail_*`/`calendar_*`/`drive_*` del tool-set de ese turno (filtro por prefijo `_SUPERVISED_BROWSER_HIDDEN_PREFIXES`), y (b) reconstruye `messages[0]` con `SUPERVISED_BROWSER_DIRECTIVE` (persona): "usa `browser_*` EXCLUSIVAMENTE, las APIs no están disponibles este turno". `PersonaContext` ganó `modality_hint`. Cableado en `begin_stream` (streaming/TUI) y en el path no-bridge de `process_text` (CLI). 5 tests nuevos (persona + helper).
**Gap pendiente:** el **bridge path** de `process_text` (`use_bridge=True`) corre el tool-loop ANTES de calcular la modalidad, así que ahí el filtro aún no aplica. El TUI usa `begin_stream` (cubierto) y el CLI por defecto usa el path no-bridge (cubierto). Documentado para cuando se toque el bridge.
**OJO (2026-06-17):** este fix actúa **solo cuando la modalidad ya es `supervised_browser`**. El dolor real reportado por Javier es que la modalidad **no se detecta** con lenguaje natural → ver [[KI-28]] (la detección, no el tool-set, es el agujero).
**Prioridad:** era Alta. Resuelto en los paths que usan TUI/CLI. Pendiente revalidar live junto con [[KI-25]] (velocidad).

### ~~KI-27 — Modalidad no es pegajosa: follow-ups sin cue salen del navegador~~ ✅ RESUELTO (2026-06-07)
**Síntoma (2026-06-07, smoke live de Javier):** con el browser supervisado ya abierto y logueado, los turnos de seguimiento "costaban 2 veces". El turno inicial sin cue claro intentó la API de Google; "abre el último mensaje" y "redacta un correo" reintentaban la API en vez de operar el navegador ya abierto.
**Root cause:** `select_modality` es una función pura del **texto del turno actual** — solo devuelve `supervised_browser` ante un cue explícito ("en el navegador", "entra a mi correo"). Cada follow-up sin cue volvía a `fast_api`, reapareciendo las `gmail_*` y el modelo elegía la API. No era el modelo "perdiendo contexto": era el router saliendo del modo browser cada turno. Complementa a [[KI-26]] (que sí restringe el tool-set, pero solo cuando la modalidad ya es supervised).
**Fix shipped:** modalidad **pegajosa**. `select_modality` gana el parámetro `active_supervised_session`; si hay una sesión de browser supervisada activa y el turno es accionable (`needs_action_tool` o `needs_realtime`), devuelve `supervised_browser` aunque falte el cue (razón "active supervised browser session (sticky)"). El chat puro (modality `None`, p.ej. "qué hora es") NO queda atrapado. `orchestrator._select_and_log_modality` consulta `is_session_active() and is_session_supervised()` y lo pasa. 5 tests nuevos (`tests/router/test_modality.py`).
**Pendiente:** revalidar live que ahora los follow-ups van directo al navegador sin repetir. El turno **inicial** sin cue sigue dependiendo de la lista de cues (no hay sesión todavía) — si molesta, ampliar cues o sesgar el primer turno.
**Prioridad:** era Alta (UX del flujo real). Resuelto; pendiente smoke live.

### KI-42 — El agente no abre el correo pedido: devuelve la bandeja y agota el tool-loop 🟢 NO REPRODUCIDO (2026-07-12)
**Síntoma (2026-07-07, PWA en iPhone):** "muéstrame el último correo" → Jarvis
abre Gmail pero **se queda en la bandeja de entrada**; no abre el mensaje
concreto. En el log del core aparece `tool-call loop exhausted 5 rounds;
forcing plain reply` (repetido). El screenshot que llega es la bandeja, no el
correo. Relacionado pero distinto de [[KI-25]] (esa es *latencia* del tool-loop;
esta es *no completar* la tarea) y de [[KI-28]] (esa es no *entrar* al browser;
esta es entrar pero no *navegar* al objetivo).
**Segunda cara del mismo turno ([[KI-28]] / [[KI-20]]):** cuando el dueño dijo
"ahora sí hazlo" (anáfora, sin cue explícito ni la palabra "correo"), el router
no reconoció la intención de browser y respondió "déjame verificarlo" sin
llamar tool; hubo que repetir el pedido textual. Confirma que la detección de
entrada por cues-substring sigue siendo el agujero (se cierra con Router v2, 5.0).
**Hipótesis a diagnosticar:** el agente hace snapshot de la bandeja pero no
emite el click-by-id sobre el primer mensaje (o lo emite mal y reintenta hasta
agotar las 5 rondas). Falta logging detallado de qué tools intenta en cada
ronda. **Siguiente paso:** subir verbosidad del tool-loop del browser y capturar
un turno real para ver si es un click que falla (quick win) o falta de
capacidad de planificación (→ Router v2 / mejor modelo para pasos mecánicos).
**Prioridad:** Alta — es el uso #1 real del navegador por voz.
**Reprueba en vivo (2026-07-12, PWA iPhone, post-fix KI-43):** "muéstrame el
correo" → BrowserOS arrancó, abrió Gmail **y navegó al mensaje concreto** (título
de ventana = asunto del correo; screenshot servido a la PWA ~22s tras el STT).
No reproducido. Se deja en observación: si reaparece, el siguiente paso sigue
siendo subir la verbosidad del tool-loop (args + preview de resultado por ronda
en `orchestrator.py::_execute_tool_call`). La *segunda cara* (anáfora "ahora sí
hazlo" sin cue) sigue abierta como [[KI-28]]/[[KI-20]] → Router v2 (5.0).
**Instrumentación SHIPPED (2026-08-11):** `_execute_tool_call` ahora loguea
`tool-call <name> args=…` y `tool-call <name> result=…` (preview truncado a 200
chars, `_truncate`) para cada tool call, y el error del dispatch sube de DEBUG a
INFO. Con esto, la próxima vez que aparezca "tool-call loop exhausted" el journal
muestra exactamente qué args mandó el modelo y qué devolvió cada ronda (bandeja
vs mensaje abierto). 2 tests nuevos en `tests/test_tool_loop.py`. La confirmación
**en vivo sigue pendiente** (hub apagado).

---

### KI-43 — BrowserOS no arranca desde el servicio systemd: sin `WAYLAND_DISPLAY`/`DISPLAY` ✅ RESUELTO (2026-07-09)
**Síntoma (2026-07-09, PWA en iPhone):** "muéstrame el correo" → Jarvis solo
dice "enseguida señor" y no pasa nada; BrowserOS nunca abre. En el journal:
`[browser] BrowserOS launched but its MCP endpoint never answered`, seguido de
un traceback largo en `session.initialize()` y el WebSocket del PWA cerrándose.
**Enmascaraba a [[KI-42]]:** el turno ni siquiera llegaba a navegar — fallaba en
el arranque del navegador, así que KI-42 (no abre el correo concreto) no se
reprodujo esta vez y sigue sin confirmar en vivo.
**Causa raíz:** `jarvis-core` corre como **systemd user service** iniciado en
boot (antes del login gráfico) y Hyprland **no importa** su entorno gráfico a
`systemd --user`. Resultado: el proceso del servicio no tiene `WAYLAND_DISPLAY`
ni `DISPLAY`. Al lanzar BrowserOS (Chromium) heredando ese entorno sin display,
Chromium no puede pintar ventana → su servidor MCP (atado al navegador vía CDP)
nunca levanta. Funcionaba al probar manualmente porque la terminal sí tenía el
display. Diagnóstico: el mismo binario lanzado desde un shell con display da
MCP 200 en ~12s; el entorno del PID del servicio no tenía las vars de display.
**Fix (`browser/session.py`):**
1. `_graphical_env()` — descubre `WAYLAND_DISPLAY` (socket en `$XDG_RUNTIME_DIR`),
   `DISPLAY` (socket X en `/tmp/.X11-unix`) y `HYPRLAND_INSTANCE_SIGNATURE`
   (dir más reciente en `$XDG_RUNTIME_DIR/hypr`) de la sesión gráfica **viva al
   momento del spawn**, e inyecta solo lo que falte en el env del hijo BrowserOS.
   No-op si el proceso ya tiene display. `jarvis-core` sigue headless 24/7; solo
   el hijo GUI obtiene display, y el que existe *ahora* (correcto: BrowserOS se
   lanza on-demand, ya con el usuario logueado).
2. Fail-fast en `_connect`: si `_ensure_browseros_running()` devuelve False,
   levanta un `RuntimeError` accionable en vez de colgar `_CONNECT_TIMEOUT_SECONDS`
   en `initialize()` con un traceback feo.
**Validación:** E2E real con el entorno despojado de display (idéntico al de
systemd) → `_graphical_env` descubrió las 4 vars, BrowserOS levantó, MCP 200 en
7s. Tests nuevos (discovery + no-op + fail-fast). Suite core 871 passed.
**Confirmado en vivo (2026-07-12):** turno por voz desde la PWA con el servicio
arrancado en boot (sin display en su env) → BrowserOS abrió y navegó. Cerrado.
**Prioridad:** Alta (bloqueaba todo el navegador por voz desde la PWA).

---

### KI-44 — Windowrule de ws10 no dispara: BrowserOS corre en XWayland y la clase va capitalizada ✅ RESUELTO (2026-07-12)
**Síntoma (2026-07-12, reprueba de KI-43):** BrowserOS abrió en el workspace
activo del dueño, no en el ws10 dedicado (4.2.3a), y sin fullscreen.
**Causa raíz:** la windowrule de `hyprland.conf` matcheaba `chromium-browser`
en minúscula. El casing de la clase depende del backend: en Wayland nativo el
`app_id` es `chromium-browser`, pero BrowserOS lanzado por `jarvis-core` (sin
flags ozone) usa **XWayland**, donde `WM_CLASS` se reporta `Chromium-browser`.
El regex de la regla es case-sensitive → nunca disparó para la ventana real.
**Fix:** `(?i)` en ambas reglas de `~/.config/hypr/hyprland.conf` (config fuera
del repo, como el resto de 4.2.3a):
`windowrule = match:class (?i)chromium-browser, workspace 10 silent` (+ fullscreen).
Cubre ambos backends; si algún día se lanza con `--ozone-platform=wayland`
sigue funcionando. Verificado con `hyprctl reload` + ventana movida a ws10
fullscreen. Backup previo en `hyprland.conf.bak-ki44`.

---

### KI-45 — Sesión MCP cacheada queda muerta si BrowserOS muere: el browser entero se atasca ✅ FIX APLICADO — smoke en vivo pendiente (2026-07-12)
**Síntoma (2026-07-12):** tras cerrar BrowserOS externamente (kill / el dueño
cierra la ventana / crash), el siguiente turno por voz devuelve "el navegador
tiene problemas técnicos" y no hace nada. En el journal:
`anyio.ClosedResourceError` en `send_request` (también en el screenshot
post-turno: `post-turn browser screenshot failed`). El estado persiste: **todos**
los turnos de browser fallan hasta reiniciar el servicio.
**Causa raíz:** `get_session()` (`browser/session.py`) devolvía la sesión MCP
cacheada del singleton sin comprobar que su transporte siguiera vivo. Si el
proceso BrowserOS moría debajo, la sesión quedaba zombie y nada la invalidaba.
**Fix (`browser/session.py`):** `_call_raw()` — helper compartido por
`call_tool` y `screenshot_page` — captura errores de transporte muerto
(`anyio.ClosedResourceError`/`BrokenResourceError`/`ConnectionError`), descarta
la sesión cacheada (`_drop_session`, identity-guarded, aclose con timeout 2s) y
**reintenta una vez**: `get_session()` reconecta y relanza BrowserOS si hace
falta. Reintentar es seguro: transporte muerto ⇒ la llamada nunca llegó a un
navegador vivo. Si el reintento también falla → `RuntimeError` limpio, no
traceback crudo.
**Validación:** 2 tests nuevos (reconexión + error limpio en doble fallo);
suite core 873 passed. **Smoke en vivo pendiente** (ver handoff 2026-07-12;
hub apagado 2026-08-11, instrucciones en `docs/smoke-test-diary.md` ST-25/ST-26).
**Prioridad:** Alta — escenario cotidiano (el dueño puede cerrar el navegador).

---

## Verificar antes de cada avance de fase

- [ ] `uv run pytest -q` en `apps/core/` → 633+ passed
- [ ] `uv run pytest -q` en `apps/host-client/` → 109+ passed
- [ ] `uv run pytest -q` en `apps/tui/` → 62+ passed
- [ ] `uv run mypy src/` en `apps/core/` → 0 errores nuevos
- [ ] Pre-commit clean: `git add . && git commit` no falla por ruff/mypy
- [ ] `uv run jarvis-tui` arranca, autostartea voz, "qué hora es" responde Santiago, `ctrl+c` sale sin assertion PortAudio.
- [ ] Verificar `.env` tiene `JARVIS_MASTER_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `JARVIS_TIMEZONE`, `JARVIS_MIC_DEVICE`, `JARVIS_SPEAKER_DEVICE`.
- [ ] No hay secrets en el diff: `git diff HEAD` no contiene keys/tokens.
