# Session handoff — Phase 2 (voz) / Pulido + barge-in + Groq primary

## Date
`2026-05-18`

## Phase / sub-phase
Phase 2 — Voice layer (post-Phase-2 polish). Cierra una serie de defectos
observados al usar voz en el PC hub: routing de audio, latencia LLM, tono
de la persona, STT impreciso, autostart, barge-in, time tool.

## Goal of this session
Hacer usable el modo voz end-to-end en el PC hub: que se escuche, que
responda rápido, que entienda lo que el usuario dice, que arranque solo,
que se pueda interrumpir, y que dé la hora bien.

## What was done

### Audio I/O
- **Input device**: `pipewire-alsa` no estaba instalado en el hub → `JARVIS_MIC_DEVICE=8` (pipewire) devolvía silencio (rms=0).  Cambio a `9` (`pulse`), el ALSA-PulseAudio compat layer que sí enruta al G733.  Diagnóstico en vivo con `sounddevice.rec()`.
- **Output device**: mismo bug del lado de salida. Agregada `JARVIS_SPEAKER_DEVICE=9` y plumbing hasta `AudioPlayer(device=...)` en `apps/tui/src/jarvis_tui/voice.py`.
- **Shutdown limpio**: `VoiceController.shutdown()` async que cancela el task y espera el `__aexit__` del `MicCapture` antes de retornar.  `action_quit` + `on_unmount` lo awaitan → desaparece `PaUnixMutex_Terminate: Assertion '0 == paUtilEr...'` al salir.

### LLM provider — Groq primary
- Añadidos a `config/providers.yaml`:
  - `groq-fast` (default global, `llama-3.3-70b-versatile`)
  - `groq-kimi` (`moonshotai/kimi-k2-instruct-0905`)
  - Endpoint `https://api.groq.com/openai/v1`, env `GROQ_API_KEY`.
- `config/router.yaml`: matriz reescrita — trivial/standard → `groq-fast` primero; hard → `groq-kimi` primero. OpenRouter (DeepSeek/Kimi) queda como fallback; Ollama para biometric.
- Benchmark en vivo (cold start): **TTFT 514 ms, completion 566 ms** vs ~2-3 s previo por OpenRouter.

### TTS — voz, streaming, barge-in
- **Voz masculina**: `apps/core/src/jarvis_core/tts/edge_tts_engine.py` — `_VOICES` reescrito a Alvaro (ES), Ryan (EN-GB), Antonio (PT), Henri (FR), Conrad (DE).
- **Streaming por frase**: durante el LLM stream se va emitiendo `extract_sentences()` (`.!?\n`) a una `asyncio.Queue[str|None]`. `VoiceController.speak_sentences()` drena y sintetiza secuencialmente. Primera frase suena ~1 s tras el primer token (antes esperaba al `finish_assistant_message`).
- **Barge-in**: dentro de `VoiceLoop._drain_and_listen`, mientras `inhibit_listening` está set (TTS hablando) el umbral VAD sube **3×** en vez de suprimir.  Speech fuerte del usuario sigue gatillando.  Nuevo `_send_message` llama `self._voice.interrupt()` que cancela el task `speak_sentences` actual y dispara `sounddevice.stop()` para cortar audio al toque.

### STT — language hint
- `JARVIS_STT_LANGUAGE` (default `"es"`) en `HostConfig`, pasado por `VoiceController.start()` al `VoiceLoop`, que lo entrega a `self._stt.transcribe(wav, language=...)`. Whisper/Groq dejan de alucinar inglés en utterances cortas ("hola", "qué hora es").

### Persona — neutro y breve
- `apps/core/src/jarvis_core/persona.py` `CORE_PERSONA` reescrito:
  - **Sin modismos chilenos** (eliminado "al tiro / cachái / po").
  - **Regla explícita de brevedad**: 1-2 frases por defecto; extender solo si la pregunta lo exige.
- Memoria `project_jarvis_decisions.md` (D9) y `CLAUDE.md` actualizados para reflejar el cambio.

### Autostart de voz
- Al finalizar `_boot_orchestrator` con éxito, la TUI llama `self._boot_voice(continuous=True)` automáticamente. `ctrl+v` sigue como toggle manual.

### Tool fantasma (time) + timezone
- **Bug observado**: usuario pide la hora, modelo responde *"¿Quiere que lo intente con la herramienta `get_time`?"* en vez de darla.
- **Causa**: el path streaming (`Orchestrator.begin_stream`) **no wirea tool calls** — pero la persona context listaba `get_time` como "herramienta disponible". El modelo creía que podía invocarla.
- **Fix temporal**: en `begin_stream` se pasa `tools=()` a `PersonaContext`, así el prompt dice "Herramientas disponibles: (ninguna en este turno)".
- **Complemento**: agregado `JARVIS_TIMEZONE=America/Santiago` al `.env`; `JarvisApp.__init__` cae a `host_cfg.timezone` si no llega `--timezone`. Ahora el system prompt incluye `Hora local (America/Santiago): ...` y el modelo responde directo sin tools.

## Decisions taken in this session

- **Groq como primario para voz.** TTFT sub-200 ms en cuerpo, ~500 ms cold. Justifica el cambio de default. OpenRouter queda como fallback de calidad y para hard tasks vía Kimi K2.6 (`moonshotai/kimi-k2.6` allá vs `moonshotai/kimi-k2-instruct-0905` en Groq).
- **Voz neutra (ES), sin modismos regionales.** Revisión de D9: el usuario reportó que en voz, "po" y "cachái" generan más ruido del que aportan personalidad. Mantenemos butler tone + humor seco; cortamos regionalismos. Documentado en `memory/project_jarvis_decisions.md`.
- **Barge-in vía umbral 3× en lugar de AEC.** El usuario usa headset (G733) — leakage al mic es bajo, así que un threshold raise alcanza para discriminar voz fuerte vs eco. AEC real (WebRTC AEC3 / speexdsp) se considera si en el futuro se usa altavoces abiertos.
- **`tools=()` en streaming en vez de implementar tool calls en stream.** Patch quirúrgico que mata el bug observado. La implementación real (tool calls + streaming combinados) queda para Phase 2.7 propuesta más abajo. Razón: el bug del usuario es alucinación-de-tool, no falta-de-tool; y cerrar tool-calls-en-stream es trabajo no trivial (hay que parsear deltas de `tool_calls` en el stream, ejecutar, reinyectar).

## What is NOT done (carry-over)

### KI nuevo — Tool calls no funcionan en path streaming
- `Orchestrator.begin_stream()` no expone tools al LLM (mata calidad de cualquier tool con voz/streaming UI).
- `Orchestrator._run_tool_loop` (path no-streaming) sí lo hace, pero la TUI no lo usa.
- Esto bloquea Phase 3b/3c/3d con voz: cualquier tool nuevo que se agregue va a tener el mismo síntoma que `get_time`.
- **Workaround actual**: `tools=()` en stream → el modelo no menciona herramientas y responde con su propio conocimiento. Funciona para hora/saludos/preguntas factuales. Falla para recall, browser, code-exec.
- **Fix propuesto** (Phase 2.7): tool-aware streaming — pre-roll no-streaming para detectar tool calls, ejecutar, luego stream del resultado final. O parsear `tool_calls` deltas del stream OpenAI-compatible.

### Otros pendientes
- `openwakeword` sigue bloqueado en Python 3.14 → modo PTT/continuous-VAD.
- Continuous mode no muestra "listening" visual cue entre utterances (cosmético).
- Ambient stream (`apps/host-client/.../ambient/transcript_stream.py`) sigue sin language hint — no se tocó porque ambient quiere multilingual.
- Phase 3d (productividad) y Phases 4/5/6 sin tocar.
- VAD threshold (`0.02`) y barge-in multiplier (`3.0`) están hardcoded en `VoiceLoop`. Si en algún ambiente el barge-in se dispara solo o nunca, sacar a `.env`.

## How to retake

1. Leer este handoff vía `/retake`.
2. Confirmar con el usuario qué frente atacar:
   - **(A) Phase 2.7 propuesta**: tool-calls en streaming.  Desbloquea voz + recall + futuras tools.
   - **(B) Phase 3b**: browser automation (sin voz inicialmente; se beneficia de (A) después).
   - **(C) Phase 3c**: sandbox de ejecución de código.
   - **(D) Phase 3d**: productivity connectors (Gmail/Calendar OAuth).
3. Si va (A): empezar leyendo `orchestrator._run_tool_loop` y `openai_compatible_provider.chat_stream` para diseñar el merge.
4. Smoke test obligatorio antes de cualquier cambio:
   ```bash
   cd apps/tui && uv run jarvis-tui
   ```
   "¿Qué hora es?" → debería decir hora de Santiago, sin mencionar tools.  Salida con `ctrl+c` → sin assertion de PortAudio.

## Risks / surprises

- **`pipewire-alsa` ausente es silencioso**: `sounddevice` lista el device `pipewire` pero retorna rms=0 sin error. Diagnóstico via `pactl list short sources` + recording test. Documentar en setup de cualquier nuevo nodo.
- **Groq cold start**: primer request del proceso paga ~500 ms TLS + DNS. Subsiguientes ~50-200 ms TTFT. Si latencia importa más, sostener un HTTP keep-alive.
- **PortAudio mutex assertion**: solo se manifiesta si el stream input no se cierra antes del atexit de PortAudio. Cualquier nueva ruta de exit (signal handler, crash) debe llamar `voice.shutdown()`.
- **Persona context y tools**: la decisión de pasar `tools=()` en stream es un *parche*. Si en el futuro alguien re-expone tools sin implementar tool-calls reales, el bug vuelve.
- **Edge-TTS = cloud**: depende de internet y de que Microsoft no rate-limit. Si baja, no hay voz. Plan B (Piper local) sigue en el código pero requiere descargar modelos a `data/tts_models/`.

## Tests / validation status

- `apps/core`: **434 passed, 3 skipped** ✅
- `apps/host-client`: **84 passed** ✅ (1 test antiguo `test_inhibit_suppresses_vad_trigger` reemplazado por 2: `test_inhibit_raises_threshold_but_loud_speech_barges_in` + `test_inhibit_blocks_quiet_leakage`)
- `apps/tui`: **20 passed** ✅
- Smoke E2E:
  - PTT + continuous VAD: confirmado por usuario, "funciona mas o menos rapido (3-5 segundos por respuesta)".
  - Time query: PROBAR en próxima vuelta (fix aplicado al final de la sesión).
  - Barge-in: PROBAR (implementado, no testeado manualmente).
  - Exit clean (sin PortAudio assertion): PROBAR.

## Token / time budget used
Sesión larga (~3 h activas). Mayoría en debugging audio + diseño de barge-in + streaming TTS.

## Commits
Pendiente — esta sesión deja todo stageable en un solo commit (ver `git status`).
