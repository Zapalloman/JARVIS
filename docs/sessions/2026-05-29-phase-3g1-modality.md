# Session handoff — Phase 3g.2 (supervised browser actor)

## Date
2026-06-02

## Phase / sub-phase
`Phase 3g.2 — Supervised browser actor`. Browser headed con perfil persistente,
narración de pasos, sin confirmaciones de y/n. **COMPLETO y verificado en vivo.**

## Estado
✅ Branch `feat/3g2-supervised-browser` completo (6 commits post-3g.1).
Pendiente: merge a `main` (esperando decisión del usuario) + Phase 3g.3 (CDP).

---

## Lo que se construyó

### Core — session.py (modo supervisado)
- `set_supervised(True)` / `is_session_supervised()` — flag de modo.
- `_USER_DATA_DIR = Path("data/browser-profile")` — perfil persistente (**fix KI-07**).
- `launch_persistent_context(headless=False)` en modo supervisado; `browser.launch(headless=True)` en modo headless.
- `_BrowserHandles` ganó campos `context` y `supervised`.
- `close_session()` maneja ambos modos (browser.close vs context.close).

### Core — open/click/fill (narración)
- `_log.info("[browser] …")` en cada acción.
- `ctx.extras.get("narrate")` callback opcional para futuro widget de pasos en TUI.
- Sensitividad cambiada de `"confirm"` → `"safe"` (sin prompt y/n en browser supervisado).

### Core — orchestrator.py
- `_prepare_supervised_session()` — cierra sesión headless activa y activa modo supervisado antes del tool loop.
- Modality selection movida **antes** del tool loop en `process_text` y `begin_stream`.
- Para `needs_action_tool=True`: usa `decision.tools_primary` (Kimi K2.6) en vez de `decision.primary` (Scout/Llama).

### Core — policy.py
- `tools_primary` ahora se activa para `needs_realtime OR needs_action_tool`.
- Antes solo `needs_realtime` → Scout producía phantom text tool calls para browser/Gmail.

### Core — persona.py
- Sensitividad eliminada del listado de tools en el system prompt (el LLM pedía permiso verbal antes de actuar).
- `TOOL_USE_GUIDANCE` actualizado: guía explícita de `browser_open`, y regla "no pidas permiso verbal — llama la tool directamente".
- `OPERATING_PRINCIPLES` acotado: solo confirma pagos no solicitados, borrados irreversibles, mensajes externos no pedidos.

### Core — app_launch.py
- "browser" eliminado del mapa de aliases (era `xdg-open https://` → abría Firefox del sistema).
- Descripción actualizada: "para navegación web usa browser_open".

### TUI — app.py
- `BrowserOpenTool`, `BrowserClickTool`, `BrowserFillTool`, `BrowserExtractTool`, `BrowserCloseTool` registrados en el dispatcher.

---

## Bugs corregidos durante la sesión (en orden)

| # | Síntoma | Root cause | Fix |
|---|---|---|---|
| 1 | Abría Firefox (no Chromium) | `app_launch("browser")` → `xdg-open` | Eliminado "browser" de app_launch |
| 2 | LLM pedía permiso verbal antes de actuar | Sensitividad `(confirm)` visible en system prompt + "confirmas con él" | Sensitividad oculta + guía explícita en persona |
| 3 | LLM escribía `browser_open(url="…")` como texto plano | Scout/Llama como modelo de action turns (no soporta bien tool calls) | `tools_primary` activado para `needs_action_tool` → Kimi K2.6 |
| 4 | "No dispongo de la herramienta de navegador" | Browser tools no registradas en el TUI dispatcher | Registradas en `app.py` |
| 5 | Prompt y/n antes de cada clic/navegación | Sensitividad `"confirm"` en open/click/fill | Cambiado a `"safe"` |

---

## Verificado en vivo
- Browser supervisado abre Chromium headed ✅
- Navega a Gmail ✅
- Perfil persiste en `data/browser-profile/` ✅
- Sin prompts de confirmación ✅
- **KI-23 ABIERTO:** Google bloquea login en Playwright Chromium (detecta automatización). Fix: CDP (Phase 3g.3).

---

## Próximos pasos

### Inmediato — merge a main
```bash
git switch main
git merge feat/3g2-supervised-browser
git push origin main
```

### Phase 3g.3 — CDP (conexión al Chrome real del usuario)
**Motivación:** Google y otros sitios detectan Playwright Chromium. CDP conecta Jarvis al Chrome/Firefox que el usuario ya tiene abierto (con sus cookies y sesión real).

**Diseño propuesto (aprobado conceptualmente):**
1. `session.py`: en modo supervisado, primero intentar `chromium.connect_over_cdp("http://localhost:9222")`. Si falla → lanzar Chromium propio (fallback actual).
2. El usuario arranca Chrome con `google-chrome-stable --remote-debugging-port=9222` una vez.
3. Jarvis ya no necesita login — usa la sesión existente con todas las cookies.

**Casos de uso desbloqueados:**
- Gmail vía browser (control visual complementario a la API)
- Banca online chilena (Santander, BancoEstado — sin API)
- Portales del Estado (SII, ChileAtiende)
- Cualquier sitio que requiera login real

**Archivo a modificar:** `apps/core/src/jarvis_core/tools/builtins/browser/session.py`

---

## Decisiones cerradas
- Browser tools `sensitivity="safe"` — el usuario supervisando visualmente ES el mecanismo de consentimiento.
- `tools_primary` cubre tanto `needs_realtime` como `needs_action_tool` — Kimi K2.6 para todos los tool loops.
- Sensitividad oculta en el system prompt — el dispatcher la maneja, el LLM no necesita saberla.
