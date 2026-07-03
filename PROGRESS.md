# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **2.8 — Voice stack v2 (KI-34)**. **Sesión 2026-07-03 (2ª):** ramas RECONCILIADAS
(hub ganó el stack de voz; Parakeet + probe e2e + dereg Google integrados del notebook) y
**Fase B Parakeet validada en el hub** (smoke ST-20: modelo descargado, integración 2/2,
transcribe 0.18 s). `main` remoto y local vuelven a ser uno.
Handoff completo: `docs/sessions/2026-07-03-reconciliacion-parakeet.md` (= `latest.md`).

## Done (sesión 2026-07-03, 2ª — reconciliación)
- **Merge `origin/main` (notebook) → `main`** (`9650f68`): la Fase C del hub (validada live)
  ganó en vad/turn/loop/config; borrado `turn_detector.py` duplicado y su config/env; del
  notebook entraron Parakeet (core), skip de Gmail, dereg de tools mutantes de Google, docs.
- **Port wiring Parakeet** (`f5a7abf`): host `main.py` + tui `voice.py` con cadena
  parakeet → groq → whisper y prewarm off-hot-path.
- **Port probe e2e** (`ed79625`): `last_speech_end` en el loop del hub + `LatencyProbe` en
  tui + hooks en app.py → línea `TIMING e2e speech_end→…→first_audio`. + review fixes
  (MicCapture con sample_rate/chunk_samples del config; div-by-zero en `_record_seconds`).
- **Smoke ST-20 Parakeet en el hub** ✅: modelo int8 641 MB en
  `data/stt_models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/`, integración 2/2 pasa,
  **load=1.8 s, transcribe=0.18 s** (wav ~5 s), texto perfecto. `sherpa-onnx` instalado en
  venvs core y tui (via `uv pip`, **efímero** — ver pendiente abajo).
- Tests: core **721** · host **161** · tui **111** — todos verdes. Pusheado a `origin/main`.

## Next (por orden)
1. **KI-30 — LATENCIA LOOKUPS REALTIME**: ✅✅ doble fix shipped — (1) ack inmediato
   "Déjame verificarlo, señor." mientras busca; (2) **fast-path API** (`59a2e14`): cripto
   0.2 s (CoinGecko) y clima 1.9 s (Open-Meteo, desambiguado por timezone) vs 7-23 s del
   agente. A/B (12 runs) demostró que pinear modelo NO ayuda (piso ~7 s en todos).
   Falta validación live por voz; el agente sigue cubriendo el resto (deportes, noticias).
2. **STT flipeado a `parakeet` en el `.env` del hub (2026-07-03)** — validar por voz real;
   si algo raro, revertir a `groq` (una línea). Groq queda de fallback automático.
3. **KI-39 CAUSA 3 arreglada (`c29a006`, 2026-07-03 tarde)** tras screenshot de Javier:
   el path de chat no tenía ancla de idioma (persona blanda + fecha solo-ES + momentum del
   historial) → regla dura en CORE_PERSONA + fechas bilingües (persona y get_time).
   **Validar: REINICIAR el TUI** y preguntar en inglés tras varios turnos en español.
   Datos live ya capturados: Parakeet stt=0.07-0.3 s (8-13x realtime) ✅; e2e
   speech_end→first_audio=2.2-7.2 s, dominado por transcript→first_token (TTFT chat
   1.3-5.9 s → ese es el próximo frente de KI-30).
4. ✅ ~~Decisión de deps~~ RESUELTO (`9e291c5`): `sherpa-onnx`+`-core` declarados per-app
   en tui/host (patrón existente) — `uv sync` ya no rompe Parakeet. Nota: el extra `audio`
   de core sigue ininstalable en cp312 (`openwakeword`→`tflite-runtime` cp311-only) →
   **el wake-word siempre degradó a PTT en el hub**; abordar si algún día se quiere
   wake-word real.
5. **Re-validar C.2** (pausas; `TURN p=… waiting`) y **Fase D — streaming**.
   Backlog: Router v2 (5.0), KI-36 (eco), KI-38 capa-modelo (observar).
6. ✅ ~~Disco al 98 %~~ LIMPIADO (2026-07-03): cachés uv/pip/npm/spotify/yay → **89 %,
   23 GB libres**. Pendiente de Javier (sudo): `sudo pacman -Sc` (5.9 GB) y
   `sudo journalctl --vacuum-size=200M`.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/stt/parakeet.py` | ParakeetSTTEngine (Fase B, del notebook) |
| `apps/host-client/src/jarvis_host/{vad,turn}.py` | Fase C del hub (ganadora del merge) |
| `apps/host-client/src/jarvis_host/loop.py` | + `last_speech_end` (ancla probe e2e) |
| `apps/tui/src/jarvis_tui/voice.py` | + LatencyProbe + cadena STT parakeet→groq→whisper |
| `apps/tui/src/jarvis_tui/app.py` | + hooks probe; − tools mutantes Google (browser-first) |
| `data/stt_models/…parakeet…int8/` | modelo Parakeet (641 MB, gitignored) |
| `docs/known-issues.md` | KI-34 A+B+C shipped reconciliado |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
# Tests: core 728 ✅ · host 161 ✅ · tui 111 ✅
grep -E "mismatch|TIMING (opencode|realtime|e2e)|descartada" /tmp/jarvis-tui.log  # datos live
# Prioridad: validar Parakeet+ack por voz live → KI-30 con TIMING → C.2 → Fase D.
```

---
Last updated: 2026-07-03 (cierre 2ª sesión: reconciliación + Parakeet smoke en hub)
