# Session handoff — Re-benchmark tool-loop models + swap to qwen3.8-flash

## Date / Date range
`2026-08-28` (misma sesión que Router v2, sub-fase posterior)

## Phase / sub-phase
Follow-up de Phase 5.0 — el `tools_chain` (kimi-k2.6, validado 2026-06-17) estaba desactualizado. Re-benchmark de los 33 modelos del plan OpenCode Go (flat $10/mo) y swap a los ganadores. Responde a la observación del dueño: "kimi-k2.6 ya es antiguo; salieron kimi-k3, glm-5.3, qwen 3.8 max, muse spark 1.2, deepseek v4 flash new".

## Goal of this session
Verificar empíricamente si la premisa original "solo kimi emite tool_calls limpios" (que justificaba la latencia ~5-26s/ronda) sigue siendo cierta con el catálogo actual de Go, y si no, cambiar `tools_chain`/`execution_tiers` a los modelos que midan mejor (tool_call limpio + latencia).

## What was done
- **Barrido de los 33 modelos de Go** (`apps/core/scripts/sweep_go_models.py`, NUEVO): 1 ronda de tool-call por modelo contra el endpoint real `opencode.ai/zen/go/v1`. Resultado: **23 de 33 emiten tool_call limpio**; la premisa "solo kimi" quedó refutada.
  - Los más rápidos: glm-5.1 1.6s, qwen3.8-flash 1.9s, deepseek-v4-flash 2.1s, glm-5.2 2.1s, kimi-k2.7-code 2.2s, minimax-m3 2.2s, qwen3.7-max 2.2s.
  - kimi-k2.6 (actual) 4.1s; kimi-k3 (el "nuevo kimi") 6.9s — más lento que el actual.
  - **No usables en Go hoy:** muse-spark-1.2, minimax-m2.7, gpt-5.6-luna (HTTP 500); grok-4.5 (503), grok-4.6 (401 no oa-compat); mimo-v2-*, hy3-preview (400 404).
- **Deep harness 3→5 rondas** (`scripts/bench_tool_models.py` ampliado): kimi-k2.6 42.6s (topó tokens), kimi-k3 42.6s, qwen3.8-flash **10.7s**, qwen3.7-max 16.3s, minimax-m3 17.2s, qwen3.8-max 23.3s. Todos emiten tool_calls limpios (nadie "completa" en el snapshot sintético porque los modelos quieren clickear un mensaje — completitud real = turno live).
- **Config swap** (`config/providers.yaml` + `config/router.yaml`):
  - `opencode-tools` (NUEVO) → **qwen3.8-flash** (tools head).
  - `opencode-kimi` → **kimi-k2.7-code** (respaldo tools).
  - `opencode-glm` → **glm-5.3-flash** (respaldo).
  - `opencode-qwen` → **qwen3.8-max** (fila hard de la matrix).
  - `router.yaml`: `tools_chain: [opencode-tools, opencode-kimi, opencode-glm]`; `execution_tiers.heavy: {opencode, qwen3.8-max}`. `light` se mantiene `minimax-m3`.
- **Smoke live:** `muéstrame mi correo` → `provider=opencode-tools model=qwen3.8-flash`, turno completo **12.1s** (antes ~30-40s con kimi en flujos similares).

**Commit:** `582fb4f — feat(router): swap tool-loop model to qwen3.8-flash + heavy to qwen3.8-max`.

## Decisions taken in this session
1. **`qwen3.8-flash` como tools head** (no `qwen3.7-max`): el benchmark 1-ronda y el deep-harness 5-ronda lo favorecen (1.9s / 10.7s) y emite tool_calls limpios. `qwen3.7-max` (2.2s / 16.3s) se descarta por ~50% más lento en el flujo completo sin ventaja medida de calidad.
2. **`qwen3.8-max` para `execution_tiers.heavy`** (delegación `run_opencode` hard) en vez de kimi-k3: kimi-k3 midió 6.9s/42.6s (más lento que el kimi-k2.6 que reemplaza); qwen3.8-max es rápido y tier max. Env `JARVIS_OPENCODE_MODEL` sigue ganando si el dueño quiere pinear a mano.
3. **No evaluar OpenRouter `:free`:** (a) no hay key de OpenRouter en `.env`; (b) D4 — los `*-Free` de OpenRouter suelen entrenar con inputs (mismo motivo por el que el plan Go los excluye, `providers.yaml:41`). El plan Go flat es zero-retention (D4-limpio) y ya cubre el caso.
4. **Mantener `opencode-fast` = minimax-m3 para chat:** en el sweep midió 2.2s de tool_call y es el modelo de voz probado; no hay razón para tocarlo.

## What is NOT done (carry-over)
- **Validación live multi-paso del flujo completo con qwen3.8-flash** ("abre mi penúltimo correo" end-to-end): el smoke confirmó el turno básico (12.1s); falta que el dueño repita la tarea de mensaje específico para medir el antes/después real (reversible si qwen falla → kimi-k2.7-code ya es el fallback).
- **`muse-spark-1.2` / `minimax-m2.7` / `gpt-5.6-luna`** con HTTP 500 en Go hoy: si el dueño quiere estos modelos, hay que esperar a que el endpoint los estabilice; no son viables ahora.
- Resto de la cola: coding-agent tier wiring, ST-26b (relanzar BrowserOS, KI-45) ya validado por el dueño, VPS 24/7.

## How to retake
1. Smoke del flujo con mensaje específico (dueño, 1 min): TUI → "abre mi penúltimo correo" → debe usar `opencode-tools`/qwen3.8-flash y tardar mucho menos que antes (log `tool-loop round N → provider=opencode-tools`).
2. Re-benchmark futuro (cuando salgan modelos): `cd apps/core && uv run python scripts/sweep_go_models.py` (33 modelos, 1 ronda) y luego `uv run python scripts/bench_tool_models.py` (5 rondas) sobre los finalistas.
3. Siguiente fase: coding-agent tier wiring (5.0 follow-up) o VPS.

## Risks / surprises
- **qwen3.8-flash es tier "flash"** (variante compacta): puede ser menos capaz en razonamiento largo que un max-tier; si el tool-loop de un flujo complejo falla, el fallback kimi-k2.7-code lo cubre. Reversible 1-línea.
- **Los modelos `-flash`/`-preview` pueden cambiar de comportamiento entre releases** de Go (como ya pasó con los dialectos de BrowserOS) — el sweep es reproducible en ~2 min para re-validar.
- **deepseek-v4-flash** midió rápido (2.1s) pero bailed en ronda 2 del deep-harness (respondió texto en vez de tool) → descartado como head; si en el futuro queremos su calidad, evaluar de nuevo.
- Errores 500/503/401/400 en 10 de 33 modelos → señal de que Go está sirviendo algunos modelos con inestabilidad o sin soporte oa-compat (grok-4.6); no confiar en esos hasta que el endpoint los estabilice.

## Tests / validation status
- No unit tests nuevos (cambio de config). Config validada: `load_router_config` + `load_registry` OK (tools_chain `('opencode-tools','opencode-kimi','opencode-glm')`, heavy `qwen3.8-max`, `opencode-tools`→qwen3.8-flash).
- Live smoke: `muéstrame mi correo` → provider=opencode-tools, turno 12.1s, reply correcto ("bandeja en pantalla — 520 no leídos").
- Benchmark: sweep 33 modelos (23 clean) + deep-harness 5 rondas (qwen3.8-flash 10.7s vs kimi-k2.6 42.6s).
- Lint: ruff limpio en los scripts tocados (sweep_go_models.py nuevo, bench_tool_models.py).

## Smoke tests pendientes (gate para avanzar)
- Flujo "abre mi penúltimo correo" live con qwen3.8-flash (⬜ dueño, 1 min) — mide el antes/después real.
- ST-26b relanzar BrowserOS (KI-45) — ✅ validado por el dueño 2026-08-28 (marcar en diary pendiente).

## Token / time budget used
~50 min. Sweep 33 modelos (~3 min en background) + deep-harness 5 rondas (~3 min) + config swap + smoke live + commit/handoff.