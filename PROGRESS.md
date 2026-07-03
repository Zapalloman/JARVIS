# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **2.8 — Voice stack v2 (KI-34)**. **Fase C completa (2026-07-02)**: C.1 Silero VAD
(✅ validado live) + C.2 Smart Turn v3 (shipped + bug doble-sigmoid arreglado, ⏳ re-validar live).
Handoff completo: `docs/sessions/2026-07-02-voice-fase-c-silero-smartturn.md` (= `latest.md`).

## Done (sesión 2026-07-02, hub PC)
- **C.1 Silero VAD endpointing** (`ef3bd97`) — corte por probabilidad de habla, fallback RMS.
  ✅ validado live junto con KI-33 (audio suena) y KI-35 (respuesta breve browser).
- **C.2 Smart Turn v3** (`bb2de10`) — probe de prosodia a 0.24 s de pausa; cierra a ~0.32 s o espera
  el fallback 0.8 s. **Bug live cazado y arreglado** (`0b092b4`): doble sigmoid → cortaba en toda
  pausa; verificado bit-exacto vs referencia pipecat.
- **KI-37** (`8a92aae`) — crash `free(): invalid pointer` en barge-in (race del stream global de
  sounddevice, confirmado por coredump) → OutputStream por reproducción + abort ≤50 ms.
- **KI-38** (`9f164d2`+`0b092b4`) — MarkupError por salida del modelo → texto no confiable via
  `Content()`, nunca parseado (el escape de rich Y el de textual fallan — lección aprendida).
- **Roadmap sincronizado** (`da1ff1a`) — BrowserOS>Playwright, 3g ✅, sección 2.8 nueva, Router v2.

## Next — PRIORITARIO (reporte de Javier al cerrar, 2026-07-02)
1. **Pruebas live 5 min** (Javier): pausas al hablar (re-valida C.2 fix), interrumpir a Jarvis
   (KI-37), mirar `TURN p=` en `/tmp/jarvis-tui.log`.
2. **KI-39 (NUEVO, Alta): STT traduce EN→ES a veces / entiende mal ~1/6 sesiones.** Plan en
   `docs/known-issues.md`: prompt monolingüe en `groq_engine.py` cuando `language` forzado +
   WARN si `transcription.language` ≠ forzado + A/B con `JARVIS_GROQ_STT_PROMPT=` vacío.
3. **KI-30: lookup realtime lento** (Bitcoin: 8 s → 59 s el mismo query, varianza de opencode).
   Candidatos: timeout+reintento, modelo Go más rápido para el wrapper, progreso al TUI.
4. **Después (2.8):** Fase B — STT local Parakeet (sherpa-onnx INT8; mata KI-39-B y la nube de
   Groq) → Fase D streaming. Backlog: Router v2 (5.0), KI-36 (eco), KI-38 capa-modelo (observar).

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/host-client/src/jarvis_host/vad.py` | SileroVAD (endpointing C.1) |
| `apps/host-client/src/jarvis_host/turn.py` | SmartTurnDetector (C.2; output = prob directa, NO sigmoid) |
| `apps/host-client/src/jarvis_host/_whisper_features.py` | log-mel numpy vendoreado (BSD-2) |
| `apps/host-client/src/jarvis_host/player.py` | OutputStream por play + abort (KI-37) |
| `apps/tui/src/jarvis_tui/widgets/{conversation,log_drawer}.py` | render via Content (KI-38) |
| `data/{vad_models,turn_models}/` | modelos ONNX gitignored (URLs en `.env.example`) |
| `docs/known-issues.md` | KI-39 plan de ataque; estados al día |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
cd apps/host-client && uv run pytest -q   # 150 ✅ ; apps/tui: 103 ✅ ; core: 697 ✅
# Dispositivo nuevo: sección "Setup" del handoff (2 modelos ONNX nuevos + los de 06-30).
# Prioridad próxima sesión: KI-39 (STT traduce EN→ES) → KI-30 (realtime lento) → Fase B.
```

---
Last updated: 2026-07-02 22:15 (cierre sesión Fase C voz + fixes live)
