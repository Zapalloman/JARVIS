# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Fase **"Browser sólido"** sobre backend BrowserOS-MCP (migrado, commit `0e705d8`).
Sesión 2026-06-11: limpieza + KI-25. **Tareas 1-2 hechas (sin commitear al iniciar el write); tareas 3-4 pendientes.**

## Done (sesión 2026-06-11)
1. **Limpieza playwright/CDP** ✅ — quitada dep `playwright` de `apps/core/pyproject.toml`
   (deps + override mypy), venvs core y tui resynced (playwright desinstalado),
   `.env.example` sin vars CDP obsoletas, docstrings actualizados a BrowserOS en
   `router/modality.py`, `browser/close.py`, `app_launch.py`. Tests: core 647 passed, tui 98 passed.
   (Nota: 2 errores ASYNC240 de ruff en `coding_agent/` son PREEXISTENTES, ruff venv más nuevo
   que el pinned v0.7.4 del pre-commit — no bloquean.)
2. **Reuso de pestaña en browser_open** ✅ — `session.find_page_for_url(url)` parsea
   `list_pages` y matchea por host (www-stripped); `open.py` sin sesión activa reusa la
   pestaña existente (navigate_page) en vez de abrir una nueva. 4 tests nuevos (44 passed
   en tests/browser). Ruff/mypy limpios.

## Next steps (KI-25 — latencia ~15s)
3. **Filtrar snapshot** (in progress, solo investigación hecha):
   - Formato REAL confirmado en código fuente BrowserOS
     (`packages/browseros-agent/apps/server/src/tools/legacy/browser/snapshot.ts`):
     `take_snapshot` devuelve **árbol de accesibilidad indentado**; solo los elementos
     accionables llevan `[id]`. SIN opciones de filtrado server-side.
   - `get_page_content` SÍ tiene opciones útiles: `viewportOnly`, `includeLinks`, `selector`.
   - Plan: filtro client-side en `snapshot.py` — conservar líneas con `[id]` (+ headings
     para orientación), descartar líneas estructurales; fallback al head crudo si el filtro
     deja casi nada. Validar contra snapshot real (BrowserOS no estaba corriendo —
     pedir a Javier que lo arranque y correr `scripts/eval_browseros_mcp.py --snapshot`).
   - Idea complementaria (formato-agnóstica, gran ganancia): **podar snapshots viejos del
     historial** en el tool-loop del orchestrator (ids obsoletos = inútiles, pero se
     re-envían cada round).
4. **Menos rounds**: que `browser_open`/`browser_click` devuelvan snapshot fresco inline
   (5 rounds → ~3). Interactúa con (3): hace más valiosa la poda de snapshots viejos.
   Re-medir con `scripts/eval_browseros_mcp.py` (necesita BrowserOS corriendo + MOONSHOT_API_KEY).

## Key decisions (de esta sesión)
- Reuso de pestaña: matchea por **host**, y navega la pestaña reusada (semántica de
  browser_open se mantiene); fallback a new_page.
- ASYNC240 en coding_agent: no tocar ahora (preexistente, fuera de scope).

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | `find_page_for_url` + `_host` nuevos |
| `apps/core/src/jarvis_core/tools/builtins/browser/open.py` | reuso de pestaña sin sesión |
| `apps/core/src/jarvis_core/tools/builtins/browser/snapshot.py` | `_MAX_CHARS=16k` — aquí va el filtro (tarea 3) |
| `apps/core/tests/browser/test_browser.py` | 4 tests nuevos de reuso |
| `docs/sessions/latest.md` | handoff 2026-06-08 (migración BrowserOS) |

## How to resume
```bash
cd /home/javier/coding/jarvis/apps/core && uv run pytest -q   # 647 passed
# Tarea 3: arrancar BrowserOS (~/apps/BrowserOS.AppImage), MCP en chrome://browseros/mcp,
# luego: uv run python scripts/eval_browseros_mcp.py --snapshot  (ver formato real)
# Implementar filtro en snapshot.py + tests; luego tarea 4 (menos rounds); re-medir.
```

---
Last updated: 2026-06-11
