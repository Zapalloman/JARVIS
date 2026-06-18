# Session handoff — Router v2 sub-fase (a): detector semántico de intención-browser

## Date
2026-06-18

## Phase / sub-phase
**Phase 5.0 — Router v2**, sub-fase **(a)**: detector semántico de intención-browser (resuelve la
*detección* de [[KI-28]]). También: **auto-launch de BrowserOS** y **persona ultra-breve**.

## Goal of this session
Arrancar Router v2 por el corte chico acordado: reemplazar la detección de intención-browser por
substrings (cues) — el agujero de KI-28, dolor #1 de Javier ("no entra al navegador con lenguaje
natural") — con un clasificador semántico sembrado con sus peticiones reales.

## What was done
- **Detector semántico (`apps/core/src/jarvis_core/router/browser_intent.py`, NUEVO):** kNN coseno
  sobre embeddings (`SentenceTransformerEmbedder` de Phase 3e). `predict(text) → (is_browser,
  confidence)`. `make_browser_intent_detector()` → `None` si no hay `sentence_transformers`
  (degrada a cues; nunca dependencia dura). Sin JSON, sin LLM, <50ms una vez cargado.
- **Seed `router/seeds/browser_intent_seed.jsonl` (NUEVO):** ~120 frases ES/EN, cero PII.
  `browser` = cuentas que el dueño opera (correo, banca, universidad, calendario, drive, compras,
  redes); `other` = chitchat, info pública (hora/temperatura/dólar), coding, recordatorios.
  **OJO:** va en `seeds/` y NO en `data/` porque `data/` está en `.gitignore` (runtime data) y se
  comía el seed. Decisión de Javier: calendario/drive = navegador supervisado (no API-first).
- **`modality.py`:** nuevo param `semantic_browser_intent` (razón "semantic browser intent"); se
  trata como un cue. Puro/testeable (no toca embeddings).
- **`orchestrator.py`:** `_detect_browser_intent()` construye el detector lazy en thread y cachea
  (incl. `None`); lo pasa a `select_modality`.
- **Auto-launch BrowserOS (`tools/builtins/browser/session.py`):** `_ensure_browseros_running()`
  prueba el puerto MCP y, si está caído, lanza el binario detached (espera ≤30s). Config:
  `JARVIS_BROWSEROS_AUTOLAUNCH=0`, `JARVIS_BROWSEROS_BIN`. `_spawn_detached` pone
  `APPIMAGE_EXTRACT_AND_RUN=1` para `.AppImage` (Arch no trae libfuse2). Ver [[reference_browseros_launch]].
- **Persona ultra-breve (`persona.py`):** reescrita la sección "Estilo" de `CORE_PERSONA`
  (global): mayordomo + computador, mínimo indispensable, sin "¿en qué puedo ayudarle?" ni
  "¿algo más?", cierres "sí, señor" con mesura. Ver [[feedback_persona_brevity]].
- **Tests:** +9 router (browser_intent + modality), +4 browser (auto-launch). **672 passed, 4
  skipped.** Ruff limpio, 0 mypy nuevos (los 3 de orchestrator son preexistentes).

## Decisions taken in this session
- **Corte chico primero:** solo el detector (Cubeta A = cuentas personales → navegador supervisado).
  El auto-fallback "nunca digas no tengo API, busca solo" (Cubeta B, info pública) es la SIGUIENTE
  sub-fase, no ahora (decisión de Javier).
- **Calendario/Drive → siempre navegador supervisado** (no API-first). Correo/banca/universidad igual.
- **Seed in-package** (no `data/` gitignored) por testabilidad + cero PII.
- **Confirmación humana solo para acciones hacia afuera/irreversibles** (enviar correo, pagar) —
  reads 100% autónomos. Es la regla 2 no negociable; Javier de acuerdo ("un toque, sin babysitting").

## What is NOT done (carry-over) — ARREGLAR PRIMERO la próxima sesión
- **[[KI-31]] — 1er turno ~30s:** el detector se carga (torch + modelo + embeber seed) en el primer
  turno e **incondicionalmente** (hasta para "hola"). Fix: (1) **warm-up en arranque** (background),
  (2) saltar el detector en chitchat. Es regresión introducida hoy.
- **[[KI-32]] — Jarvis se cuelga tras abrir Gmail:** entra a Gmail y muestra el último correo, pero
  luego queda mudo/cargando sin "procesando" y no reacciona a la voz. SIN diagnosticar — reproducir
  con logs y mirar la última ronda del tool-loop tras `browser_*`. **Bloquea cerrar KI-28.**
- Sub-fase (b) de 5.0 (execution tiers en CLI paths) sin empezar.

## How to retake
1. Lee este handoff + `docs/known-issues.md` (KI-31, KI-32, KI-28 actualizado) + `docs/roadmap.md` §5.0.
2. **Primero KI-32** (bug funcional que rompe el flujo de correo) y **KI-31** (warm-up del detector).
   Reproducir el flujo "léeme el último correo" con logs DEBUG.
3. Memorias: [[feedback_persona_brevity]], [[reference_browseros_launch]],
   [[project_browser_entry_detection_ki28]], [[project_llm_voice_stack]].
4. Solo cuando el flujo entrar+leer+responder no se cuelgue, dar KI-28 por resuelto y pasar a (b).

## Risks / surprises
- El cold-load del embedder en el primer turno es caro (~30s con posible descarga del modelo). El
  warm-up es obligatorio antes de considerar usable el detector en voz.
- BrowserOS AppImage no arranca sin libfuse2 en Arch → `APPIMAGE_EXTRACT_AND_RUN=1` (ya horneado).

## Tests / validation status
- Unit: ✅ 672 passed, 4 skipped. Ruff limpio. Mypy 0 nuevos.
- Offline (modelo real): ✅ el detector separa correo/universidad/banca/calendario (browser) de
  hora/temperatura/dólar/chitchat/coding (other).
- Manual smoke (Javier, voz): ⚠️ STT instantáneo (bien); "hola" tardó ~30s ([[KI-31]]); "léeme el
  último correo" ENTRÓ al navegador (¡KI-28 detección funciona!) pero se colgó tras abrir Gmail
  ([[KI-32]]).

## Token / time budget used
~1 sesión. Quedó código + docs + memorias listos; pendiente reanudar por KI-32/KI-31.
