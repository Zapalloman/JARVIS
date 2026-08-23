# Session handoff — ST-25 BrowserOS en Mac (instalación + MCP dialect + Ollama tool-calling)

## Date / Date range
`2026-08-22`

## Phase / sub-phase
Fase 6.5 → ST-25 (BrowserOS live en Mac hub). Siguiente después de `2026-08-22-voice-local.md` (ST-26m sintético). Cubre la capa Mac-específica de ST-25: instalar BrowserOS arm64, validar MCP, y hacer el smoke de navegador por el dispatcher. El gate completo de ST-25 (LLM → navegador → Gmail inbox + screenshot a PWA) queda 90% — falta el login de Gmail en BrowserOS.

## Goal of this session
Ejecutar la opción A elegida por el dueño: instalar BrowserOS en el Mac M4 Pro, validar que `chrome://browseros/mcp` responde en `:9000`, corregir el soporte de dialecto `new` (BrowserOS 0.47.x), y correr el smoke "abre https://example.com en el navegador" + Gmail landing page a través del `ToolDispatcher` y del `Orchestrator` con Ollama local, para desbloquear ST-25 sin depender de cloud.

## What was done
- **BrowserOS instalado en macOS** (`brew install --cask browseros` → `0.47.18` arm64, `f4de2b6`):
  - Binario en `/Applications/BrowserOS.app` (146M, `Contents/MacOS/BrowserOS` 86K), resuelto por `session.py:_BIN_CANDIDATES` + `_resolve_bundle` (ya existía desde `2026-08-11-mac-as-hub.md`, verificado: `_find_browseros_bin()` → `/Applications/BrowserOS.app/Contents/MacOS/BrowserOS`).
  - `open -a BrowserOS https://example.com` → proceso `BrowserOS 148.0.7966.97` con 4 helpers, MCP escuchando en `*:9000` + `*:9001` + `localhost:9100` + `*:9200` (`lsof -i`).
  - `curl -s http://127.0.0.1:9000/mcp` → `{"status":"ok","message":"MCP server is running. Use POST to interact."}` (200). `GET /` → 404 esperado.
- **MCP dialect `new` validado** (`apps/core/src/jarvis_core/tools/builtins/browser/session.py:108`):
  - `get_session()` → `list_tools()` con 23 tools (`tabs`, `snapshot`, `act`, `navigate`, `screenshot`, `read`, `windows`, etc.) → `_detect_dialect` → `new` (antes `old` era default). `70/70 browser tests` verdes.
  - **Bug corregido:** `_active_dialect()` devolvía `old` cuando `_dialect is None` (proceso fresco). La primera operación (`_list_pages_pairs` → `_list_pages_text`) elegía `list_pages` y fallaba `MCP -32602: Tool list_pages not found` contra el servidor `new`. Añadido `async _ensure_dialect()` que hace `await get_session()` si `_dialect is None` antes de elegir el nombre de la tool. Aplicado a 7 funciones: `_list_pages_text`, `nav_page`, `open_new_tab`, `snapshot_page`, `click_ref`, `fill_ref`, `screenshot_page`, `read_page`. Verificado live: `open_new_tab('https://example.com')` + `snapshot_page` → 346 chars `[ref=e1]` + `read` → markdown, todo verde.
- **Ollama tool-calling local** (`apps/core/src/jarvis_core/llm/ollama_provider.py:50`):
  - Antes `del tools` — ignoraba el tool-calling. Ahora serializa `messages` con `_serialize_ollama_message`, pasa `tools` en el payload de `/api/chat`, y parsea `message.tool_calls[].function.{name,arguments}` (dict o string → `ToolCallRequest` con `json.dumps`). Soporta `tool_call_id` y `reasoning`. Mantiene compatibilidad con llamadas sin tools.
  - Verificado live con `brew services start ollama` (0.32.14, Metal M4 Pro 17.8 GiB):
    - `qwen2.5:3b` directo → `browser_open {"url": "https://example.com"}` estructurado (`finish=tool_calls`).
    - `qwen3-coder:30b` vía `Orchestrator` + `test_router.yaml` (solo `ollama-local`) + `test_providers.yaml` → tool loop exitoso: `abre https://example.com en el navegador` → `browser_open` → snapshot page 3 → respuesta "Got it. I've received the page content for page 3..." (ver logs). `qwen2.5:3b` en ese mismo flujo caía en phantom `<function_calls>` y agotaba 5 rounds (`tool-call loop exhausted`).
    - `ruff` + `mypy --strict` limpios; `tests/llm/test_ollama_provider.py` 5 passed, `tests/browser` 70 passed, `90 llm+browser` verdes.
- **Smokes vía `ToolDispatcher` directo** (sin LLM, valida la capa BrowserOS):
  - `BrowserOpenTool` → `{'url':'https://example.com/','page':3,'snapshot':'<untrusted> navigated...'}` 448 chars.
  - `BrowserSnapshotTool` → 346 chars `[UNTRUSTED_PAGE_CONTENT]` con `heading "Example Domain"` + `link [ref=e1]`.
  - `BrowserExtractTool` → 422 chars markdown.
  - `screenshot_page(3)` → `36112 bytes image/jpeg` (JPEG q60, 1024x768 default, con `settled` 1.5s). Previamente colgaba 45s cuando BrowserOS tenía `(no open pages)` (sin ventana); reabrir con `open -a BrowserOS https://example.com` devolvió la ventana y el screenshot pasó.
  - `BrowserOS` con `https://mail.google.com` → snapshot del **landing de Gmail** (FAQ "¿Cómo mantiene Gmail la seguridad...", selector de idioma), no el inbox — BrowserOS recién instalado no tiene sesión de Gmail. Gate de inbox requiere login manual una vez.
- **Infra verificada:**
  - `launchctl print gui/$(id -u)/com.jarvis.core` → `state=running pid=94213`, `curl /healthz` → `{"status":"ok","version":"0.1.0"}` (launchd).
  - `ollama serve` vía `brew services` → `listening on 127.0.0.1:11434`, 6 modelos (qwen2.5:3b 1.9G, qwen3-coder:30b 18G, qwen3.6:27b 17G, etc.).
  - `BrowserIntentDetector` (embedder `all-MiniLM-L6-v2`) → `muéstrame el correo` 0.745 is_browser=True, `lee mi correo` 0.679, `abre https://example.com` 0.355 False — con `semantic_browser_intent=True`, `select_modality("muéstrame el correo")` → `supervised_browser` (antes `fast_api` con solo cues).
- **Commits:** `f4de2b6 — fix(browser): MCP dialect auto-detect before tool choice + feat(llm): local Ollama tool-calling`.

## Decisions taken in this session
1. **BrowserOS vía `brew --cask browseros` en vez de `curl` del `.dmg`:** el cask ya envuelve la última `0.47.18` arm64 firmada (Homebrew cask `browseros.rb` → `BrowserOS_v0.47.18_arm64.dmg`), evita descargar + `hdiutil attach` manual, y deja la `.app` en `/Applications` con permisos correctos. Alternativa descartada: `files.browseros.com/download/BrowserOS.dmg` (misma versión, pero sin verificación de cask).
2. **Parchear `session.py` con `_ensure_dialect()` en vez de cambiar el default a `new`:** cambiar el default rompería compatibilidad con instalaciones `old` (Linux AppImage antiguas). Con `ensure`, la primera operación fuerza la conexión y detecta el dialecto real, luego todas eligen bien. Costo: un `await get_session()` extra en la primera operación (una vez por proceso).
3. **Habilitar tool-calling en `OllamaProvider` en vez de exigir cloud para ST-25:** el roadmap asume `opencode-kimi` para tool loop, pero el Mac hub no tenía `OPENCODE_API_KEY` en `.env` y el `OllamaProvider` ignoraba `tools`. Con el parche, `qwen3-coder:30b` local maneja el loop supervisado sin red (D4-limpio) y desbloquea el smoke de navegador en el Mac sin configurar cloud. Cloud sigue siendo opción (cuando haya keys, `tools_chain` puede volver a `opencode-kimi`).
4. **No tocar `fullPage` screenshot:** BrowserOS `fullPage` en `0.47.18` devolvería `no image block` o hang (observado en sesiones previas). Se mantiene JPEG q60 viewport 1024x768 + `JARVIS_BROWSER_SHOT_SETTLE=1.5s` en `session.py:86`. Suficiente para PWA thumbnail; el lightbox muestra el viewport.

## What is NOT done (carry-over)
- **ST-25 gate completo "muéstrame el correo" inbox → requiere login de Gmail en BrowserOS (manual, 1 min):**
  1. Abrir BrowserOS (`open -a BrowserOS`), navegar a `https://mail.google.com`, loguearse con la cuenta del dueño (la misma que usa `jarvis google-auth` para Calendar/Gmail API), verificar que el inbox carga.
  2. Reintentar `uv run jarvis chat --config-router /tmp/test_router.yaml --config-providers /tmp/test_providers.yaml "muéstrame el correo en el navegador"` o vía PWA `http://100.x:8765/app/` (Tailscale) con BrowserOS ya logueado — debe devolver snapshot del inbox (no el landing) + screenshot a PWA (MediaCache).
  3. Validar `KI-45` (retry tras muerte externa): con BrowserOS abierto y usado, cerrarlo a mano (⌘Q o kill) sin reiniciar `jarvis-core`, repetir el turno — debe verse `[browser] MCP transport dead ... reconnecting` y relanzar.
- **Voz ST-26 con mic real (2 min):** `cd apps/tui && uv run jarvis-tui` y decir "hello" (Parakeet `en`, Kokoro `bm_daniel`) — quedó pendiente del handoff `2026-08-22-voice-local.md`. No bloquea ST-25, pero cierra el loop local.
- **PWA sobre Tailscale Serve HTTPS (ST-24 ya pasó, pero re-test con voz local):** verificar `https://100.x.ts.net/app/` con mic del iPhone y lengua `en` (Parakeet) — TTS debe ser `bm_daniel` sin mezclar es/en.
- **Limpieza opcional:** `rm /tmp/test_router.yaml /tmp/test_providers.yaml` (temporales) y `data/stt_models/*.tar.bz2` (465M) si se necesita espacio.
- **Router v2 general (5.0) — siguiente fase grande:** clasificador semántico sembrado con frases reales del dueño (mata `_CHITCHAT_PATTERNS`) + `execution_tiers` (`light:minimax-m3` / `heavy:kimi-k2.6`) cableados en `cli_agent.py`. No iniciado.

## How to retake
1. **Pre-checks Mac hub:**
   ```bash
   launchctl print gui/$(id -u)/com.jarvis.core | grep -E "state|pid"
   curl -s http://127.0.0.1:8765/healthz                          # {"status":"ok"}
   brew services list | grep ollama                               # started
   curl -s http://127.0.0.1:9000/mcp | head -5                     # {"status":"ok",...}
   ls /Applications/BrowserOS.app >/dev/null && echo ".app ok"
   ```
2. **BrowserOS Gmail login (una vez):**
   ```bash
   open -a BrowserOS https://mail.google.com
   # loguearse, verificar inbox
   # en otra terminal, smoke rápido sin LLM:
   cd apps/core && uv run python -c "
   import asyncio
   from jarvis_core.tools.dispatcher import ToolDispatcher
   from jarvis_core.tools.base import ToolContext
   from jarvis_core.tools.builtins.browser import BrowserOpenTool
   from jarvis_core.tools.builtins.browser.session import close_session
   async def main():
       d=ToolDispatcher(); d.register(BrowserOpenTool()); ctx=ToolContext(session_id='t', memory=None)
       print(await d.dispatch('browser_open', {'url':'https://mail.google.com'}, ctx))
       await close_session()
   asyncio.run(main())
   "
   ```
3. **ST-25 smoke con LLM local (sin cloud):**
   ```bash
   cat > /tmp/test_router.yaml <<'YAML'
   classifier: {provider: rule_based}
   providers: {ollama-local: {is_local: true, zero_retention: true, cost_per_1m_tokens: 0}}
   budget: {daily_token_cap: null}
   matrix:
     trivial: {technical-public: [ollama-local], personal-sensitive: [ollama-local], biometric: [ollama-local]}
     standard: {technical-public: [ollama-local], personal-sensitive: [ollama-local], biometric: [ollama-local]}
     hard: {technical-public: [ollama-local], personal-sensitive: [ollama-local], biometric: [ollama-local]}
   tools_chain: [ollama-local]
   modality: {supervised_browser_enabled: true, browser_cues: []}
   YAML
   cat > /tmp/test_providers.yaml <<'YAML'
   providers: {ollama-local: {kind: ollama, base_url: http://localhost:11434, default_model: qwen3-coder:30b}}
   default: ollama-local
   YAML
   cd apps/core && uv run jarvis chat --config-router /tmp/test_router.yaml --config-providers /tmp/test_providers.yaml "abre https://mail.google.com en el navegador"
   # debe abrir Gmail y devolver snapshot del inbox (no el landing)
   ```
4. **ST-25 smoke con PWA (iPhone en tailnet):** abrir `https://<100.x>.ts.net/app/` o `http://100.x:8765/app/`, decir "muéstrame el correo en el navegador" con BrowserOS logueado y cerrado al empezar — gate: (a) BrowserOS auto-lanza, (b) screenshot del inbox llega a la PWA.
5. **ST-26 mic (2 min):** `cd apps/tui && uv run jarvis-tui` → "hello Jarvis" → `TIMING stt~0.07-0.3s` + voz `bm_daniel`.
6. **Router v2:** ver `docs/roadmap.md:749` — sembrar dataset `data/` con frases reales, entrenar kNN, cablear `execution_tiers` en `cli_agent.py:151`.

## Risks / surprises
- **MCP sin ventana = screenshot hang + `No browser window available`:** BrowserOS en macOS puede quedarse sin ventana (usuario cierra la ventana pero la app sigue). `tabs {action:"new"}` falla `CDP error: No browser window available` y `screenshot` cuelga 45s. Reabrir con `open -a BrowserOS https://example.com` recrea la ventana y todo vuelve. El auto-launch de `session.py` (`_ensure_browseros_running`) solo lanza el binario si no hay proceso, no si hay proceso sin ventana — considerar mejorar a futuro.
- **Ollama `qwen2.5:3b` phantom tool call:** con el persona completo, `qwen2.5:3b` emitió `<tool_call>{"name":"web_fetch"...}` en texto y agotó 5 rounds, en vez de `tool_calls` estructurado. `qwen3-coder:30b` (tool-specialized) sí usó el loop supervisado correctamente. Para ST-25 local, usar 30b o 27b, no 3b.
- **`uv run jarvis chat` con `opencode-fast` sin `OPENCODE_API_KEY`:** falla `LLMProviderError: provider 'opencode-fast' has no api_key` antes de aplicar el override `@ollama-local/...` (el override se aplica después de `classify_and_get_provider`). Con `test_router.yaml` que solo lista `ollama-local` se evita. No es bug, es diseño: el override es post-routing.
- **`BrowserOS Helper (Renderer)` y `browseros_server` (Rust):** `lsof` mostró `BrowserOS` escuchando en `*:9000` y `browseros_server` en `*:9200` — dos servidores. El MCP de Jarvis usa `:9000`; `:9200` es el BrowserOS Server para el agente interno del navegador (no afecta a Jarvis).
- **`tccutil` / Screen Recording:** en macOS 14+, el screenshot vía CDP no requiere permiso extra de Screen Recording (nuestro screenshot 36kB pasó sin pedirlo). Si en algún Mac lo pide, aparecerá en `Ajustes → Privacidad → Grabación de pantalla` → habilitar `BrowserOS`.

## Tests / validation status
- Unit: `core` browser 70 passed, `llm` 5 passed → `90 llm+browser` verdes; `ollama_provider` 5 passed con nuevo path de tools; `ruff` + `mypy --strict` limpios en ambos archivos.
- Integration: `Parakeet`/`Kokoro`/`VAD`/`Turn` siguen verdes (`test_stt_parakeet` 16, `kokoro` 8, `parakeet_integration` 2 passed → loopback Kokoro→Parakeet exacto).
- Manual smoke:
  - `curl /healthz` 200 via launchd; `BrowserOS` `GET /mcp` 200; `tabs/list` → `[3] https://example.com/`; `snapshot` 346 chars; `read` markdown; `screenshot` 36112 bytes JPEG; `browser_open` vía dispatcher → snapshot inline — todo ✅.
  - `Ollama` `qwen2.5:3b` directo tool → `browser_open {"url":"https://example.com"}` estructurado ✅; `qwen3-coder:30b` vía `Orchestrator` → `abre https://example.com en el navegador` → tool loop → snapshot page 3 ✅.
  - `https://mail.google.com` vía `qwen3-coder:30b` → snapshot del **landing** de Gmail (no inbox) — esperado sin login ✅ (gate de login pendiente).
  - `muéstrame el correo` sin browser cue → detector `is_browser=True 0.745` → `modality=supervised_browser` ✅ (con semantic).
  - PWA y ST-26 mic no re-testeados esta sesión.

## Smoke tests pendientes (gate para avanzar)
- ST-25 — Browser por voz: arranque en frío con BrowserOS cerrado (KI-44/KI-42) (⬜ pending — capa Mac lista, falta login Gmail y re-test con PWA; ver `docs/smoke-test-diary.md:745`).
- ST-26 — Browser por voz: relanzar tras muerte externa de BrowserOS (KI-45) (⬜ pending — mismo).
- ST-26 — TUI/host con mic real en Mac (⬜ smoke 2 min — modelos validados, falta decir "hello" y ver transcript+voz, `docs/sessions/2026-08-22-voice-local.md:42`).
- ST-10 — Ambient con BlackHole loopback (⬜ optional — requiere `brew install blackhole-2ch`).
- ST-21 — Gateway desde tailnet (✅ 2026-07-03), ST-22 PWA pairing (✅ 2026-07-03) — no re-test.

## Token / time budget used
~1.8h. Instalación `brew --cask browseros` 0.47.18 + `lsof/curl` MCP + fix `session.py` dialect (7 funciones) + patch `ollama_provider.py` tool-calling (2 helpers) + 6 smokes (dispatcher, snapshot, screenshot, Gmail landing, Ollama directo, Orchestrator local 30b) + `70 browser` + `5 ollama` tests + commit.

