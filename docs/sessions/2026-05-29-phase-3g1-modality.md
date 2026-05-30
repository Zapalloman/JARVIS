# Session handoff — Phase 3g.1 (modality selector) — EN PROGRESO

## Date
`2026-05-29`

## Phase / sub-phase
`Phase 3g.1 — Execution-modality selector` (slicing nuevo: 3g se partió en 3g.1 selector + 3g.2 browser supervisado headed).

## Estado: a medio camino, SIN commit. Sesión cortada por créditos (1%).

> **Update 2026-05-30 (sesión de recuperación):**
> - **Lint arreglado:** los 7× `PT018` (test_modality.py) y el `RUF043` (test_loader.py:119,
>   ahora `match=r"tools_chain.*unknown provider"`) están corregidos. `make lint` ya solo
>   reporta los **3 pre-existentes** (ASYNC240×2 en coding_agent/tool.py, C420 en
>   test_tool_loop.py:194) — en archivos que NO están en el diff de 3g.1.
> - **orchestrator.py:** verificado íntegro (965 líneas, `python -m py_compile` OK,
>   `git diff HEAD` = +57, todas las refs de modality presentes). _Nota: durante la
>   recuperación se revirtió por error con `git checkout HEAD` y se restauró re-aplicando
>   el diff exacto; los 43 tests de test_modality+test_orchestrator+test_loader pasan._
> - **Pendiente:** confirmar `make test` completo (suite de core), crear rama
>   `feat/3g1-modality`, y commit. El terminal de la sesión estaba dejando caer outputs;
>   re-verificar con `make check` en sesión limpia antes de commitear.

## Lo hecho esta sesión
1. **Merge a main (local, ff-only):** `fix/ki17-tui-google-extra` → main. main quedó en `e5c6f65`.
   - ⚠️ **main local divergió de origin/main: ahead 5 / behind 3.** Los 3 del remoto son
     cosméticos (typo README, PR#1, tagline). **NO se pusheó.** Al subir: rebase de los 5 sobre los 3.
2. **3g.1 implementado (working tree de main, SIN COMMITTEAR todavía):**
   - `src/jarvis_core/router/modality.py` **(nuevo)** — `select_modality()` puro + `ModalityDecision`
     + `Modality` literal (`fast_api`/`supervised_browser`/`web`). Detecta cues explícitas
     (`_DEFAULT_BROWSER_CUES`, accent-insensitive, substring). Downgrade automático si
     `supervised_available=False` (3g.2 aún no existe) → fast_api/web, registrando `downgraded_from`.
   - `config/router.yaml` + `router.example.yaml` — bloque `modality:` (`supervised_browser_enabled: false`,
     `browser_cues: []`).
   - `router/loader.py` — `_ModalitySpec` threaded; `router/policy.py` — `RoutingMatrix` ganó
     `supervised_browser_enabled` + `browser_cues`; `router/router.py` — properties homónimas;
     `router/__init__.py` — exporta `Modality`/`ModalityDecision`/`select_modality`.
   - `orchestrator.py` — import + helper `_select_and_log_modality()` (loguea + audita `kind="modality"`,
     `has_api_tool = needs_action_tool` como proxy v1), campo `modality` en `OrchestratorResponse`
     y `StreamHandle`, llamado en `process_text` y `begin_stream`.
   - Tests: `tests/router/test_modality.py` (10, **nuevo**), `test_loader.py` (+2), `test_orchestrator.py` (+3).
   - **Owner email** ya estaba implementado (config+persona+orchestrator) de antes; falta verificar live.

## Validación
- **pytest core: 623 passed, 4 skipped.** ✅
- mypy: solo errores **pre-existentes** (orchestrator 577/578/613 documentados; stt/tts/web_search). Nada nuevo.
- **⚠️ BLOQUEANTE ruff (`make lint`): 11 errores.**
  - **MÍOS (arreglar):** 7× `PT018` en `tests/router/test_modality.py` (líneas ~25,33,38,48,84,94,105):
    `assert d is not None and d.modality == "..."` → partir en 2 asserts.
  - **Verificar si es mío:** 1× `RUF043` en `tests/router/test_loader.py:119` (regex `match=` sin raw).
  - **Pre-existentes (no míos, parecen por bump de ruff):** `ASYNC240`×2 (coding_agent/backends.py:46,
    tool.py:122), `C420` (test_tool_loop.py:194). Decidir si arreglarlos aparte o ignorar.

## Próximos pasos (en orden)
1. **Crear rama antes de commitear** (regla repo: no commitear directo a main): `git checkout -b feat/3g1-modality`.
   Las ediciones de 3g.1 están en el working tree de main sin commit.
2. **Arreglar `PT018`** en test_modality.py (partir los `assert ... and ...`). Re-correr `make -C . lint`.
3. Commitear 3g.1. Verificar owner_email en vivo (TUI: "envíame a mí mismo").
4. (Pendiente decisión) push + reconciliar divergencia con origin/main.
5. **3g.2** (sesión con browser real, supervisada): `headless=False` + `launch_persistent_context`
   (user_data_dir bajo `data/` = fix **KI-07**) + narración de pasos al TUI + confirmación con estado
   visible. Flip `supervised_browser_enabled: true`. **Ref del usuario: mirar GitHub de "openclaw"**
   (hacen supervisión visible con Playwright).

## Diseño cerrado esta sesión
- Modality vive en **módulo aparte** (`modality.py`), no como campo del clasificador (elección usuario): ortogonal.
- 3g.1 es **logging-only** para fast_api/web (ya ruteados por flags existentes); 3g.2 añade el actor supervised_browser.
- Slicing 3g.1/3g.2 aprobado por el usuario.

## Riesgos
- Cambios 3g.1 sin commit + en working tree de `main` (no en rama). No perder al cambiar de rama → hacer checkout -b SIN limpiar.
- `make lint` rojo hasta arreglar PT018.
