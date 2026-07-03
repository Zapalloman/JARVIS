# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **2.8 — Voice stack v2 (KI-34)**. **Sesión 2026-07-03 (2ª) CERRADA con validación
live de Javier: "está funcionando como corresponde".** Ramas reconciliadas, **Parakeet
(Fase B) en producción por voz**, KI-39 (idioma, 3 causas) ✅ resuelto, KI-30 lookups ✅
resueltos (fast-path API + ack hablado). Quedan Fase D (streaming) y validación C.2.
Handoff completo: `docs/sessions/2026-07-03-reconciliacion-parakeet.md` (= `latest.md`).

## Done (sesión 2026-07-03, 2ª — reconciliación + KI-30/39 cerrados)
- **Ramas reconciliadas** (`9650f68`): hub ganó el stack de voz; del notebook entraron
  Parakeet, probe e2e, dereg Google. Ports: wiring Parakeet (`f5a7abf`), probe (`ed79625`).
- **Parakeet EN PRODUCCIÓN** (`.env: JARVIS_STT_BACKEND=parakeet`): smoke ST-20 ✅ +
  **validado live por voz**. stt=0.07-0.3 s (8-13x realtime), local, sin nube (D4-limpio).
  Deps durables per-app (`9e291c5`, incl. `sherpa-onnx-core` explícito por el sdist de uv).
- **KI-39 ✅ RESUELTO (3 causas, validado live)**: STT monolingüe+gate (1ª sesión), idioma
  anclado a la query en realtime (`6090ff6`), y causa 3 (`c29a006`): regla dura de idioma en
  CORE_PERSONA + fechas bilingües (persona y get_time) — mató el arrastre ES del historial.
- **KI-30 lookups ✅ RESUELTOS (validado live)**: ack inmediato "Déjame verificarlo, señor."
  (`dbe51e4`) + **fast-path API** (`59a2e14`): cripto 0.2 s (CoinGecko), clima 1.9 s
  (Open-Meteo, geocoding desambiguado por timezone — mató la clase Santiago-de-España).
  A/B (12 runs) probó que pinear modelo NO ayuda (piso del agente ~7 s con cualquiera).
  Kill switch `JARVIS_REALTIME_FASTPATH=0`. El agente sigue para deportes/noticias/etc.
- **Disco**: 98 % → 89 % (23 GB libres; cachés uv/pip/npm/spotify/yay).
- Tests: core **743** · host **161** · tui **111** — verdes. Todo pusheado a `origin/main`.

## Next (por orden)
1. **Fase D — streaming STT→LLM→TTS (última fase de voz 2.8):** presentar diseño con
   tradeoffs ANTES de codear. Dato del probe e2e: el cuello ahora es
   transcript→first_token (TTFT chat 1.3-5.9 s) — streaming del provider + Kokoro
   streaming atacan justo eso.
2. **Validación C.2 pendiente** (pausas pensando en voz alta; buscar
   `TURN p=… waiting for fallback silence` en el log — 2 min de prueba live).
3. **Fast-path: familias nuevas cuando duelan** (deportes/noticias hoy van por agente
   ~7-16 s con ack). Patrón listo en `tools/realtime_fast.py`. Conecta con la visión
   api-first → browser-fallback → auto-upgrade (memoria).
4. Backlog: Router v2 (5.0, KI-28 frases naturales), KI-36 (eco), KI-38 capa-modelo
   (observar), wake-word real (openwakeword no instala en cp312 — hoy es PTT/F5),
   borrar rama remota `hub-2026-07-03` (obsoleta post-merge, Javier confirma).
5. Housekeeping pendiente de Javier (sudo): `sudo pacman -Sc` (5.9 GB) y
   `sudo journalctl --vacuum-size=200M`.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/tools/realtime_fast.py` | fast-path CoinGecko/Open-Meteo (KI-30) |
| `apps/core/src/jarvis_core/stt/parakeet.py` | STT local en producción (Fase B) |
| `apps/core/src/jarvis_core/persona.py` | regla dura de idioma + fechas bilingües (KI-39) |
| `apps/core/src/jarvis_core/orchestrator.py` | ack + fastpath→opencode en paths realtime |
| `apps/host-client/src/jarvis_host/{vad,turn,loop}.py` | Fase C hub + `last_speech_end` |
| `apps/tui/src/jarvis_tui/voice.py` | LatencyProbe + cadena STT parakeet→groq→whisper |
| `data/stt_models/…parakeet…int8/` | modelo Parakeet (641 MB, gitignored) |
| `docs/known-issues.md` | KI-39 ✅ · KI-30 lookups ✅ (queda TTFT chat) |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
# Tests: core 743 ✅ · host 161 ✅ · tui 111 ✅
grep -E "TIMING (fastpath|opencode|realtime|e2e)" /tmp/jarvis-tui.log  # datos live
# Siguiente: Fase D (streaming) — diseño primero. Antes: validar C.2 (2 min live).
```

---
Last updated: 2026-07-03 (cierre: Parakeet live ✅, KI-39 ✅, KI-30 lookups ✅)
