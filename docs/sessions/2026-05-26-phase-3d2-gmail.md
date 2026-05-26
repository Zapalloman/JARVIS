# Session handoff — Phase 3d.2: Gmail

## Date
`2026-05-26`

## Phase / sub-phase
- **Phase 3d.2 ✅** — segunda rebanada de **Phase 3d — Productividad**
  (3d.1 Calendar ✅, 3d.2 Gmail ✅, 3d.3 Drive pendiente).

## Goal
Dar a Jarvis acceso a Gmail (buscar/leer/borrador/enviar) reusando la fundación
OAuth de 3d.1, con el set de scopes más restrictivo posible y tratando el
contenido de los correos como untrusted (anti-prompt-injection).

## Decisiones (tomadas con el usuario)
- **Scopes mínimos**: `gmail.readonly` (search/read) + `gmail.compose`
  (drafts **y** send — compose subsume `gmail.send`, no se pide aparte). No se
  pide modify/delete/labels/settings. Cambiar `DEFAULT_SCOPES` invalida el token
  → el usuario re-corre `jarvis google-auth`.
- **Los 4 tools en una sola rebanada** (search/read/send/draft).
- **Gap de routing diferido a Phase 5 (Router v2)** — ver carry-over abajo.

## What was done
- **`integrations/google/gmail.py`**: `GmailClient` con `service` inyectable
  (tests sin red). `search_messages` (list + get-metadata por hit), `read_message`
  (walk de payload → text/plain, fallback a snippet; nunca sirve HTML crudo),
  `send_message` y `create_draft` (MIME con stdlib `email` → base64url). Imports
  de Google **lazy**, igual que `auth.py`/`calendar.py`.
- **`tools/builtins/google_gmail.py`**: `GmailSearchTool` (`safe`), `GmailReadTool`
  (`safe`), `GmailDraftTool` (`confirm`), `GmailSendTool` (`dangerous`). Todo campo
  de texto controlado por el remitente (from/subject/snippet/body) se envuelve en
  `<untrusted>` (CLAUDE.md regla 3 / ADR 0011). `GoogleAuthError` → `ToolError` con
  el comando exacto (`jarvis google-auth`).
- **Scopes**: añadidos a `DEFAULT_SCOPES` en `auth.py` (+comentario).
- **Registro**: CLI (`_build_dispatcher`) y boot del TUI (`app.py`), tras Calendar.
- **Export**: `tools/builtins/__init__.py` (+4 nombres) + imports en cli.py/app.py.
- **Docs**: `docs/setup/google-integration.md` (Gmail API, re-consent, ejemplos,
  nota de scopes y de untrusted).

## Exit criteria — estado
- [x] 4 tools implementadas, registradas (CLI + TUI).
- [x] Sensitivities correctas (safe/safe/confirm/dangerous).
- [x] Cuerpos/asuntos/remitentes envueltos en `<untrusted>`.
- [x] Scopes mínimos (`readonly` + `compose`).
- [x] 13 tests nuevos verdes (Gmail mockeado), ruff + mypy limpios en lo nuevo.
- [x] Docs de setup actualizadas.
- [ ] **Verificación live pendiente del usuario** (re-correr `google-auth`).

## Tests
- Core: **565 passed**, 4 skipped (+13 de Gmail). TUI: **81 passed**.
- ruff + mypy limpios en `gmail.py`, `google_gmail.py`, test, `cli.py`.
- Smoke: `_build_dispatcher` registra las 4 tools (`gmail_search/read/draft/send`).

## How to retake / probar live
```bash
cd apps/core && uv sync --extra google
# Habilitar Gmail API en GCP + re-consentir (scopes cambiaron):
uv run jarvis google-auth
# Frases que SÍ rutean a tools hoy (verbos de acción):
uv run jarvis "lee mi último correo"          # → gmail_read (necesita id; pídelo vía search)
uv run jarvis "envía un correo a X sobre Y"   # → gmail_send (pide confirmar)
uv run jarvis "crea un borrador a X"          # → gmail_draft (pide confirmar)
# Vía --bridge se exponen todas las tools sin depender de los flags del clasificador:
uv run jarvis --bridge "busca correos del banco sin leer"
```

## Carry-over (importante)
- **Gap de routing del clasificador (cross-cutting, → Phase 5 Router v2).** El
  `RuleBasedClassifier` no marca `needs_action_tool` para muchas frases naturales
  de productividad, así que no llegan al tool-loop local en el path default:
  - "busca mis correos" → `needs_realtime=True` → delega a opencode (que **no**
    puede leer el Gmail del usuario).
  - "redacta un borrador", "búscame correos" → ambos flags False → chat puro sin tools.
  - Esto **ya afectaba a Calendar** (3d.1): "lista mis próximos eventos" /
    "agéndame..." tampoco disparan tools hoy. No es regresión de Gmail.
  - Verbos de acción ("lee", "envía", "crea") y `--bridge` sí alcanzan las tools.
  - Fix natural en Router v2: nouns de correo/calendario → `needs_action_tool`
    y suprimir `needs_realtime` cuando la consulta es sobre datos personales.
- **Phase 3d.3 — Drive**: `drive_search`/`drive_read` (reusa OAuth + sumar scope).
- Hardening opcional: cifrar el token en reposo (hoy en `secrets/` gitignored en claro).

## Next sub-phase
**3d.3 — Drive**, o verificación live de 3d.2 primero, o arrancar Router v2
(que destraba la usabilidad real de Calendar + Gmail por voz/TUI).
