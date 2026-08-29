# Session handoff — Router v2 refinements: seed 213 + browser follow-ups + coding-agent tier

## Date / Date range
`2026-08-28` (segunda mitad de la sesión del re-benchmark; ver también `2026-08-28-model-rebenchmark.md` y `2026-08-28-router-v2.md`)

## Phase / sub-phase
Router v2 (Phase 5.0) — refinamientos post-live: (1) ampliar el seed del clasificador kNN, (2) arreglar follow-ups de browser con pronombres ("ábrelo"/"muéstramelo"), (3) cablear el execution tier en `CodingAgentTool`. + validación ST-26b (relanzar BrowserOS, KI-45).

## Goal of this session
Cerrar los huecos que el uso live reveló tras el swap a qwen3.8-flash: el modelo describía el correo desde la lista sin abrirlo; los follow-ups cortos caían a chat puro y respondían literal ("no puedo abrir links"); y el coding-agent (delegación de tareas de código a opencode/claude) ignoraba los execution_tiers.

## What was done
- **Seed del clasificador 144→213 ejemplos** (`router/seeds/semantic_classifier_seed.jsonl`, commit `5d83b3b`): balanceado a 50 trivial / 130 standard / 33 hard. Añadidos follow-ups de browser que fallaban ("muéstrame el penúltimo correo", "qué tengo en el correo sin leer", "cuándo es mi próxima reunión", "agenda una reunión con juan el lunes"), variantes realtime ("dólar hoy en chile", "bencina hoy", "fútbol de hoy", "tipo de cambio"), hard coding ("revisa este código", "api rest con fastapi", "búsqueda binaria") y trivial chitchat. Validado: 22/22 frases held-out con el modelo real + test de regresión nuevo (`test_real_model_expanded_seed_natural_phrases`).
- **Browser follow-ups con pronombres (KI-28 residual)** (commit `bb65999`):
  - **Causa:** "ábrelo"/"léemelo" son 1 palabra → `is_chat_only` → `needs_action_tool=False` → el orchestrator iba a chat puro sin tools de browser → qwen respondía literal. Además las formas clíticas no estaban en el clasificador ni en las cues de modality.
  - **Fix 3 capas:** (a) `orchestrator.py` — una modality `supervised_browser` ahora dispara el tool-loop aunque `needs_action_tool=False` (la cue de browser ES la acción); (b) `router/classifier.py` `_ACTION_VERB_CLITICS` + `abrelo/muestramelo/leemelo/...`; (c) `router/modality.py` `_DEFAULT_BROWSER_CUES` con las mismas formas para sesión viva.
  - **Nuance dueño (commit `3ab8bae`):** describir desde la lista está bien para peticiones informativas ("cuál es el último correo") — rápido y efectivo; abrir SOLO cuando pide VER/LEER el contenido ("ábrelo", "léemelo", "muéstrame el contenido"). Ajustado en `SUPERVISED_BROWSER_DIRECTIVE`.
- **Coding-agent tier wiring (5.0 follow-up, commit `690b01d`):**
  - `orchestrator.py`: `_run_tool_loop`/`_tool_aware_stream`/`_run_bridge_tool_turn` reciben `tier: ExecutionTier | None` (de `_tier(decision)` → `Router.execution_tier(difficulty)`) y lo inyectan en `ToolContext.extras` (`execution_tier_backend`/`execution_tier_model`).
  - `coding_agent/tool.py`: `CodingAgentTool.execute` — si `args.model is None` y `tier_backend == args.cli` y hay `tier_model` → pinnea `model = tier_model`. `args.model` explícito gana; tier solo aplica si el backend coincide con el cli pedido. El result ahora reporta el modelo resuelto (no el crudo).
  - Tests: 3 nuevos en `tests/tools/test_coding_agent.py` (pin del tier, override LLM, mismatch de backend) + fix del hang (el bg task del subprocess real corría tras deshacerse el patch — esperar `asyncio.sleep(0.02)` dentro del `with`).
- **ST-26b validado** (dueño): cerró BrowserOS a mano sin reiniciar core → el turno siguiente relanzó y respondió (KI-45 ✅). Diary actualizado.

## Decisions taken in this session
1. **Describir-vs-abrir es decisión del dueño, no del modelo:** info ("cuál es") → responder de la lista; ver contenido ("ábrelo") → click. Encaja con la preferencia de "flojo pero efectivo" para info rápida.
2. **La cue de browser ES una acción:** forzar el tool-loop en `supervised_browser` aunque el flag de acción sea False (una petición explícita de navegador no es chat puro).
3. **Tier del coding_agent condicionado al backend:** el modelo del tier es un id de opencode (qwen3.8-max); aplicarlo a `claude` rompería, así que solo pinnea cuando `tier.backend == args.cli`.
4. **Seed en el repo (in-package), no `data/`:** ejemplos genéricos sin PII, consistentes con el seed de browser_intent.

## What is NOT done (carry-over)
- **VPS 24/7 dedicado** (roadmap §6.5, TO DO del dueño): el siguiente grande. Requiere VPS unida al tailnet + acceso SSH.
- **Audit→retrain automatizado (5.1):** el `rationale` del audit ya lleva la confianza kNN; falta el loop de retrain (añadir al seed los fallos reales con bajo confidence). Seed ampliable a mano por ahora.
- **Observabilidad/backups (Phase 6)** si la VPS va a producción 24/7.
- **`muse-spark-1.2`/`minimax-m2.7`/`gpt-5.6-luna`** con HTTP 500 en Go (no viables hoy).

## How to retake
1. Estado: `cat docs/sessions/latest.md` + `PROGRESS.md`. Hub corriendo (healthz `:8765`), voz+browser+router OK.
2. Probar flujos: TUI → "cuál es el último correo" (describe sin abrir) / "ábrelo" (hace click) / "hazme un script que respalde mis archivos" (coding_agent con qwen3.8-max, log `coding_agent: pinned execution-tier model qwen3.8-max`).
3. Re-benchmark de modelos futuro: `cd apps/core && uv run python scripts/sweep_go_models.py` + `bench_tool_models.py` sobre finalistas.
4. Siguiente fase: VPS 24/7 (plan: instalar uv + core en la VPS, `.env` con OPENCODE_API_KEY/MASTER_KEY, unir al tailnet, systemd o equivalente; Mac/móvil como nodos).

## Risks / surprises
- **Hang de tests del coding_agent:** la tarea de fondo `_run()` (que lanza el subprocess `opencode run`) corría DESPUÉS de que el `with patch(...)` se deshiciera en los tests → ejecutaba el `backend.run` real con 600s de timeout. Fix: `await asyncio.sleep(0.02)` dentro del patch. En producción no aplica (el task corre normal), pero cualquier test futuro de coding_agent debe esperar el bg task bajo el patch.
- **`test_orchestrator` tiene un hang pre-existente** en teardown (documentado en handoffs previos) que aparece en ciertas combinaciones de suite; `-q` por archivo suele pasarlo.
- **Formas clíticas de 1 palabra** son `chat_only` por diseño → no dan `needs_action_tool`; el routing de browser depende de la cue de modality + el fix del orchestrator. No asumir que el clasificador las marque como action.
- ASYNC240 pre-existente en `coding_agent/tool.py` (`Path...resolve()` en async) — noqa'd, no tocar.

## Tests / validation status
- Unit: coding_agent 17 (3 nuevos), router 220 (seed expandido + follow-ups), orchestrator + tools + router combinados **394 passed**. ruff limpio (ASYNC240 noqa'd), mypy --strict OK en archivos tocados.
- Manual smoke: seed 22/22 held-out; routing follow-ups ("ábrelo"/"léemelo"/"muéstramelo") → supervised_browser con sesión activa; ST-26b validado por el dueño.
- Commits: `5d83b3b` (seed 213), `bb65999` (browser follow-ups + orchestrator), `3ab8bae` (persona describir-vs-abrir), `690b01d` (coding-agent tier), `5612776` (docs/PROGRESS).

## Smoke tests pendientes (gate para avanzar)
- ST-10 — Ambient con BlackHole (⬜ optional).
- Flujo coding_agent live "hazme un script" (⬜ dueño, opcional — log `pinned execution-tier model`).

## Token / time budget used
~1.5h. Seed 213 + validación 22/22 (~25 min) · browser follow-ups (clíticos + modality + orchestrator branch) + tests (~35 min) · coding-agent tier plumbing + tests + fix hang (~30 min) · docs (roadmap/diary/handoff/PROGRESS) (~10 min).