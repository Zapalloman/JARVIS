# Session handoff — Fase 6.5 / Portabilidad a macOS

## Date / Date range
`2026-08-11`

## Phase / sub-phase
Fase 6.5 — Portar el stack de desarrollo a macOS (Hub PC → MacBook Pro)

## Goal of this session
Continuar el plan de portabilidad a Mac iniciado la sesión previa (handoff
`2026-08-11-closeout-ki42-tool-loop-instrumentation.md`, línea "next: portar a Mac").
Objetivo: que el desarrollo diario de Jarvis corra nativo en macOS (arm64) sin
depender del Hub PC, y validar el stack completo (core + host-client + TUI + LLM local).

## What was done
- **Commit/push pendiente cerrado**: `08b65c8 — feat(tools): instrument tool-loop
  args/result for KI-42 diagnostics` (KI-42 instrumentation + ST-25/ST-26 docs,
  handoff 14ª). Pusheado a `main`.
- **Verificación de portabilidad del código (los tres apps sincronizan y pasan en
  macOS arm64 / Python 3.12 via uv):**
  - `apps/core`: `uv sync --extra dev` OK + `uv run pytest -q` → **869 passed**.
    `uv run jarvis-core` arranca, `GET /healthz` → `200 {"status":"ok"}`.
    Auth del gateway responde (sin token y con token → 404 en `/v1/models` que no
    existe; `/openapi.json` 200). Los 4 warnings de ruff restantes son preexistentes
    (SIM905 en `stt/language.py`, ASYNC240 en `tools/opensearch.py`) — no bloquean.
    `src/jarvis_core/orchestrator.py` pasa ruff limpio.
  - `apps/host-client`: `uv sync --extra dev` OK + pytest → **164 passed**.
    sounddevice enumera los 3 dispositivos CoreAudio del Mac (mic zapallo, mic
    MacBook Pro, bocinas MacBook Pro) → el audio ya es usable sin cambios.
  - `apps/tui`: `uv sync --extra dev` OK + pytest → **111 passed**. `jarvis-tui`
    arranca contra el backend local y renderiza la UI completa ("esperando
    instrucciones, señor", panel de estado, `voz ◌ apagado`).
  - **Total: 1144 tests verdes en macOS.**
- **`.env` de desarrollo creado en Mac** (gitignored — verificado con
  `git check-ignore`): `JARVIS_HOST/127.0.0.1`, `JARVIS_PORT/8765`,
  `JARVIS_LOG_LEVEL/INFO`, `JARVIS_MASTER_KEY` (generada `token_urlsafe(48)`),
  `JARVIS_STRICT_LOCAL_FOR_PERSONAL=true`.
- **Infra de sistema instalada** (Homebrew, decisión del usuario):
  - `brew install ffmpeg` → ffmpeg 9.0 en `/opt/homebrew/bin`.
  - `brew install ollama` + `brew services start ollama` → API en
    `http://localhost:11434` (200).
  - `ollama pull qwen2.5:3b` (1.9 GB, el default de `config/providers.yaml`) +
    `ollama pull qwen2.5-coder:1.5b` (986 MB, extra).
- **Smoke LLM local OK**: `uv run jarvis-llm-smoke --provider ollama-local
  "di hola en una palabra"` → `ollama-local / qwen2.5:3b (prompt=35, completion=2) / Hola`.

## Decisions taken in this session
1. **El código no requiere cambios para portar** — la capa de integración
   (browser/audio/launchd) es la que se adapta, como preveía el handoff anterior.
   No se tocó código de integración todavía; se validó primero que el runtime
   nativo funciona. (Tradeoff: los fixes de integración quedan para la siguiente
   fase; a cambio no introducimos cambios especulativos en Mac sin validar el
   core primero.)
2. **El provider local usa `qwen2.5:3b`** (default de `config/providers.yaml`),
   descargado vía `ollama pull`. `qwen2.5-coder:1.5b` es extra opcional (agente CLI).
3. **`.env` local a Mac** separado del del Hub: los dispositivos de audio del Mac
   se nombran distinto que PipeWire en Linux, así que `JARVIS_MIC_DEVICE` /
   `JARVIS_SPEAKER_DEVICE` se dejarán sin fijar (usar default del sistema) o se
   fijarán por substring del nombre CoreAudio (recomendado: 'MacBook Pro').
4. **Ollama como service de Homebrew** (arranca en login) — la alternativa era
   `ollama serve` manual; se eligió brew services por paridad con systemd.

## What is NOT done (carry-over)
- **Capa de integración macOS** (la pieza que falta para voz + browser + auto-start
  en Mac). Pendiente concreto, por orden de impacto:
  1. **BrowserOS en Mac** — el core detecta el binario vía `_BIN_CANDIDATES`
     AppImage-only (Linux). En Mac no hay BrowserOS build; decidir: (a) correr
     BrowserOS en el Hub y apuntar `JARVIS_BROWSEROS_MCP_URL` al Hub por Tailscale,
     o (b) esperar build de BrowserOS para macOS. Recomendación: (a).
  2. **`app_launch` en Mac** — `_MAC_OVERRIDES` ya existe pero sin entradas reales;
     añadir mapeos `open -a` / `open <app>://` y tests (ver KI-45).
  3. **Autostart** — `scripts/install-systemd.sh` es Linux-only; crear
     `scripts/install-macos.sh` con launchd LaunchAgent para `jarvis-core`
     (RunAtLoad + KeepAlive).
  4. **Audio loopback para ambient mode** — `AmbientCapture.find_monitor_device()`
     busca "monitor" en el nombre (PipeWire). En macOS CoreAudio no hay monitor
     virtual; decidir: BlackHole/loopback virtual device o solo mic. No bloquea el
     desarrollo diario (voz normal ya funciona).
- **Voz end-to-end en Mac sin validar**: STT/TTS de `[audio]` extra no instalado en
  el venv del Mac (`uv sync --extra audio` + modelos Kokoro/parakeet no descargados).
  El stack de texto + LLM local + TUI está validado; la voz requiere el siguiente
  ciclo (instalar extra audio + descargar modelos).
- **Hub PC**: cerrar smoke test del hub (ST-25/ST-26 pendientes según
  `docs/smoke-test-diary.md`) sigue abierto — no bloqueado por esta fase.

## How to retake
1. Para desarrollo diario en Mac:
   ```
   brew services start ollama        # ya en login, verificar con `ollama list`
   cd apps/core && uv run jarvis-core # backend en 127.0.0.1:8765
   cd apps/tui && uv run jarvis-tui   # UI en otra terminal
   ```
2. Para la capa de integración (próxima sub-fase): empezar por
   `apps/core/src/jarvis_core/os_tools/` — revisar `_BIN_CANDIDATES` (browser),
   `app_launch` `_MAC_OVERRIDES` (KI-45), y `scripts/` (launchd vs systemd).
3. Para voz en Mac: `cd apps/core && uv sync --extra audio` + seguir las secciones
   del `.env.example` para Kokoro/parakeet (descargar modelos a `data/`).
4. Confirmar con el usuario qué sub-fase de integración priorizar (recomendado:
   browser vía Hub por Tailscale → app_launch → launchd).

## Risks / surprises
- **ffmpeg no venía con el sistema** — el voice stack lo requiere para transcodificar
  (browser ingest, EdgeTTS MP3→WAV). Ya instalado; cualquier Mac nuevo necesitará
  `brew install ffmpeg`.
- **`timeout` de GNU no existe en macOS** (zsh: `command not found: timeout`).
  Usar `gtimeout` (coreutils) o `sleep N & pkill` en scripts de prueba.
- **El provider registry no expone "ollama" como nombre** — es `ollama-local`
  (kind `ollama`). `jarvis-llm-smoke --provider ollama` da `unknown provider`.
- **`/v1/models` no existe en el API del gateway** (404) — no usar ese path para
  health; usar `/healthz` (200) y `/openapi.json`.
- **Los 4 warnings ruff son de delta de versión** (SIM905 list-literal, ASYNC240
  trio) en código preexistente del Hub — no fueron introducidos por esta fase y no
  bloquean (`ruff check` en el archivo tocado pasa limpio).
- **Primer pull del modelo tardó ~1 min** (1.9 GB); modela tiempos de setup en una
  máquina nueva.

## Tests / validation status
- Unit: **1144 passed** (core 869, host-client 164, tui 111) — macOS arm64.
- Integration: backend `healthz` 200; TUI conecta y renderiza contra el backend.
- Manual smoke: LLM local `ollama-local/qwen2.5:3b` responde "Hola" (prompt=35,
  completion=2). Ollama service activo. ffmpeg 9.0 en PATH.

## Smoke tests pendientes (gate para avanzar)
- ST-25 — BrowserOS abre gmail y lee correo (⬜ pending — sin BrowserOS en Mac;
  decisión de integración pendiente, ver carry-over #1).
- ST-26 — TUI con voz end-to-end (⬜ pending — requiere extra `audio` + modelos
  locales, ver carry-over).
- ST-23/ST-24 (Hub) — estado según `docs/smoke-test-diary.md`, sin cambios.

> Si la próxima sub-fase es la capa de integración macOS, ST-25 no puede pasar en
> el Mac hasta decidir el transporte de browser (recomendado: BrowserOS en Hub +
> Tailscale).

## Token / time budget used
~2.5h. Mayormente verificación (sync de 3 venvs, pytest ~25s cada uno, arranque
backend/TUI) + instalación de infra (ffmpeg, ollama, modelos ~3 GB) + este handoff.
