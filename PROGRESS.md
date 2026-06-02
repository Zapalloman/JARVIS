# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap completo en `docs/roadmap.md`.

## Current phase / status
**Phase 3g.2 completa. Pendiente: merge a main + verificación en vivo.**

Branch activo: `feat/3g2-supervised-browser` (pusheado a origin). Árbol limpio.

## Done (esta sesión — 2026-06-02)

- **Rama main limpia:** branch `feat/3g1-modality` borrada local y remoto. `main` = `origin/main` en `196f544`.
- **Phase 3g.2 — Browser supervisado real:**
  - `session.py` — modo supervisado: `set_supervised()`, `is_session_supervised()`, `_USER_DATA_DIR`,
    `launch_persistent_context(headless=False)` para sesión persistente (fix **KI-07**).
    `close_session()` maneja ambos modos (browser.close vs context.close).
  - `open.py`, `click.py`, `fill.py` — narración vía `_log.info` + callback `ctx.extras["narrate"]`.
  - `orchestrator.py` — `_prepare_supervised_session()` cableado antes del tool loop cuando
    `modality==supervised_browser`. Selección de modalidad movida antes del tool loop en
    `process_text` y `begin_stream`.
  - `config/router.yaml` — `supervised_browser_enabled: true` ✅
  - Tests: 10 nuevos en `test_supervised.py`. **633 passed, 4 skipped.** Pre-commit limpio.
  - Commit: `5252cf2`. Branch `feat/3g2-supervised-browser` en origin.

## Done (sesión anterior — 3g.1)

- `modality.py` — `select_modality()` función pura + `ModalityDecision` + `Modality` literal.
- Config `router.yaml` — bloque `modality:`.
- `orchestrator.py` — `_select_and_log_modality()`, campo `modality` en respuestas.
- Tests: 623 passed. Commit: `6577c9f`.

## In progress / next step

**Verificación en vivo de 3g.2:**
1. Arrancar TUI: `cd apps/tui && uv run jarvis-tui`
2. Decir "abre mi navegador y entra a Gmail" (cue explícita → modality=supervised_browser)
3. Verificar que se abre Chromium headed en `data/browser-profile/` y que el log dice
   `[browser] Abriendo https://gmail.com en el navegador…`
4. Confirmar que el login persiste en la siguiente sesión (KI-07 fix).
5. Si todo ok → merge `feat/3g2-supervised-browser` → `main` + push.

**Próxima fase mayor: Phase 3h o lo que el usuario decida.**

## Key decisions

- `supervised` mode es sticky: una vez activo, la sesión queda headed hasta que se cierra.
- Narración via `_log.info` (TUI log panel) + callback opcional `ctx.extras["narrate"]` (para futuro widget de pasos).
- `_prepare_supervised_session` cierra sesión headless existente antes de relanzar supervisada.
- Modality selection movida ANTES del tool loop (cambia de 3g.1 donde era al final).

## Artifacts & paths

| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | supervised mode + KI-07 fix |
| `apps/core/src/jarvis_core/orchestrator.py` | _prepare_supervised_session() + modality moved |
| `apps/core/src/jarvis_core/tools/builtins/browser/open.py` | narration |
| `apps/core/src/jarvis_core/tools/builtins/browser/click.py` | narration |
| `apps/core/src/jarvis_core/tools/builtins/browser/fill.py` | narration |
| `config/router.yaml` | supervised_browser_enabled: true |
| `apps/core/tests/browser/test_supervised.py` | 10 tests de modo supervisado |

## Open questions / blockers

- Verificar en vivo que Playwright abre ventana headed (necesita display / Xvfb en headless).
- Decidir merge a main antes o después de la verificación en vivo.

## How to resume

```bash
cd /home/javier/coding/jarvis
git switch feat/3g2-supervised-browser
# Verificar en vivo: arrancar TUI y pedir "abre mi navegador y entra a Gmail"
make test   # debe dar 633 passed
```

---
Last updated: 2026-06-02
