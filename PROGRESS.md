# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Fase **"Browser sólido"** sobre backend BrowserOS-MCP (migrado). Sesión 2026-06-17:
poda de snapshots (KI-25) shipped + validada live. **Nuevo dolor #1 del usuario: [[KI-28]]
— no entra al navegador con lenguaje natural.** Commit `a889992` en `main`.

## Done (sesión 2026-06-17)
1. **Poda de snapshots viejos del tool-loop** ✅ (commit `a889992`) — `_prune_stale_snapshots()`
   en `orchestrator.py`, llamado al inicio de cada round: reemplaza cada `browser_snapshot`
   del historial salvo el último por un placeholder corto (ids obsoletos al cambiar de
   página). `browser_extract`/contenido real nunca se toca. **−66% del historial** en el
   caso típico de 3 rounds. 5 tests directos en `test_tool_loop.py`.
2. **Filtro de estructura del snapshot — DESCARTADO y revertido** ✅ — la validación live
   mostró que `take_snapshot` ya devuelve lista plana `[id] role "label"` (sin estructura
   que podar; el árbol indentado es `take_enhanced_snapshot`). El filtro era no-op. Quedó
   `raw_chars` (observabilidad) + comentario del formato real en `snapshot.py`.
3. **Validación live** (BrowserOS real + Moonshot Kimi, arnés `/tmp/live_prune.py`) ✅ —
   tarea pública multi-snapshot: la poda dispara (historial 13.2k vs ~30k), la tarea
   completa correcta. **Hallazgo:** la latencia la dominan los **rounds × ~5s de Kimi**, no
   el historial → la poda ahorra tokens/contexto pero NO es la bala de plata de los ~15s.
4. **Setup BrowserOS:** AppImage necesita FUSE; correr con `--appimage-extract-and-run`.
   MCP en **puerto 9000** (coincide con default de `session.py`; el eval script tenía 9239
   desactualizado). Verificado vivo.

## Next steps (orden de prioridad — definido por feedback de Javier 2026-06-17)
1. **[[KI-28]] — NO ENTRA AL NAVEGADOR con lenguaje natural (Alta, dolor #1).** "Léeme el
   correo" no matchea ningún cue de `router/modality.py` → cae a `fast_api` → API Gmail con
   token expirado ([[KI-24]]) → "no tengo acceso a tu correo". Hay que decir "abre el
   navegador" 3 veces. KI-26/27 arreglaron el tool-set *una vez detectada* la modalidad; el
   agujero es **la detección**. Fix preferido: **fallback API→browser automático** cuando la
   tool de API falla (caso degenerado de la feature API-first→browser de Javier) + detección
   de intención más robusta que la lista de substrings. Ver KI-28 para líneas completas.
2. **KI-25 — menos rounds (Media):** que `browser_open`/`browser_click` devuelvan snapshot
   fresco inline (5→~3 rounds). Es la palanca real de los ~15s (la poda ya está hecha).
3. **KI-24 — regenerar token Gmail (Media):** la API directa falla. Si se hace el fallback
   de KI-28, deja de narrar "no tengo acceso" aunque el token siga roto.

## Key decisions (de esta sesión)
- Poda solo de `browser_snapshot` (no `browser_extract`: ese es contenido que el modelo
  puede necesitar para leer). Placeholder le dice que re-snapshotee.
- Filtro de estructura descartado tras validar el formato real (root-cause-first: la premisa
  del PROGRESS anterior — árbol indentado — era incorrecta para `take_snapshot`).
- **Reordenamiento de prioridad:** que NO entre al navegador (KI-28) es peor que la lentitud
  (KI-25). KI-28 es el primer trabajo de la próxima sesión.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/orchestrator.py` | `_prune_stale_snapshots` + llamada en `_run_tool_loop` |
| `apps/core/src/jarvis_core/tools/builtins/browser/snapshot.py` | `raw_chars` + comentario del formato plano real |
| `apps/core/tests/test_tool_loop.py` | 5 tests de la poda |
| `apps/core/src/jarvis_core/router/modality.py` | `_DEFAULT_BROWSER_CUES` + `select_modality` — **aquí va el fix de KI-28** |
| `/tmp/live_prune.py`, `/tmp/measure_prune.py` | arneses de validación (temporales, no en repo) |

## How to resume
```bash
cd /home/javier/coding/jarvis/apps/core && uv run pytest -q   # 655 passed, 4 skipped
# Próximo trabajo: KI-28 (no entra al navegador). Empezar por router/modality.py +
# el fallback API→browser en el tool-loop del orchestrator. Discutir enfoque con Javier.
# BrowserOS: ~/apps/BrowserOS.AppImage --appimage-extract-and-run ; MCP en :9000.
```

---
Last updated: 2026-06-17
