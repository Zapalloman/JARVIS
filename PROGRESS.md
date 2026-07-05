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

**4.2.2 shipped misma sesión** (feedback en vivo): pill Auto/ES/EN que
fija STT + voz + idioma de respuesta (le gana a todos los espejos de
idioma: regla de hora KI-39, acks, inyección realtime — validado e2e en
ambos sentidos), PTT redondo grande centrado (fuera del gesto iOS).
KI-40/KI-41 registrados; 4.2.3 (screenshots browser→PWA) en roadmap.

## Next (por orden)
1. **Re-test desde el iPhone**: voz EN/ES con y sin pin, PTT nuevo,
   multi-oración, indicador de tools, prompt de mic al abrir.
   (~~Keyring~~ ✅ 2026-07-05: Javier corrió el script y "abre mi email"
   funcionó desde el móvil — 15-20s el primer turno (~10s = cold start
   de BrowserOS con APPIMAGE_EXTRACT_AND_RUN), follow-up casi instantáneo.)
2. Decidir siguiente fase: **5.0 Router v2** (KI-28) vs **4.2.3
   screenshots**. (4.3 Raspberry → FUTURE, Javier no tiene hardware.)
3. **Smoke test + alcance de las tools de OS (3a) — nunca probadas live**
   (detectado por Javier 2026-07-05): `file_read`, `file_write`,
   `app_launch` (+ `code_run`). Sesión corta: discutir alcance primero
   (rutas permitidas, apps lanzables, gates de confirmación) y luego
   probarlas por voz/PWA según el protocolo de testing (Claude automatiza,
   Javier hace las reales supervisado).
4. Pendientes chicos: **4.2.4 icono del mic** (SVG minimalista/tech en vez
   del emoji 🎙, detalle en roadmap); cold start de BrowserOS (pre-extraer
   AppImage / prewarm al arrancar el servicio).
5. Backlog: cancel de turno por WS, KI-36 (eco), KI-41 (bind al boot),
   wake-word cp312, borrar rama remota `hub-2026-07-03`.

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
Last updated: 2026-07-05 15:35 (4.2.1 + 4.2.2 shipped y validados e2e; pendientes de Javier: keyring + re-test iPhone).
