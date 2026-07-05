# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **Phase 4 — Ecosystem**. **4.2 (PWA) cerrada** — chat, voz PTT y
shell validados desde el iPhone (ST-22/23/24 ✅, HTTPS vía Tailscale
Serve). **4.2.1 voice polish shipped 2026-07-05** y validado e2e con
browser real contra el gateway de producción: idioma STT→TTS de punta a
punta (con guess ES/EN de servidor — Parakeet no trae tag), TTS streaming
por oraciones con cola ordenada (destapó y se arregló que kokoro-onnx no
es thread-safe → lock), evento WS `tool_call` + indicador
"Pensando…/Ejecutando <tool>…", onboarding de mic en standalone.
Handoff completo: `docs/sessions/2026-07-05-phase-4.2.1-voice-polish.md` (= `latest.md`).

## Done (sesión 2026-07-05, 7ª — 4.2.1)
- PWA: `lib/voice.ts` (cola de oraciones, idioma, `primeMicPermission`),
  `Chat.tsx` (troceo de tokens, indicador de actividad), `gateway.ts`
  (evento `tool_call`).
- Core: `stt/language.py` (guess ES/EN stopwords) + fallback en
  `parakeet.py`; lock anti-carrera en `tts/kokoro_engine.py`; seam
  `tools/activity.py` + notificación en dispatcher + reenvío WS en
  `gateway/api.py`.
- Tests: core **824 passed** (+14) · ruff/mypy verdes · `tsc` + `next
  build` limpios. Servicio `jarvis-core` redeployado y validado live.

## Next (por orden)
1. **Re-test 4.2.1 desde el iPhone** (Javier, bajo supervisión): voz
   EN/ES, respuesta multi-oración, turno con tools, prompt de mic al abrir.
2. **Keyring**: Javier corre `sudo bash scripts/setup-keyring-unlock.sh`.
3. Decidir siguiente fase: **4.3 Raspberry node** vs **5.0 Router v2**
   (KI-28 = dolor #1).
4. Backlog: cancel de turno por WS, KI-36 (eco), wake-word cp312, borrar
   rama remota `hub-2026-07-03`.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/stt/language.py` | guess ES/EN por stopwords (nuevo) |
| `apps/core/src/jarvis_core/tools/activity.py` | seam ContextVar de actividad de tools (nuevo) |
| `apps/core/src/jarvis_core/tts/kokoro_engine.py` | lock de síntesis (kokoro-onnx no thread-safe) |
| `apps/core/src/jarvis_core/gateway/api.py` | protocolo WS + evento `tool_call` |
| `apps/mobile-pwa/lib/voice.ts` | cola de oraciones + idioma + onboarding mic |
| `apps/mobile-pwa/components/Chat.tsx` | troceo por oraciones + indicador actividad |
| `docs/sessions/2026-07-05-phase-4.2.1-voice-polish.md` | handoff completo |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
# Tests: core 824 ✅ · tsc/next build ✅ · servicio jarvis-core redeployado
# Siguiente: re-test iPhone (4.2.1) → decidir 4.3 vs Router v2.
```

---
Last updated: 2026-07-05 14:36 (cierre 7ª sesión: 4.2.1 voice polish shipped + validado e2e).
