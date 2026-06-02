# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap completo en `docs/roadmap.md`.

## Current phase / status
**Phase 3g.2 completa y verificada en vivo. Pendiente: merge a main + decisión sobre Phase 3g.3 (CDP).**

Branch activo: `feat/3g2-supervised-browser` (pusheado a origin). Árbol limpio.

## Done (esta sesión — 2026-06-02)

### Phase 3g.2 — Browser supervisado real
- **session.py** — modo supervisado: `launch_persistent_context(headless=False, user_data_dir=data/browser-profile/)` — fix **KI-07**. `set_supervised()` / `is_session_supervised()`. `close_session()` maneja ambos modos.
- **open/click/fill** — narración vía `_log.info` + callback `ctx.extras["narrate"]`. Sensitividad `"safe"` (sin prompts y/n).
- **orchestrator.py** — `_prepare_supervised_session()` antes del tool loop. Modality selection movida antes del tool loop en ambos paths.
- **policy.py** — `tools_primary` activado para `needs_action_tool` (además de `needs_realtime`). Kimi K2.6 ahora maneja TODOS los tool loops.
- **persona.py** — sensitividad oculta del system prompt; guía explícita de browser; principio de confirmación acotado.
- **app_launch.py** — "browser" eliminado (era xdg-open → Firefox).
- **tui/app.py** — browser tools registradas en el dispatcher.
- **Tests** — 633 passed. Pre-commit limpio.

### Bugs corregidos (5 en cascada durante verificación en vivo)
1. `app_launch("browser")` abría Firefox via xdg-open
2. LLM pedía permiso verbal (sensitividad en system prompt)
3. Scout producía phantom text tool calls (policy no usaba Kimi para action turns)
4. Browser tools no registradas en el TUI dispatcher
5. Confirmaciones y/n innecesarias en modo supervisado

### Docs actualizados
- `docs/known-issues.md` — KI-07 resuelto; KI-23 nuevo (Google CDP); checklist 633+ tests.
- `docs/sessions/2026-06-02-phase-3g2-supervised-browser.md` — handoff detallado.

## In progress / next step

**Decisión pendiente del usuario:**
1. ¿Mergear `feat/3g2-supervised-browser` → `main` ahora?
2. ¿Implementar Phase 3g.3 (CDP)? — conectar al Chrome real del usuario para bypass de detección de automatización (banca, gobierno, Gmail visual).

**Phase 3g.3 — CDP (si se aprueba):**
- `session.py`: intentar `chromium.connect_over_cdp("http://localhost:9222")` primero; fallback al lanzamiento propio.
- Usuario arranca Chrome con `--remote-debugging-port=9222` una vez.
- Desbloquea: banca, portales del Estado, Gmail visual, cualquier sitio con login.

## Key decisions
- `tools_primary` cubre `needs_realtime OR needs_action_tool` — Kimi K2.6 para todos los tool loops.
- Browser `sensitivity="safe"` — supervisión visual = consentimiento.
- Sensitividad oculta en system prompt — el dispatcher la maneja, no el LLM.
- CDP es la solución correcta para Google/bancos (no stealth patches).

## Artifacts & paths

| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | Modo supervisado + KI-07 fix |
| `apps/core/src/jarvis_core/orchestrator.py` | `_prepare_supervised_session()` + modality antes del tool loop |
| `apps/core/src/jarvis_core/router/policy.py` | `tools_primary` para action turns |
| `apps/core/src/jarvis_core/persona.py` | Guía de browser + sensitividad oculta |
| `apps/core/src/jarvis_core/tools/builtins/app_launch.py` | "browser" alias eliminado |
| `apps/tui/src/jarvis_tui/app.py` | Browser tools registradas |
| `docs/known-issues.md` | KI-07 resuelto; KI-23 nuevo |
| `docs/sessions/2026-06-02-phase-3g2-supervised-browser.md` | Handoff detallado |

## Open questions / blockers
- **KI-23** — Google bloquea Playwright Chromium (detección de automatización). Fix: CDP (Phase 3g.3), pendiente aprobación.
- ¿Merge `feat/3g2-supervised-browser` → `main` antes o después de 3g.3?

## How to resume

```bash
cd /home/javier/coding/jarvis
git switch feat/3g2-supervised-browser   # o main si se mergeó
# make test → debe dar 633 passed
# Si aprobado: implementar CDP en session.py (ver handoff 2026-06-02)
```

---
Last updated: 2026-06-02 (post Phase 3g.2 + 5 bug fixes en vivo)
