# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **2.8 — Voice stack v2 (KI-34)**. **Sesión 2026-07-03 (3ª) CERRADA:**
Fase D #1 (prefetch gateway) shipped + Fase C.2 re-validada live → guard
`turn_min_audio` (frena falsos positivos del Smart Turn en audio corto, el
dolor #1 de Javier: "corta al hablar"). **Fase D streaming descartada por
datos live** (cuello = 100% TTFT del gateway de Go, fuera de nuestro control;
STT/TTS ya son ~0.3s). **Fase 2.8 sustancialmente completa.** Siguiente en el
roadmap: Phase 4 (Ecosystem) o Phase 5.0 (Router v2). Handoff completo:
`docs/sessions/2026-07-03-voice-fase-d-prefetch-smartturn-guard.md` (= `latest.md`).

## Done (sesión 2026-07-03, 3ª — Fase D #1 + Smart Turn guard)
- **Rama `voice-fase-d-streaming` (3 commits)** creada para no tocar main hasta
  validar; mergeada a main al cierre.
- **`73e19b9` — Fase D parcial** (diff que quedó de otra sesión sin créditos):
  ack hablado en tool-loop (`_action_ack`), streaming token-a-token del
  reformat en path realtime, `TIMING stream setup` (separa nuestro overhead
  del TTFT del provider). Test arreglado + `TestActionAck` (4 tests).
- **`beab788` — Fase D #1: prefetch del gateway LLM al arrancar.**
  `prewarm()` calienta `health()` (= `models.list`, sin tokens) de los
  providers más usados (chat + tools) para que el 1er turno no pague
  handshake/cold-start. `Router.prefetch_targets()` (del matrix, sin
  hardcodear). Best-effort (no crashea si gateway caído). Paralelo al KI-31
  build. Kill switch `JARVIS_PREFETCH_PROVIDERS=0` + `JARVIS_PREFETCH_TIMEOUT`.
  9 tests.
- **`9e3c557` — fix Smart Turn (Fase C.2)** que la validación live de Fase D
  expuso: el modelo da P=0.9+ en audio corto (0.5-1.0s) → cortaba speech.
  Guard `turn_min_audio` (1.5s default, `JARVIS_TURN_MIN_AUDIO`): si audio <
  min, NO cierra temprano aunque P≥umbral; espera el fallback. La señal
  discriminativa es la **duración del audio**, no la probabilidad (subir
  umbral no mata los 0.95-0.98). 3 tests.
- **Validación live (Javier):** prefetch ✅ (logs: `prefetch opencode-fast ok
  2.39s`). Guard ✅ — logs post-fix: `audio 1.20s < min 1.50s, waiting for
  fallback silence` (y 0.48s, 0.56s, 0.72s, 0.80s, 1.28s, 1.44s) → ya no
  corta en audio corto. Javier: "a veces corta porque le hablo muy bajo" —
  voz suave → VAD cierra antes → audio corto → Smart Turn daba P alta. El
  guard frena exactamente ese caso.
- **Datos live (descartan Fase D streaming):** `TIMING stream setup`
  context+classify = ~0.05s (irrelevante). `transcript→first_token` = 1.3-5.9s
  = 100% TTFT del gateway de Go. STT 0.07-0.3s, TTS first-audio 0.23-0.75s.
  STT/TTS streaming no atacan el cuello.
- Tests: core **756** (+9) · host **164** (+3) · tui **111** — verdes.

## Next (por orden)
1. **Fase 2.8 sustancialmente completa.** Elegir siguiente fase con Javier:
   - **Phase 4 — Ecosystem (multi-device):** server mode + tunnel, mobile PWA,
     Raspberry Pi node, USB-extender. Es la "siguiente" del roadmap.
   - **Phase 5.0 — Router v2:** clasificador semántico general (mata KI-28
     frases naturales + parches keyword), execution tiers en paths de CLI.
   - Backlog: KI-36 (eco acústico), KI-38 (capa-modelo), wake-word real,
     fast-path familias nuevas (deportes/noticias), borrar rama remota
     `hub-2026-07-03`, housekeeping sudo (`pacman -Sc`, `journalctl vacuum`).
2. **Re-validación C.2 (baja prioridad):** confirmar que el guard no hace
   lentos los turnos largos con pausas reales. `grep "audio.*<.*min"` en log.
3. **Fase D streaming:** descartada por datos. NO re-intentar sin datos nuevos
   (si el gateway de Go mejora su TTFT, re-evaluar con el probe ya
   instrumentado).

## Next (por orden)
1. **Fase 2.8 sustancialmente completa.** Elegir siguiente fase con Javier:
   - **Phase 4 — Ecosystem (multi-device):** server mode + tunnel, mobile PWA,
     Raspberry Pi node, USB-extender. Es la "siguiente" del roadmap.
   - **Phase 5.0 — Router v2:** clasificador semántico general (mata KI-28
     frases naturales + parches keyword), execution tiers en paths de CLI.
   - Backlog: KI-36 (eco acústico), KI-38 (capa-modelo), wake-word real,
     fast-path familias nuevas (deportes/noticias), borrar rama remota
     `hub-2026-07-03`, housekeeping sudo (`pacman -Sc`, `journalctl vacuum`).
2. **Re-validación C.2 (baja prioridad):** confirmar que el guard no hace
   lentos los turnos largos con pausas reales. `grep "audio.*<.*min"` en log.
3. **Fase D streaming:** descartada por datos. NO re-intentar sin datos nuevos
   (si el gateway de Go mejora su TTFT, re-evaluar con el probe ya
   instrumentado).

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/orchestrator.py` | `_action_ack`, `_query_lang`, `TIMING stream setup`, `_prefetch_providers` (Fase D) |
| `apps/core/src/jarvis_core/router/router.py` | `prefetch_targets()` (Fase D #1) |
| `apps/host-client/src/jarvis_host/loop.py` | guard `turn_min_audio` en `_capture_utterance` |
| `apps/host-client/src/jarvis_host/config.py` | `JARVIS_TURN_MIN_AUDIO`, `JARVIS_PREFETCH_*` |
| `apps/core/src/jarvis_core/tools/realtime_fast.py` | fast-path CoinGecko/Open-Meteo (KI-30) |
| `apps/core/src/jarvis_core/stt/parakeet.py` | STT local en producción (Fase B) |
| `docs/known-issues.md` | KI-39 ✅ · KI-30 ✅ · KI-34 Fase C.2 ✅ (guard) · Fase D descartada |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
# Tests: core 756 ✅ · host 164 ✅ · tui 111 ✅
grep -E "TIMING (stream setup|prefetch|e2e)|audio.*<.*min" /tmp/jarvis-tui.log  # datos live
# Siguiente: elegir Phase 4 (Ecosystem) o Phase 5.0 (Router v2) con Javier.
```

---
Last updated: 2026-07-03 (cierre 3ª sesión: Fase D #1 prefetch + Smart Turn guard, ambos validados live; Fase D streaming descartada por datos).
