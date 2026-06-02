# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap completo en `docs/roadmap.md`.

## Current phase / status
**Phase 3g.2 completa, mergeada a `main` y verificada en vivo.**
Branch activo: `main` (`b9bf7c1`). Árbol limpio. Listo para Phase 3g.3.

## Done (esta sesión — 2026-06-02)

### Phase 3g.2 — Browser supervisado real (todo en `main`)
- **session.py** — modo supervisado: `launch_persistent_context(headless=False, user_data_dir="data/browser-profile/")` — fix **KI-07**. `set_supervised()` / `is_session_supervised()`. `close_session()` maneja ambos modos.
- **open/click/fill** — narración vía `_log.info` + callback `ctx.extras["narrate"]`. Sensitividad `"safe"` (sin prompts y/n).
- **orchestrator.py** — `_prepare_supervised_session()` antes del tool loop. Modality selection movida antes del tool loop en ambos paths.
- **policy.py** — `tools_primary` activado para `needs_action_tool` (además de `needs_realtime`). Kimi K2.6 maneja TODOS los tool loops.
- **persona.py** — sensitividad oculta del system prompt; guía explícita de browser; principio de confirmación acotado.
- **app_launch.py** — alias "browser" eliminado (era xdg-open → Firefox del sistema).
- **tui/app.py** — BrowserOpen/Click/Fill/Extract/Close registradas en el dispatcher.
- **633 tests passed**, pre-commit limpio.

### Bugs corregidos en cascada durante verificación en vivo
| # | Síntoma | Root cause | Fix |
|---|---|---|---|
| 1 | Abría Firefox | `app_launch("browser")` → xdg-open | Eliminado alias |
| 2 | LLM pedía permiso verbal | Sensitividad visible en system prompt | Oculta + guía directa |
| 3 | Phantom text tool calls | Scout/Llama en action turns | tools_primary → Kimi K2.6 |
| 4 | "No dispongo de la herramienta" | Browser tools no registradas en TUI | Registradas |
| 5 | Prompt y/n en cada acción | sensitivity="confirm" en browser | Cambiado a "safe" |

### Verificado en vivo
- Chromium headed abre ✅ — navega a Gmail ✅ — perfil persiste ✅ — sin confirmaciones ✅
- **KI-23 ABIERTO:** Google bloquea Playwright Chromium (detecta automatización). Fix: CDP.

## In progress / next step

**Phase 3g.3 — CDP** (pendiente aprobación del usuario):
Conectar Playwright al Chrome/Firefox real del usuario (puerto 9222) en vez de lanzar Chromium propio. Bypass de detección de automatización. Desbloquea: banca, portales del Estado, Gmail visual.

Archivo a tocar: `apps/core/src/jarvis_core/tools/builtins/browser/session.py`
Diseño:
```python
# En _launch() modo supervisado:
try:
    browser = await pw.chromium.connect_over_cdp("http://localhost:9222")
    # usar sesión existente con cookies reales
except:
    # fallback: launch_persistent_context (comportamiento actual)
```
Usuario debe tener Chrome corriendo con: `google-chrome-stable --remote-debugging-port=9222`

## Key decisions
- `tools_primary` cubre `needs_realtime OR needs_action_tool` — Kimi K2.6 para todos los tool loops.
- Browser `sensitivity="safe"` — supervisión visual = consentimiento.
- Sensitividad oculta en system prompt — dispatcher la maneja, LLM no necesita saberla.
- "browser" eliminado de app_launch — nunca readd.
- CDP es la solución correcta para Google/bancos (no stealth patches).

## Artifacts & paths

| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | Modo supervisado + KI-07 fix |
| `apps/core/src/jarvis_core/orchestrator.py` | `_prepare_supervised_session()` + tools_primary para action turns |
| `apps/core/src/jarvis_core/router/policy.py` | `tools_primary` para action turns |
| `apps/core/src/jarvis_core/persona.py` | Guía de browser + sensitividad oculta |
| `apps/tui/src/jarvis_tui/app.py` | Browser tools registradas |
| `docs/known-issues.md` | KI-07 resuelto; KI-23 (CDP) nuevo |
| `docs/sessions/2026-06-02-phase-3g2-supervised-browser.md` | Handoff detallado |

## Open questions / blockers
- **KI-23** — CDP para bypass de detección en Google/bancos. Pendiente aprobación del usuario.

## How to resume

```bash
cd /home/javier/coding/jarvis
git switch main                # ya en main, árbol limpio
cd apps/core && uv run pytest -q   # debe dar 633 passed
# Leer PROGRESS.md + docs/sessions/2026-06-02-phase-3g2-supervised-browser.md
# Preguntar al usuario: ¿arrancamos Phase 3g.3 (CDP)?
```

---
Last updated: 2026-06-02 03:25
