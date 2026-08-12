# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Cierre del carril del navegador por voz (KI-42/43/44/45) previo a la
portabilidad a Mac (roadmap §6.5). **Sesión 2026-08-11 (14ª, Mac; hub apagado)**:
instrumentación de KI-42 shipped (args+resultado por ronda en el tool-loop) y
smoke A/B documentado en el smoke-test-diary (ST-25/ST-26). Handoff:
`docs/sessions/2026-08-11-closeout-ki42-tool-loop-instrumentation.md` (= `latest.md`).

## Done (sesión 2026-08-11, 14ª — close-out KI-42/44/45)
- **Instrumentación KI-42** (`orchestrator.py::_execute_tool_call`): loguea
  `tool-call <name> args=…` y `result=…` (truncado 200 chars) por cada tool call;
  error del dispatch sube a INFO. Si KI-42 reaparece, el journal ya distingue
  click-que-falla vs falta-de-planificación.
- **2 tests** nuevos (`tests/test_tool_loop.py`, con caplog): args+resultado y
  error logueados.
- **Docs:** ST-25/ST-26 en `smoke-test-diary.md` (procedimiento exacto del
  gate), KI-42/KI-45 actualizados en `known-issues.md`, handoff nuevo.

## Next (por orden)
1. **Smoke en vivo ST-25/ST-26 cuando el hub vuelva** (gate del carril browser;
   instrucciones en `docs/smoke-test-diary.md`).
2. **Portabilidad a Mac** (objetivo del dueño, roadmap §6.5): primer paso
   `make install` + `make check` en `apps/core` desde el Mac.
3. **5.0 Router v2** (KI-28, dolor #1) como siguiente fase grande — puro Python
   portable, se puede arrancar en Mac.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/orchestrator.py` | `_execute_tool_call` + `_truncate` (instrumentación KI-42) |
| `apps/core/tests/test_tool_loop.py` | 2 tests caplog de la instrumentación |
| `docs/smoke-test-diary.md` §ST-25/ST-26 | procedimiento del smoke del browser (gate) |
| `docs/sessions/2026-08-11-closeout-ki42-tool-loop-instrumentation.md` | handoff completo |

## How to resume
```bash
cd /Users/javier/JARVIS && cat docs/sessions/latest.md   # handoff completo
# Tests: core <n> · instrumentación KI-42 shipped · smoke ST-25/ST-26 pendiente (hub apagado)
# Siguiente: correr ST-25/26 cuando el hub vuelva → portabilidad a Mac (make install + make check) → 5.0 Router v2.
```

---
Last updated: 2026-08-11 (close-out KI-42/44/45: instrumentación tool-loop + smoke ST-25/26 documentado).
