# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap completo en `docs/roadmap.md`.

## Current phase / status
**Phase 3g.1 completa. Pendiente: 3g.2 (browser supervisado real).**

Branch activo: `feat/3g1-modality` (pusheado a origin). Árbol limpio.

## Done (esta sesión — 2026-05-31)

- **Lint limpio:** C420 en `tests/test_tool_loop.py` corregido (auto-fix ruff). ASYNC240 en
  `coding_agent/backends.py` y `tool.py` documentados como pre-existentes (ruff 0.7.4 en
  pre-commit no los produce; ruff 0.15.x local sí). Pre-commit pasa. Commit: `69bc431`.

- **Push reconciliado:** `main` local (10+ commits por detrás de origin) fusionado con origin/main
  (3 commits cosméticos de Zapalloman/README). `git push origin main` ✅. Feature branch
  rebased sobre nuevo main y force-pushed: `feat/3g1-modality` en origin = `69bc431` ✅.

- **`owner_email` verificado en vivo:** El usuario confirmó que enviar correo funciona (4/5 veces;
  a veces el modelo pide confirmación redundante pero ejecuta igual).

## Done (sesión anterior — 3g.1)

- `modality.py` — `select_modality()` función pura + `ModalityDecision` + `Modality` literal
  (`fast_api` / `supervised_browser` / `web`). Logging-only por ahora.
- Config `router.yaml` — bloque `modality:` con `supervised_browser_enabled: false`.
- `orchestrator.py` — `_select_and_log_modality()`, campo `modality` en respuestas.
- Tests: 623 passed, 4 skipped. Commit: `6577c9f`.

## In progress / next step

**Phase 3g.2 — Browser supervisado real** (próxima sesión):

1. Buscar repo "openclaw" en GitHub — referencia del usuario para supervisión visible con Playwright.
2. Implementar actor `supervised_browser`:
   - `headless=False` + `launch_persistent_context(user_data_dir="data/browser-profile/")`
     (fix KI-07: sesión persistente, no login cada vez).
   - Narración de pasos al TUI mientras navega.
   - Confirmación con estado visible antes de acciones destructivas.
3. Flip `supervised_browser_enabled: true` en `config/router.yaml`.
4. Tests de integración básicos (mock del browser o headed en CI-skip).

**Pendiente de decisión del usuario:**
- ¿Merge `feat/3g1-modality` → `main` ahora, o esperar a que 3g.2 también esté lista?

## Key decisions

- Modality es módulo aparte (`modality.py`), ortogonal al routing por dificultad (no es un campo del clasificador).
- 3g.1 logging-only; actor real de browser en 3g.2.
- Slicing 3g.1/3g.2 aprobado por el usuario.
- ASYNC240 ignorado como falso positivo en codebase asyncio-only (no trio/anyio).

## Artifacts & paths

| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/router/modality.py` | select_modality() + tipos |
| `apps/core/config/router.yaml` | bloque modality (supervised_browser_enabled: false) |
| `apps/core/src/jarvis_core/orchestrator.py` | _select_and_log_modality() cableado |
| `apps/core/tests/router/test_modality.py` | 10 tests de modality |
| `docs/sessions/2026-05-29-phase-3g1-modality.md` | handoff detallado de 3g.1 |

## Open questions / blockers

- Buscar "openclaw" en GitHub (referencia de supervisión visible con Playwright).
- Decidir merge a main antes o después de 3g.2.
- ASYNC240 en `coding_agent/backends.py:46` y `tool.py:122` — pre-existente, no bloquea.

## How to resume

```bash
cd /home/javier/coding/jarvis
git switch feat/3g1-modality   # o main si se mergeó
# Leer este archivo + docs/sessions/2026-05-29-phase-3g1-modality.md
# Buscar "openclaw" GitHub y arrancar 3g.2
make test   # cd apps/core && uv run pytest — debe dar 623 passed
```

---
Last updated: 2026-05-31 03:55
