# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **2.8 — Voice stack v2 (KI-34)**. Fase C ✅ (2026-07-02). **Sesión 2026-07-03**: fixes
prioritarios sobre el reporte de Javier — KI-39 (idioma, 2 causas arregladas), voz muerta por
índices de audio (arreglada + validada), KI-30 instrumentado con TIMING.
Handoff completo: `docs/sessions/2026-07-03-ki39-audio-devices-ki30.md` (= `latest.md`).

## Done (sesión 2026-07-03, hub PC)
- **KI-39 causa STT** (`e821de8`) — prompt de sesgo monolingüe cuando `language` forzado (el
  bilingüe empujaba a Whisper a traducir EN→ES); `verbose_json` **activa el gate anti-alucinación
  que era no-op con Groq desde siempre** + WARN de mismatch de idioma.
- **KI-39 causa realtime** (`6090ff6`, cazada live) — opencode contestaba en español por el
  user-context (Santiago, Chile); directiva + injections ahora anclan idioma al de la pregunta.
- **Voz muerta / F5 silencioso** (`004d806`+`cdd4a64`) — índices ALSA drifteados (3ª vez):
  devices por **nombre** (`pipewire` en `.env`) + crash del loop visible en la conversación.
  ✅ validado live.
- **KI-30 instrumentado** (`4ef6c74`) — `TIMING opencode=…s outcome=…` + split lookup/reformat +
  `JARVIS_OPENCODE_MODEL`/`JARVIS_OPENCODE_DEADLINE`. 1er dato: lookup=20.8 s, reformat=2.4 s.

## Next (por orden)
0. **⚠️ RECONCILIAR RAMAS (bloqueante, antes de todo):** el `main` remoto tiene una línea
   paralela (2026-07-01/02, ¿notebook?) con su propia Fase C + **Fase B Parakeet ya hecha** +
   probe e2e + deregistro de Google tools. La línea del hub (esta, validada live) está en la
   rama remota **`hub-2026-07-03`**. Decidir con Javier qué implementación gana por archivo y
   fusionar. Detalle en el banner del handoff `2026-07-03-ki39-audio-devices-ki30.md`.
1. **KI-30 — LATENCIA DE LOOKUPS REALTIME (prioridad #1, pedido explícito de Javier
   2026-07-03)**: "buscar información (ej. Bitcoin) se demora demasiado; no es cómodo estar
   esperando tanto por algo tan simple". Dato de hoy: 23 s total (lookup opencode=20.8 s +
   reformat=2.4 s) para un precio. Atacar en la próxima sesión con los TIMING acumulados:
   pinear modelo rápido (`JARVIS_OPENCODE_MODEL`), timeout corto + reintento, feedback de
   progreso al TUI/voz ("déjame verificarlo…"), o rutas directas API (curl a CoinGecko/wttr
   sin agente) para los queries comunes.
2. **Validación live KI-39** (Javier, en inglés): Bitcoin en inglés → respuesta en inglés;
   varias sesiones sin traducción. Vigilar WARN `mismatch` y descartes falsos del gate
   ("transcripción descartada" en frases legítimas → recalibrar `transcript_filter.py`).
3. **Re-validar C.2** (pausas pensando en voz alta; `TURN p=… waiting for fallback silence`).
   (El orden 3-4 puede ceder ante el punto 1 si la latencia requiere la sesión entera.)
4. **Fase B — STT local Parakeet** (sherpa-onnx INT8 ES+EN; mata KI-39-B y la nube de Groq):
   presentar diseño con tradeoffs antes de codear. Después Fase D (streaming).
   Backlog: Router v2 (5.0), KI-36 (eco), KI-38 capa-modelo (observar).

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/stt/groq_engine.py` | prompts monolingües + verbose_json (KI-39) |
| `apps/core/src/jarvis_core/tools/cli_agent.py` | TIMING + env-knobs + idioma=query (KI-30/39) |
| `apps/core/src/jarvis_core/orchestrator.py` | split lookup/reformat; injections idioma=query |
| `apps/host-client/src/jarvis_host/config.py` | devices de audio por nombre o índice |
| `apps/tui/src/jarvis_tui/{voice,app}.py` | crash del loop de voz visible en UI |
| `apps/host-client/src/jarvis_host/{vad,turn}.py` | endpointing Fase C (Silero + Smart Turn) |
| `data/{vad_models,turn_models}/` | modelos ONNX gitignored (URLs en `.env.example`) |
| `docs/known-issues.md` | KI-39 (2 causas), KI-30 instrumentado; estados al día |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
# Tests: core 707 ✅ · host 153 ✅ · tui 104 ✅
grep -E "mismatch|TIMING (opencode|realtime)|descartada" /tmp/jarvis-tui.log  # datos live
# Prioridad: validar KI-39 live → KI-30 decidir con TIMING → Fase B (Parakeet, diseño primero).
```

---
Last updated: 2026-07-03 03:25 (cierre sesión KI-39 + audio devices + KI-30 instrumentado)
