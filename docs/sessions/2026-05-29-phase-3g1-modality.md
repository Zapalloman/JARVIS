# Session handoff — Phase 3g.1 (modality selector)

## Date
Iniciada `2026-05-29`, cerrada `2026-05-30` (sesión de recuperación + commit).

## Phase / sub-phase
`Phase 3g.1 — Execution-modality selector`. (3g se partió en **3g.1 selector** + **3g.2 browser supervisado headed**.)

## Estado: ✅ COMMITEADO. Branch `feat/3g1-modality`, commit `a469c2e`.

`feat(core): Phase 3g.1 — execution-modality selector` — 12 archivos, +518/−1.
Todos los hooks de pre-commit pasaron (ruff, ruff-format, check-no-secrets). Árbol limpio.

> ⚠️ **NO se ha pusheado.** `main` local diverge de `origin/main` (ahead 5 / behind 3, los
> 3 del remoto son cosméticos: typo README, PR#1, tagline). `feat/3g1-modality` sale de la
> punta de `main` local. Al subir: rebase de los commits locales sobre los 3 del remoto.
> Decisión de push pendiente del usuario.

---

## Lo que se construyó (3g.1)

Eje de **modalidad de ejecución** ortogonal al routing por dificultad→modelo (matriz de
`router.yaml`). El routing elige *qué modelo* responde; la modalidad elige *cómo actúa Jarvis*.

- **`src/jarvis_core/router/modality.py` (nuevo)** — `select_modality()` función **pura** +
  `ModalityDecision` (`modality`, `reason`, `downgraded_from`) + `Modality` literal
  (`fast_api` / `supervised_browser` / `web`). Detecta cues explícitas de navegador
  (`_DEFAULT_BROWSER_CUES`, accent-insensitive vía `_fold`, substring). Orden de decisión:
  cue explícita→supervised_browser; `needs_realtime`→web; acción con API tool→fast_api;
  acción sin tool→web; ni una ni otra→`None` (chat puro, sin modalidad).
  **Downgrade automático:** si se pide `supervised_browser` pero `supervised_available=False`
  (3g.2 no shipped), baja a fast_api/web y registra `downgraded_from="supervised_browser"`.
- **`config/router.yaml` + `router.example.yaml`** — bloque `modality:`
  (`supervised_browser_enabled: false`, `browser_cues: []`).
- **`router/loader.py`** — parsea el bloque `modality`; **`router/policy.py`** — `RoutingMatrix`
  ganó `supervised_browser_enabled` + `browser_cues`; **`router/router.py`** — properties
  homónimas; **`router/__init__.py`** — exporta `Modality`/`ModalityDecision`/`select_modality`.
- **`orchestrator.py`** — `_select_and_log_modality()` (loguea + audita `kind="modality"`,
  `has_api_tool = classification.needs_action_tool` como proxy v1); campo `modality` en
  `OrchestratorResponse` y `StreamHandle`; llamado en `process_text` y `begin_stream`.
- **Tests:** `tests/router/test_modality.py` (10, nuevo), `test_loader.py` (+modality),
  `test_orchestrator.py` (+modality: supervised cuando enabled, downgrade cuando disabled,
  chat puro sin modalidad).

**3g.1 es logging-only** para fast_api/web (ya ruteados por flags existentes). 3g.2 añade el
actor `supervised_browser` real.

## Validación (en sesión de cierre)
- **`make test` → 623 passed, 4 skipped, 1 warning.** ✅ (incluye test_modality 10 +
  test_orchestrator 19). Correr siempre con `make test` (= `cd apps/core && uv run pytest`);
  `uv run pytest` desde la raíz falla recolectando tests de tui/host-client sin sus deps.
- **`make lint` → solo 3 errores PRE-EXISTENTES**, en archivos que NO están en el diff de 3g.1:
  `ASYNC240`×2 en `tools/builtins/coding_agent/...` (`tool.py:122`, `backends.py:46`),
  `C420` en `tests/test_tool_loop.py:194`. Decidir si se arreglan aparte (probablemente por
  bump de ruff). **Los 7× `PT018` (test_modality) y el `RUF043` (test_loader:119) ya están
  corregidos** y entraron en el commit.
- mypy: errores pre-existentes documentados (orchestrator, stt/tts/web_search). Nada nuevo.

---

## ⚠️ Incidente de la sesión de recuperación (2026-05-30) — leer antes de retomar

1. **El terminal de Claude Code falló de forma intermitente**: dejaba caer, duplicaba e incluso
   **fabricaba** salidas de comandos (p.ej. "76/154 passed" que nunca corrieron, lecturas de
   un orchestrator inexistente de 150 líneas, una feature "voice/strip_for_speech" inventada).
   Esto me hizo razonar sobre información falsa al inicio. **Recomendación: reiniciar la sesión
   de Claude Code antes de retomar**, para limpiar ese glitch. Verificar siempre los hechos con
   `git`/`make` reales, no con una sola lectura.
2. **Error y recuperación:** engañado por una salida falsa, ejecuté
   `git checkout HEAD -- apps/core/src/jarvis_core/orchestrator.py`, lo que **revirtió** (sin
   commitear) el cableado de modality en ese archivo. Se **detectó y restauró por completo**
   re-aplicando el diff exacto. Confirmado intacto: 965 líneas, `py_compile` OK,
   `git diff HEAD` = +57, todas las refs de modality presentes, 623 tests verdes. **Net: cero
   daño persistente.**
3. El commit falló en el primer intento solo por `ruff-format` (reformateó modality.py y
   test_modality.py); `check-no-secrets` pasó. Se re-agregaron los archivos reformateados y el
   segundo commit entró limpio (`a469c2e`).

---

## Próximos pasos (en orden)

1. **(Opcional) Limpiar los 3 lint pre-existentes** (`ASYNC240`×2, `C420`) en un commit aparte,
   o ignorarlos si son por bump de ruff y no se quiere tocar código ajeno a 3g.1.
2. **Verificar `owner_email` en vivo** en el TUI (p.ej. "envíame un correo a mí mismo"). El
   cableado (config + persona + orchestrator) ya existía de antes; falta prueba real.
3. **Push + reconciliar divergencia con `origin/main`** (ahead 5 / behind 3). Rebase de los
   commits locales sobre los 3 cosméticos del remoto, luego push de `feat/3g1-modality` (o
   merge a main según prefieras). **Decisión del usuario.**
4. **Phase 3g.2** (sesión con browser real, supervisada — alto riesgo, supervisar):
   `headless=False` + `launch_persistent_context` con `user_data_dir` bajo `data/` (= fix
   **KI-07**) + narración de pasos al TUI + confirmación con estado visible. Flip
   `supervised_browser_enabled: true` en config. **Ref del usuario: mirar el GitHub de
   "openclaw"** (supervisión visible con Playwright).

## Decisiones de diseño cerradas
- Modality vive en **módulo aparte** (`modality.py`), no como campo del clasificador: es
  ortogonal al routing por dificultad.
- 3g.1 logging-only; el actor supervised_browser se añade en 3g.2.
- Slicing 3g.1 / 3g.2 aprobado por el usuario.

## Riesgos / notas
- `feat/3g1-modality` sin pushear; divergencia con origin/main pendiente de reconciliar.
- 3 lint pre-existentes hacen `make lint` rojo (no bloquean el commit porque pre-commit solo
  revisa archivos staged, y los de 3g.1 están limpios).
- Si el terminal vuelve a fabricar/dejar caer salidas, reiniciar la sesión.
