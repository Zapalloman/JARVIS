# Session handoff — Phase 3d.3 Drive + cierre de 3d (Google integrations)

## Date
`2026-05-26`

## Phase / sub-phase
`Phase 3d.3 — Google Drive (read-only)` + fixes de robustez sobre 3d.2 (Gmail).

## Goal of this session
Retomar el bug abierto del TUF (KI-17, gmail_send no enviaba) y avanzar a la
siguiente fase del roadmap (3d.3 Drive). Resultó en: cerrar KI-17, implementar
Drive, y arreglar en vivo dos problemas de UX/robustez que aparecieron al probar.

## What was done
Rama: **`fix/ki17-tui-google-extra`** (4 commits, NO mergeada a main — pendiente revisión del usuario).

- `2d62ec5` **fix(tui): `jarvis-core[google]`** — **root cause de KI-17**: el venv de
  `apps/tui` no tenía el extra `google`, así que `gmail_send` lanzaba `GoogleAuthError`
  ("Falta la dependencia de Google") → Scout veía el error y rehusaba. El CLI funcionaba
  porque corre desde el venv de `apps/core` (que sí lo trae). Verificado: envío real desde
  el venv del TUI (id `19e6641c…`). También: `main._configure_logging` ahora respeta
  `JARVIS_LOG_LEVEL` (antes forzaba INFO y ocultaba el error de la tool).
- `a940695` **feat(core): Phase 3d.3 — Drive** — `drive_search` + `drive_read` (read-only,
  scope `drive.readonly`). `DriveClient` espeja `GmailClient`. `drive_read` exporta
  Docs/Sheets/Slides a texto/CSV, lee `text/*` inline (truncado 20k), binarios (PDF/img) →
  metadata + nota. Tools `safe`; nombres+contenido en `<untrusted>`. Clasificador: nouns de
  Drive. Registrado en CLI+TUI. 12 tests.
- `dca6907` **fix(persona): anti-fabricación** — regla en `OPERATING_PRINCIPLES` +
  `CHAT_ONLY_GUIDANCE`: el modelo NO inventa contenido de archivos/correos/docs que no leyó;
  dice "necesito leerlo primero". Verificado en vivo 3/3 con el caso del CV (antes: "empresa
  XXX"; ahora: "necesito leer el archivo"). 2 tests.
- `b0a6424` **fix(drive+orchestrator): leer por nombre + recuperar tool calls malformadas** —
  `drive_read` acepta `name` (no solo `file_id`): busca+lee la mejor coincidencia en un paso
  (voz-friendly). `_chat_with_tool_retry` en el orquestador: ante un 400 `tool_use_failed`
  (Scout malforma la tool call) reintenta 1 vez y luego cae a prosa sin tools — nunca un 400
  crudo al usuario. 5 tests.

Docs: `docs/known-issues.md` actualizado (KI-17✅, KI-22✅, KI-18/19/20/21 nuevos);
`docs/roadmap.md` (3d.3 marcado done). Memoria: `project_per_app_venvs_extras.md`.

## Decisions taken in this session
- **Drive read-only** (scope `drive.readonly`), no escritura. Alineado con roadmap 3d.3.
- **`drive_read`: export texto + metadata**, sin extracción de PDF/DOCX (decisión del usuario).
  Luego se añadió lectura **por nombre** porque el ID exacto es inviable por voz.
- **Anti-alucinación primero** (elección del usuario): mitigar el síntoma peligroso (inventar
  contenido) antes que arreglar el routing profundo (KI-20) o añadir extracción (KI-21).
- KI-17 NO era "proceso viejo" (hipótesis del handoff anterior, falsa); el log probó que la
  tool sí se llamaba. Root-cause real: venv sin el extra.

## What is NOT done (carry-over)
- **Rama sin mergear:** `fix/ki17-tui-google-extra` (4 commits). Falta decisión del usuario
  (merge a main / PR). Regla del repo: no auto-merge.
- **KI-20 🔴 (Alta) — routing de confirmaciones "sí":** un "sí" tras una acción propuesta cae
  a chat puro (clasificador stateless) y no reentra al tool-loop. Mitigado el síntoma
  (anti-fabricación) pero el routing en sí es para **Router v2 (Phase 5.0)**.
- **KI-21 🟡 (Media) — extracción de PDF/DOCX en `drive_read`:** hoy solo metadata para
  binarios. Añadir `pypdf`/`python-docx` al extra `google` si se quiere resumir CVs/PDFs.
- **KI-18 🟡 — `recall` no recupera bien.** Revisar embeddings (Stub vs real en TUI),
  top_k/umbral. Fase propia.
- **KI-19 🟡 — STT escribe mal cuerpos de correo.** Calidad de STT; ver [[KI-11]].

## How to retake
1. `git checkout fix/ki17-tui-google-extra` (o decidir merge a main).
2. Leer `docs/known-issues.md` (KI-18/19/20/21 abiertos) y este handoff.
3. **Acción del usuario pendiente:** habilitó la API de Drive en GCP y re-autenticó
   (`jarvis google-auth`) — token ya tiene `drive.readonly`. Si se cambia algún scope más,
   re-autenticar de nuevo.
4. Elegir siguiente frente con el usuario: **3g (modalidad de ejecución)**, **5.0 (Router v2,
   engloba KI-20)**, o atacar **KI-18 (recall)** / **KI-21 (extracción PDF)**.
5. Relanzar el TUI siempre tras cambios de código: `pkill -f jarvis-tui; cd apps/tui && uv run jarvis-tui`.

## Risks / surprises
- **Venvs por-app independientes:** "funciona en el CLI" ≠ "funciona en el TUI". Cada app debe
  declarar los extras de `jarvis-core` (memoria `project_per_app_venvs_extras.md`). Drive ya
  usa el mismo extra `[google]`, así que no recae.
- **Scout (groq-fast) inestable en tool-calling:** malforma tool calls (file_id como objeto),
  encadena search→read mal, y a veces rehúsa/aluciona. Mitigado por reintento + leer-por-nombre
  + anti-fabricación, pero es la raíz recurrente (clase KI-12). Router v2 / bridge sigue siendo
  la solución de fondo.
- **`_configure_logging` forzaba INFO** y ocultó el diagnóstico de KI-17 ~1 sesión. Ya arreglado.

## Tests / validation status
- Unit: **core 608 passed, 4 skipped; TUI 98 passed**. ruff limpio. mypy: 3 errores
  pre-existentes en `orchestrator.py` (`_run_bridge_tool_turn`), ninguno nuevo.
- Manual smoke (TUI, verificado por el usuario):
  - `gmail_send` "envíame un correo de prueba" → **envía** ✅
  - `gmail_search` → lista correos reales ✅
  - `drive_search` "carpeta de ingeniería de software" → lista archivos ✅ (tras habilitar API Drive)
  - `drive_read` por nombre del CV (PDF/DOCX) → "lo encontré pero no puedo leerlo" ✅ (sin alucinar)
- Repro en vivo (anti-fabricación): 3/3 "sí" → "necesito leer el archivo" (no inventa).

## Smoke tests pendientes (gate para avanzar)
- Ninguno bloqueante para cerrar 3d. Para 3d.3 considerar registrar en
  `docs/smoke-test-diary.md`: `- ST-XX — drive_search+read por nombre en TUI (✅ passed 2026-05-26)`.

## Token / time budget used
~1 sesión larga (retake + KI-17 + 3d.3 + 2 rondas de fixes en vivo). Varias verificaciones en
vivo contra groq y Drive reales.
