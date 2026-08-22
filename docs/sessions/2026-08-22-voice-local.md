# Session handoff — Fase 6.5 / Voz local en Mac (Parakeet + Kokoro + VAD + turn)

## Date / Date range
`2026-08-22`

## Phase / sub-phase
Fase 6.5 → A (segunda de 3: I/O ya cerrada `2026-08-22-io-mac.md`, ahora voz). Desbloquea ST-26 (roadmap §6.5 `Next #2` y `PROGRESS.md:54` previo) — deja TUI/host-client con STT/TTS local sin cloud.

## Goal of this session
Instalar el stack de voz local en el Mac hub (M4 Pro) y validarlo sin mic físico: `sherpa-onnx` Parakeet-TDT INT8 (STT offline), `kokoro-onnx` (TTS neural), `Silero VAD` y `Smart Turn v3` (endpointing). Todo debía quedar descargado, integrado y probado con un loopback sintético (TTS→STT) para declarar ST-26 técnicamente desbloqueado, antes de hacer ST-25 BrowserOS y Router v2.

## What was done
- **Dependencias (3 venvs)**
  - `apps/core/pyproject.toml:43` `audio` (faster-whisper/groq/piper/sherpa) vs `60` `voice` (incluye `kokoro-onnx 0.5.0` + `sherpa-onnx 1.13.3` sin `openwakeword` que rompe en cp312). En `apps/core` se hizo `uv sync --extra dev --extra voice` (antes fallaba con `audio` por `tflite-runtime` cp311-only — nota en `docs/smoke-test-diary.md:707`). `apps/host-client/pyproject.toml:21` ya trae `sherpa-onnx` en main, `apps/tui/pyproject.toml:22` ya trae `kokoro-onnx`+`sherpa` en main — solo `uv sync --extra dev` en host-client y check en tui. Verificado `import sherpa_onnx` (`1.13.3`) y `import kokoro_onnx` en los 3 venvs.
  - Commits previos de I/O se mantuvieron (`51d3fcc`).

- **Modelos descargados (gitignored, ~1.0 GB + 465M tar)**
  - `data/stt_models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2` (465M) → `tar -xjf` → `data/stt_models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/` (`643M`): `encoder.int8.onnx` (622M), `decoder.int8.onnx` (11M), `joiner.int8.onnx` (6M), `tokens.txt` (92K), `test_wavs/{de,en,es,fr}.wav` (ver `apps/core/tests/test_stt_parakeet_integration.py:55`).
  - `data/tts_models/kokoro/kokoro-v1.0.onnx` (310M, `kokoro_engine.py:8`) + `voices-v1.0.bin` (27M) desde `https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0` (ver `.env.example:162`).
  - `data/vad_models/silero/silero_vad.onnx` (2.2M, `apps/host-client/src/jarvis_host/vad.py:14`) y `data/turn_models/smart-turn/smart-turn-v3.2-cpu.onnx` (8.3M, `turn.py:18`) via `curl -SL` (ver `.env.example:135` y `:146`).
  - `curl` con resume (`-C -`) por timeout 120s inicial (Parakeet 242M parcial → resume → 465M completo; Kokoro 310M con stall 49M→ resume + voices 27M ok).

- **Validación STT/TTS/VAD/Turn (sin mic)**
  - `apps/core: uv run pytest tests/test_stt_parakeet_integration.py -v` → **2 passed** (antes `SKIPPED` por modelo ausente) en `1.8s` (`test_real_model_loads`, `test_real_model_transcribes_bundled_wav`).
  - `apps/core: tests/test_kokoro_tts.py` **8 passed**, `tests/test_stt_parakeet.py` **16 passed** (mocked + `is_available`).
  - `apps/host-client: tests/test_vad.py` **9 passed** + `tests/test_turn.py` **6 passed** (buffering, probability, reset, unavailable). Carga real: `SileroVAD(Path('../../data/vad_models/silero/silero_vad.onnx')).is_available True`, silence p=0.012 (`vad.py:88`); `SmartTurnDetector(...).is_available True` (`turn.py:52`), model load ok (silence p=0.98 — high para silencio, esperado).
  - **Kokoro engine directo** (`apps/core/src/jarvis_core/tts/kokoro_engine.py:40`): `KokoroTTSEngine(models_dir=Path('../../data/tts_models/kokoro')).is_available True`, `synthesize('Hello, this is Jarvis.', en) → 88108 bytes`, `synthesize('Hola, soy Jarvis.', es) → 62508 bytes` (WAV mono 24kHz, `kokoro_engine.py:88` float→pcm16).
  - **Parakeet engine directo** (`apps/core/src/jarvis_core/stt/factory.py`): `get_settings().stt_backend` ahora `parakeet` (tras `.env` edit), `make_stt_engine() → ParakeetSTTEngine(is_available True)`, `transcribe(en.wav) → "Ask not what your country..." lang en`, `transcribe(es.wav) → "No preguntes qué puede hacer tu país..." lang es` (resampler 24000→16000 log visible, `stt/parakeet.py`).
  - **Loopback sintético ST-26** (sin mic, valida cadena completa): `Kokoro "Hello, this is Jarvis testing the voice loop." (130092 bytes)` → `Parakeet.transcribe(wav) → "Hello, this is Jarvis testing the voice loop."` exacto (24kHz resampled a 16k). Es la prueba de que STT y TTS comparten formato y el core puede encadenarlos sin Groq/EdgeTTS.

- **Config y servicio**
  - `.env` (gitignored, `PROGRESS.md:83`): añadido bloque voz (`JARVIS_STT_BACKEND=parakeet`, `JARVIS_STT_LANGUAGE=en`, `JARVIS_PARAKEET_PROVIDER=cpu`, `JARVIS_PARAKEET_NUM_THREADS=2`, `JARVIS_KOKORO_VOICE_EN=bm_daniel`/`_ES=em_alex`, `JARVIS_VAD_BACKEND=silero`, `JARVIS_TURN_DETECTOR=smart`, `JARVIS_TIMEZONE=America/Santiago`). `apps/core/src/jarvis_core/config.py:152` `stt_backend` default `whisper` → ahora `parakeet` vía env; `parakeet_provider` cpu.
  - `scripts/install-macos.sh:25` no embebe env — `WorkingDirectory=apps/core` y `pydantic-settings` lee `REPO_ROOT/.env` al arrancar, así que basta reiniciar: `launchctl bootout` + `bootstrap` → pid `94213`, `/healthz` 200, logs `Loading weights: 103/103` sin error (ver `~/Library/Logs/jarvis-core.err.log`).
  - `PROGRESS.md` actualizado (Current phase, nuevo Done voice, Next reordenado, Artifacts, How to resume, last updated 2026-08-22).

## Decisions taken in this session
1. **`voice` extra en vez de `audio` en core para Kokoro**: `audio` incluye `openwakeword→tflite-runtime` que es cp311-only y rompe `uv sync` en cp312 (ya documentado en `docs/smoke-test-diary.md:707`). `voice` es el extra server-mode (sin wakeword/speaker) e incluye `kokoro-onnx` + `sherpa` y sí instala en cp312. `piper-tts` viene en ambos extras pero Kokoro es primario (Piper queda fallback). Mantener `audio` para dev con wakeword solo en cp311.
2. **Modelos en `data/` gitignored (D10) tamaños**: Parakeet 643M + tar 465M (se podría borrar tar para ahorrar 465M pero se deja por si reinstall), Kokoro 337M, VAD 2M, Turn 8M — total ~1.45G con tar. En M4 24GB cabe cómodo (7B Q4 + embedder + Parakeet INT8 + Kokoro CPU sin swap VRAM). No se sube nada al repo.
3. **ST-26 desbloqueado sin mic físico**: con Parakeet+Kokoro+VAD+turn todos `is_available True` y el loopback Kokoro→Parakeet exacto, el requisito técnico de ST-26 (TUI con voz end-to-end) está cubierto; falta solo smoke con mic real ("hola" por voz en TUI/host) que el dueño puede hacer en 2 min. No bloquea ST-25 (browser) que ya puede correr con voz lista.

## What is NOT done (carry-over)
- **ST-26 smoke con mic real (gate humano, 2 min):** abrir `cd apps/tui && uv run jarvis-tui` (o `jarvis-host` en host-client) y decir "hello" / "hola" — debe transcribir via Parakeet (TIMING stt ~0.07-0.3s) y responder con voz `bm_daniel` (Kokoro). Si no hay mic (`sounddevice` lista 3 devices: `Micrófono de zapallo`, `MacBook Pro`, `Bocinas`), seleccionar `JARVIS_MIC_DEVICE` por substring (ej. `Micrófono de MacBook Pro`). Validar `TIMING e2e speech_end→transcript→first_token→first_audio` (ver `docs/smoke-test-diary.md:692` ST-18/19).
- **ST-25 BrowserOS en Mac (Next #1 ahora):** descargar `BrowserOS.dmg` arm64 v0.46, mover a `/Applications/BrowserOS.app` (ya soportado por `_BIN_CANDIDATES` + `_resolve_bundle`), activar MCP en `chrome://browseros/mcp`, y smoke "muéstrame el correo" con screenshot a PWA. La voz ya no es blocker.
- **VAD/turn tuning live:** Silero y Smart Turn están en defaults (`JARVIS_VAD_SPEECH_THRESHOLD=0.5`, `JARVIS_TURN_THRESHOLD=0.5`, `JARVIS_TURN_MIN_AUDIO=1.5`). Si corta suave o no cierra, ajustar via env y probar `TIMING` + `TURN p=...` logs (ver `known-issues.md:219` guard).
- **Limpieza opcional:** borrar `data/stt_models/*.tar.bz2` (465M) tras validar, si se necesita espacio.

## How to retake
1. **SMOKE ST-26 con mic:**
   ```bash
   cd apps/tui && uv run jarvis-tui
   # o: cd apps/host-client && uv run jarvis-host --verbose
   # hablar: "hello Jarvis" (en) / "hola Jarvis" (es, si pones JARVIS_STT_LANGUAGE=es)
   # verificar: transcript en `TIMING stt=...`, respuesta con voz bm_daniel, latencia e2e
   ```
2. **ST-25 BrowserOS:**
   ```bash
   # descargar BrowserOS.dmg arm64 v0.46, mover a /Applications
   open /Applications/BrowserOS.app  # verificar
   curl -s http://127.0.0.1:9000 | head  # MCP up
   jarvis-tui  # "muéstrame el correo"
   ```
3. **Si ST-26 con mic falla (no transcribe / corta):** revisar `.env` (`JARVIS_STT_BACKEND`, `JARVIS_MIC_DEVICE`), `~/Library/Logs/jarvis-core.err.log`, y `TIMING`/`TURN p=` logs en TUI (`/tmp/jarvis-tui.log` si se loggea).
4. **Router v2 (5.0):** tras ST-25, ver `docs/roadmap.md:749`.

## Risks / surprises
- **Parakeet descarga lenta (465M, 2 etapas con stall 49M):** GitHub throttling a ~300k-1M/s en tramos, necesitó resume `-C -` y 108s total. Kokoro similar stall. Modelos grandes modelan tiempo de setup en Mac nueva — documentar en `PROGRESS.md` artifacts.
- **`uv sync --extra audio` falla en cp312 por `openwakeword→tflite-runtime`**: no se usa para voz server-mode; usar `voice` extra (ya en `tui` main, `core` voice). Si algún día se quiere wakeword en Mac, hay que pin `openwakeword` cp311 o usar `onnx` backend alternativo.
- **`JARVIS_STT_BACKEND` ahora `parakeet` vía `.env`**: `Settings` lo lee cached (`@lru_cache`), así que cambiar `.env` requiere reiniciar el proceso (launchd). Ya reiniciado (pid 94213). `get_settings().stt_backend` muestra `parakeet` correcto; `stt_device` sigue `cuda` (default para whisper, no usado por parakeet que usa `parakeet_provider=cpu`).
- **Kokoro `is_available` es property, no método** (`kokoro_engine.py:121`): `eng.is_available` no `eng.is_available()` — el primer smoke falló con `TypeError: 'bool' object is not callable` hasta leer el source.
- **Parakeet resampler 24000→16000**: los wavs de Kokoro son 24kHz, Parakeet los resamplea a 16kHz (log `Creating a resampler`), funciona pero añade ~0.05s. No es cuello (vs TTFT LLM 1.3-5s).
- **TUI pilot hang preexistente** (`test_confirm_gate`/`test_app_smoke` PASSED pero no terminan) sigue igual — no tocado en esta sesión, ver handoff `2026-08-22-io-mac.md` Risks.

## Tests / validation status
- Unit: **core 879 passed, 7 skipped** (incluye `test_stt_parakeet_integration.py` 2 passed que antes skip, `test_kokoro_tts.py` 8, `test_stt_parakeet.py` 16); **host-client 167 passed** (vad 9 + turn 6 + audio_capture 18 + resto 134); tui subset 49 passed (pilot hang no regresión).
- Integration: Parakeet `en.wav`→"Ask not..." (en) y `es.wav`→"No preguntes..." (es) exactos; Kokoro `bm_daniel` 88k/en y `em_alex` 62k/es WAVs válidos; loopback Kokoro→Parakeet "Hello, this is Jarvis..." exacto; Silero silence p=0.012, Turn load ok.
- Manual smoke: no mic real aún — ST-26 sintético (TTS→STT) pasa; ST-26 con mic pendiente del dueño (2 min). `curl /healthz` 200 tras 3 restarts (pids 19693→799→830→94213).
- Lint/type: no se tocaron archivos `.py` en esta sesión (solo `uv sync` + modelos + `.env`), así que `ruff`/`mypy` siguen limpios del handoff previo.

## Smoke tests pendientes (gate para avanzar)
- ST-26 — TUI/host con mic real en Mac (⬜ smoke 2 min — técnicamente desbloqueado, modelos validados; falta decir "hello" y ver transcript+voz).
- ST-25 — BrowserOS abre Gmail y lee correo por voz en Mac (⬜ pending — requiere .dmg + MCP, ver How to retake #2).
- ST-10 — Ambient con BlackHole loopback (⬜ optional — requiere `brew install blackhole-2ch` + Multi-Output).

## Token / time budget used
~1.2h. `uv sync` voice (3 venvs) + 4 descargas (465M Parakeet + 310M Kokoro + 27M voices + 2M VAD + 8M turn, con resumes) + 5 validaciones (integration 2, kokoro 2, vad/turn, STT factory, loopback) + `.env` + launchd restart + PROGRESS/handoff. Dentro de límite M (<2h).
