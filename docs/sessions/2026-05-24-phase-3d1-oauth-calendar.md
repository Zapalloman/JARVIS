# Session handoff — Phase 3d.1: OAuth foundation + Google Calendar

## Date
`2026-05-24`

## Phase / sub-phase
- **Phase 3d.1 ✅** (3d se partió por tamaño: 3d.1 Calendar, 3d.2 Gmail, 3d.3 Drive)
- Es la primera rebanada de **Phase 3d — Productividad**.

## Goal
Dar a Jarvis acceso a Google Calendar (leer + crear eventos) con una fundación
OAuth reutilizable, eligiendo el camino más fácil de setear para un usuario de
un proyecto open-source **sin** sacrificar privacidad (ADR 0004).

## Decisión de arquitectura (tomada con el usuario)
- **Nativo: Google APIs + OAuth local**, no MCP (no existe infra) ni delegar a
  opencode (pasaría datos personales por un tercero → choca D4).
- El roadmap decía "existing MCP connectors" pero **no había ninguna infra MCP**
  ni deps de Google en el repo — se construyó desde cero.
- En open-source no se puede shippear un client secret compartido, así que cada
  usuario crea su **OAuth client "desktop"** una vez (modelo rclone/gcalcli).
  Se suaviza con el comando `jarvis google-auth` + guía paso a paso.

## What was done (commit `c4efde4`)
- **`integrations/google/auth.py`**: `run_oauth_flow` (InstalledAppFlow, consent
  una vez) + `load_credentials` (carga/refresca token, error claro si falta) +
  `build_service`. Imports de Google **lazy** (core funciona sin el extra).
- **`integrations/google/calendar.py`**: `CalendarClient` con `service`
  inyectable (tests sin red) — `list_events` / `create_event` sobre Calendar v3.
- **`tools/builtins/google_calendar.py`**:
  - `calendar_list_events` (**safe**, read-only).
  - `calendar_create_event` (**confirm** — gated por el flujo de consentimiento).
- Registradas en el dispatcher del **CLI** (`_build_dispatcher`) y en el **boot
  del TUI** (donde el usuario interactúa). Surfacean un `ToolError` con el comando
  exacto (`jarvis google-auth`) si no está configurado.
- **CLI `jarvis google-auth`** para el consentimiento de una vez.
- **Config**: `google_credentials_path` / `google_token_path` (default bajo
  `secrets/`, gitignored; alias `JARVIS_GOOGLE_CREDENTIALS` / `_TOKEN`).
- **Deps**: extra opcional `google` en `apps/core/pyproject.toml` + overrides de
  mypy para las libs sin stubs.
- **Docs**: `docs/setup/google-integration.md` (setup GCP paso a paso + privacidad).

## Exit criteria — estado
- [x] Tools registradas y disponibles (CLI + TUI).
- [x] `calendar_create_event` exige confirmación (sensitivity=`confirm`, gated).
- [x] `calendar_list_events` read-only (`safe`).
- [x] Tests verdes con Google mockeado (9 nuevos).
- [x] Docs de setup escritas.
- [x] Sin secretos en el repo (`secrets/` gitignored; pre-commit no-secrets verde).
- [x] **Verificación live ✅ (2026-05-24)** — el usuario creó su OAuth desktop
  client, corrió `jarvis google-auth` (tras agregarse como test user en el consent
  screen) y se probó contra su calendario real: `list_events` leyó 5 eventos;
  `create_event` creó "Prueba Jarvis" 2026-05-25 15:00 (America/Santiago).

## Tests
- Core: **551 passed**, 4 skipped (+9 de Calendar). ruff + mypy limpios en lo nuevo.
- TUI: **81 passed** (boot registra las 2 tools).
- Pre-existentes fuera de scope (no tocados): mypy en `orchestrator.py` (2),
  ruff RUF en `coding_agent/` (2). No bloquean (pre-commit chequea staged).

## How to retake / probar live
```bash
cd apps/core && uv sync --extra google      # instalar libs de Google
# 1) Crear OAuth client desktop en Google Cloud → secrets/google_credentials.json
#    (guía: docs/setup/google-integration.md)
uv run jarvis google-auth                    # consentimiento una vez
uv run jarvis "lista mis próximos eventos"   # calendar_list_events
uv run jarvis "agéndame dentista mañana 3pm" # calendar_create_event (pide confirmar)
```

## What is NOT done (carry-over)
- **Verificación live** de Calendar (setup del usuario, arriba).
- **Phase 3d.2 — Gmail**: `gmail_search`/`gmail_read` (read, personal-sensitive),
  `gmail_send`/`gmail_draft` (confirm/dangerous). Reusa la fundación OAuth (sumar
  scopes de Gmail → re-correr `google-auth`).
- **Phase 3d.3 — Drive**: `drive_search`/`drive_read`.
- Hardening opcional: cifrar el token en reposo con `MemoryCipher` (hoy queda en
  `secrets/` gitignored en claro).

## Next sub-phase
**3d.2 — Gmail** (o verificación live de 3d.1 primero).
