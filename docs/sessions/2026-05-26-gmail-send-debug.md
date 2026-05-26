# Session handoff — Phase 3d.2 Gmail + envío end-to-end (debug)

## Date
`2026-05-26`

## TL;DR
**Phase 3d.2 (Gmail) está implementada y el backend de envío FUNCIONA** (verificado
2 veces: envío directo + tool-loop por CLI). Quedó **un bug abierto solo en el TUI**:
al pedir enviar un correo, a veces sale "No puedo enviar correos sin la configuración
adecuada de Google" **sin compuerta de confirmación** y no envía. Diagnóstico fuerte:
**el modelo (Scout) no llama la tool de forma fiable en el path de streaming** (KI-12),
y/o el **proceso del TUI no se reinició** con el código nuevo. Ver "Bug abierto" abajo.

## Qué se hizo esta sesión (commits, más reciente primero)
- `bf0ad3d` fix(gmail): descripciones send/draft más claras (Scout creaba `gmail_draft`
  → borradores que NO llegan a la bandeja; por eso "no llegaba nada").
- `58a3459` feat(tui): **consentimiento de tool recordado** — confirmas una tool
  sensible UNA vez (`y`), se guarda en `data/consent.json`, no vuelve a preguntar.
  (Elección del usuario sobre el gate por-llamada.)
- `7243870` test(tui): **pilot tests** que prueban que la compuerta resuelve con `y`/`n`
  tipeado en el harness real de Textual → **la compuerta funciona en el código actual**.
- `02e5674` fix(tui): matching tolerante sí/no (acepta "Sí.", "sí claro", voz).
- `8cd7c16` fix(tui): **la compuerta sobrevive al modo voz** — antes el watcher de voz
  reenviaba transcripts a `_send_message` (`@work(exclusive=True)`) y **cancelaba** el
  worker que sostenía la compuerta. Ahora `_consume_for_pending_confirm` consume el input
  mientras hay confirmación pendiente (KI-16).
- `9d7d2a4` fix(router): **clasificador** — nouns de productividad (correo/email/calendario/…)
  + matching insensible a acentos/clíticos → `needs_action_tool`. Antes "envíame"≠"envía"
  → caía en chat puro SIN tools → el modelo alucinaba "enviado".
- `b8f5d06` fix(google): `execute_request()` traduce `HttpError` (API deshabilitada,
  token expirado) a un `GoogleAuthError`/`ToolError` legible (antes el 403 crudo se
  propagaba y el modelo improvisaba). Aplicado a Gmail y Calendar.
- `c7d6ffd` feat(core): `JARVIS_OWNER_EMAIL` inyectado en la persona → "a mí mismo"
  resuelve a la dirección real (antes ponía un placeholder inválido).
- `fb3f55d` docs(roadmap): **Phase 3g — execution modality routing** (fast-API /
  supervised-browser visible / web). Pedido del usuario.
- `570a3fe` feat: **consentimiento de routing persistido** (personal-sensitive→nube):
  se pide UNA vez, se recuerda en `data/consent.json` (KI-15).
- `da0fc3b` feat(core): **Phase 3d.2 — Gmail tools** (search/read/draft/send), 4 tools,
  scopes `gmail.readonly`+`gmail.compose`, `<untrusted>` wrapping. Ver
  `2026-05-26-phase-3d2-gmail.md`.

## Estado verificado (qué SÍ funciona)
- **Token Google**: tiene scopes Gmail (readonly+compose). API Gmail **habilitada** en el
  proyecto GCP (verificado con getProfile read-only).
- **Backend de envío**: `GmailClient.send_message` envió un correo real (id `19e631fb…`).
- **Tool-loop por CLI**: `echo y | uv run jarvis "envíame un correo de prueba a mí mismo"`
  → el modelo llamó `gmail_send` con args correctos → confirmó → **"Se ha enviado un correo
  de prueba"**. (Provider: groq-fast / llama-4-scout.)
- **Compuerta del TUI**: pilot tests (`apps/tui/tests/test_confirm_gate.py`) prueban que
  `_tui_confirm` + tipear `y` resuelve True; consentimiento recordado salta el prompt.
- **Clasificador**: "envíame/búscame/escríbeme un correo" → `needs_action_tool=True`.
- Tests: core **589 passed**, TUI **98 passed**, ruff+mypy limpios (salvo 2 mypy
  pre-existentes en `orchestrator.py:509/510/545`, fuera de scope).

## Bug abierto 🔴 — TUI "No puedo enviar" sin compuerta
**Síntoma (captura 2026-05-26):** "envíame un correo de prueba a mí mismo" → Jarvis:
"Lo siento, señor. No puedo enviar correos electrónicos sin la configuración adecuada de
Google." **Sin compuerta, sin tool call, no envía.**

**Lo que NO es** (descartado con evidencia): no es el token, ni la API (habilitada), ni el
backend (envía), ni la compuerta (los pilot tests pasan), ni el clasificador (rutea a tools).

**Hipótesis ordenadas por probabilidad:**
1. **Proceso del TUI no reiniciado** (código viejo). El comportamiento es idéntico al de
   antes de los fixes. → `pkill -f jarvis-tui` y relanzar. **Verificar PRIMERO.**
2. **Scout no llama la tool en streaming** (KI-12): en `_run_tool_loop` round 1 el modelo
   devuelve `content="no puedo…"` con `tool_calls=[]` → el loop retorna ese texto sin
   compuerta. Es una alucinación de refusal del modelo (no sabe que está configurado).
3. El turno no entra a `_tool_aware_stream` (clasificación en el proceso vivo difiere).

**Plan de diagnóstico (primera acción próxima sesión):**
1. `pkill -f jarvis-tui`; relanzar; reintentar. Si ahora sale la compuerta → era (1).
2. Si persiste: añadir logging temporal en `orchestrator.begin_stream` y `_run_tool_loop`
   (ya hay `_log.info` de "stream action turn" y "tool-loop round … tool_calls=N"). Correr
   el TUI con `JARVIS_LOG_LEVEL=DEBUG` y leer: ¿clasifica `needs_action_tool=True`? ¿entra a
   `_tool_aware_stream`? ¿el round 1 trae `tool_calls` o solo el texto "no puedo"?
   - Si `tool_calls=0` → es Scout rehusando (hipótesis 2). Fix: persona del tool-loop debe
     decirle que las tools Google YA están configuradas y que NO debe rehusar por
     "configuración"; o forzar la tool cuando la intención es clara; o usar un modelo más
     fiable para el tool-loop (la idea original del bridge / Phase 3g supervised).
   - Si `needs_action_tool=False` → revisar el clasificador en el proceso vivo.
3. Recordatorio: `gmail_draft` crea borradores que NO llegan a la bandeja — revisar carpeta
   *Borradores* de Gmail (quedaron varios de los intentos). `bf0ad3d` debería empujar a send.

## Cómo probar (cuando retomes)
> **Importante (auditado 2026-05-26):** el comando CLI `jarvis` es el entry point del
> paquete **jarvis-core** (`apps/core/pyproject.toml [project.scripts]`). **Córrelo desde
> `apps/core`.** `apps/tui` solo define `jarvis-tui`; `uv run jarvis` desde `apps/tui` no es
> fiable (depende de un artefacto transitivo en su venv) — el usuario confirmó que ahí falla
> y en `apps/core` funciona. El TUI se lanza con `jarvis-tui`; la CLI con `jarvis` desde core.

```bash
pkill -f jarvis-tui
cd apps/tui && uv run jarvis-tui            # TUI: o JARVIS_LOG_LEVEL=DEBUG uv run jarvis-tui
# "envíame un correo de prueba a mí mismo" → debería salir compuerta gmail_send → y → envía

# Alternativa CLI que YA funciona (verificada) — SIEMPRE desde apps/core:
cd apps/core && echo y | uv run jarvis "envíame un correo de prueba a mí mismo"
```

## .env relevante (ya configurado en este hub)
- `JARVIS_SPEAKER_DEVICE=10` (pulse; antes 14 inexistente → audio mudo, ya arreglado).
- `JARVIS_OWNER_EMAIL=javierfariascarcamo.jfc@gmail.com`.
- `JARVIS_STRICT_LOCAL_FOR_PERSONAL=false` (+ consentimiento recordado en `data/consent.json`).

## Próximos pasos (roadmap)
- **Cerrar el bug del TUI** (arriba) — único pendiente real de 3d.2.
- **Phase 3d.3 — Drive** (`drive_search`/`drive_read`).
- **Phase 5.0 Router v2** / **Phase 3g** (modalidad de ejecución, navegador visible) —
  el usuario quiere: acción rápida por API vs navegador supervisado para lo importante.
- KI-12 (fiabilidad de tool-calling de Scout) es la raíz del bug abierto — candidato fuerte.
