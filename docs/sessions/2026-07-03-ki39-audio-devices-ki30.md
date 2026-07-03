# Session handoff — KI-39 (idioma, 2 causas) + audio devices por nombre + KI-30 instrumentado

> ⚠️ **DIVERGENCIA DE RAMAS descubierta al pushear (2026-07-03, 3:30 AM).** Esta línea del hub
> vive en la rama remota **`hub-2026-07-03`**; el `main` remoto tiene una línea PARALELA
> (2026-07-01/02, ¿notebook?) que implementó su propia Fase C (Silero VAD `5e38cdb` + Smart Turn
> `d87f3db`) **y además Fase B Parakeet (`e0216bc`), probe de latencia e2e (`1489beb`) y
> deregistro de tools mutantes de Google (`4d52051`)** — con sus propios handoffs
> (2026-07-01-*, 2026-07-02-voice-phase-b-parakeet-stt.md). La sesión del hub del 2026-07-02
> no hizo pull y re-implementó Fase C en paralelo. **Primera tarea de la próxima sesión:
> reconciliar con Javier.** Datos para decidir: la Fase C del HUB es la validada live por
> Javier (y la de hoy arregló KI-37/38/39/30 encima); la del notebook trae Parakeet (Fase B)
> que el hub no tiene. Ambas tocan los mismos archivos (vad/turn/voice/loop/app). Nada se
> perdió: hub = `hub-2026-07-03`, notebook = `origin/main`.

## Date
2026-07-03

## Phase / sub-phase
Roadmap **2.8 — Voice stack v2**, entre Fase C (✅) y Fase B (Parakeet, no iniciada).
Sesión de fixes prioritarios sobre los errores reportados por Javier el 2026-07-02.

## Goal of this session
Atacar el reporte de Javier: (a) KI-39 — Jarvis a veces contesta en español cuando le hablan
en inglés; (b) KI-30 — lookup realtime con varianza brutal (8→59 s). En el camino apareció y
se arregló un tercer bug: la voz del TUI muerta por índices de audio corridos.

## TL;DR
1. **KI-39 tiene DOS causas; ambas arregladas, pendiente validación live.**
   - **Causa STT** (`e821de8`): el prompt de sesgo de `groq_engine.py` era bilingüe ES+EN y
     empuja a Whisper a traducir. Ahora es monolingüe del idioma forzado. Bonus encontrado:
     el engine usaba `response_format="json"` → `no_speech_prob`/`avg_logprob` siempre None →
     **el gate anti-alucinación de `loop.py` era un no-op con Groq desde siempre**. Con
     `verbose_json` el gate funciona + WARN `STT language mismatch (KI-39)` si el idioma
     detectado ≠ forzado (instrumentación de frecuencia).
   - **Causa realtime** (`6090ff6`, cazada live por Javier con screenshot): transcript EN
     perfecto pero opencode devolvió `'Bitcoin está en $61.642 USD.'` — la directiva decía
     "in the user's language" y el user-context dice Santiago, Chile → infirió español; el
     reformat ("en el idioma del señor", bloque en ES) lo mantuvo. Ambos prompts ahora anclan
     el idioma **al de la pregunta original** (ubicación = solo desambiguar lugares).
2. **Voz del TUI muerta al abrir** (`004d806` + `cdd4a64`): índices ALSA corridos por el headset
   USB G733 → `JARVIS_MIC_DEVICE=9` apuntaba a `front` (solo-salida) → `MicCapture` moría con
   `Invalid number of channels` y **F5 fallaba en silencio** (3ª vez que los índices driftean).
   Fix: config acepta **nombres** de device (`pipewire` en el `.env`, sigue al default del
   sistema); y un crash del loop de voz ahora se muestra como `__status__:error` en la
   conversación (antes solo en el log). **✅ Validado live por Javier** ("funciona bien").
3. **KI-30 instrumentado** (`4ef6c74`): `TIMING opencode=…s outcome=ok|no_data|timeout` +
   stderr tail en fallos + split `lookup=…s reformat=…s` en el orchestrator. Env-knobs:
   `JARVIS_OPENCODE_MODEL` (pinea via `-m`; el default de opencode NO está pineado y es
   sospechoso de la varianza) y `JARVIS_OPENCODE_DEADLINE` (default 90 s). **Ya pagó**: el
   primer dato real (`lookup=20.8s reformat=2.4s`) probó que el costo es opencode, y su
   `answer=` en español destapó la causa 2 de KI-39.

## What was done
- `apps/core/src/jarvis_core/stt/groq_engine.py`: prompts monolingües por idioma forzado
  (`_MONOLINGUAL_PROMPTS`), bilingüe solo para auto-detect, `JARVIS_GROQ_STT_PROMPT` sigue
  ganando; `verbose_json` parseado defensivamente (dict del SDK 1.x); WARN de mismatch;
  `Transcription.language` reporta el forzado (elige voz TTS, no cambia routing).
- `apps/host-client/src/jarvis_host/config.py`: `mic_device`/`speaker_device` ahora
  `int | str | None` con coerción ('' → None, dígitos → int). Anotaciones ensanchadas en
  `capture.py`, `player.py`, `ambient/audio_capture.py`.
- `apps/tui/src/jarvis_tui/voice.py::_run`: crash → `__status__:error` a la cola;
  `app.py::_run_voice_watcher`: errores también a ConversationPane (via Content, KI-38-safe).
- `apps/core/src/jarvis_core/tools/cli_agent.py`: TIMING + stderr en NO_DATA + env-knobs;
  directiva realtime ancla idioma a la query. `orchestrator.py`: split lookup/reformat;
  `_REALTIME_INJECTION` y `_REALTIME_REFUSAL_INJECTION` anclan idioma a la pregunta.
- `.env` (local, no repo): `JARVIS_MIC_DEVICE=pipewire`, `JARVIS_SPEAKER_DEVICE=pipewire`.
- `.env.example`: devices por nombre, prompt STT auto-monolingüe, sección CLI agent (KI-30).
- `docs/known-issues.md`: KI-39 (2 causas + riesgo del gate), KI-30 instrumentado.
- Commits: `e821de8` `004d806` `cdd4a64` `4ef6c74` `d654dc2` `6090ff6`.

## Decisiones de esta sesión
- **Devices de audio por nombre, `pipewire` recomendado** — los índices driftearon 3 veces
  (14→10→'front'); pipewire sigue al default del sistema (cambiar mic = mixer, no `.env`).
- **KI-30: instrumentar ANTES de parchar** (root-cause-first) — nada de retry/modelo a ciegas;
  con unos días de `TIMING` decidimos entre pinear modelo, timeout+retry, o progreso al TUI.
- **`Transcription.language` = idioma forzado** (no el detectado) — el detectado es solo
  instrumentación; cambiarlo habría cambiado la voz TTS de forma sorpresiva.
- **Idioma de respuesta = idioma de la pregunta, no de la ubicación** — en ambos prompts del
  path realtime (directiva opencode + injection del reformat).

## What is NOT done (carry-over)
- **Validación live de KI-39** (ambas causas): hablar inglés varias sesiones; pedir precio de
  Bitcoin en inglés → debe responder en inglés. Si traduce, buscar el WARN de mismatch.
- **Riesgo del gate de confianza recién activado**: umbrales de `transcript_filter.py`
  (`no_speech_prob>0.60`, `avg_logprob<-1.0`) calibrados con faster-whisper local. Si Groq
  reporta distinto → "transcripción descartada (silencio detectado)" en frases legítimas →
  recalibrar con los valores del log.
- **KI-30**: recolectar `TIMING` unos días; luego decidir (a) pinear modelo (b) timeout+retry
  (c) progreso al TUI. El primer dato: lookup=20.8 s, reformat=2.4 s.
- **Re-validación C.2** (Smart Turn, pausas largas pensando en voz alta) — quedó a medias; la
  sesión de hoy validó que la voz funciona, no específicamente el `TURN p=… waiting`.
- **KI-36 (eco)** sigue abierto. **KI-38 capa-modelo** en observación.
- **Fase B (Parakeet local)** no iniciada — requiere discusión de diseño previa (modelo exacto
  sherpa-onnx INT8 ES+EN, convivencia con Groq como fallback).

## How to retake
1. **PRIORIDAD #1 (pedido explícito de Javier al cerrar, 2026-07-03): la latencia de los
   lookups realtime.** "Buscar información (ej. Bitcoin) se demora demasiado; no es cómodo
   para el usuario estar esperando tanto por algo tan simple." Hoy: 23 s para un precio
   (lookup=20.8 s + reformat=2.4 s). Candidatos, a decidir con los TIMING del log:
   (a) pinear modelo rápido con `JARVIS_OPENCODE_MODEL`; (b) timeout corto + reintento;
   (c) feedback inmediato al usuario ("déjame verificarlo…" hablado/mostrado mientras busca);
   (d) fast-path sin agente para queries comunes (curl directo a CoinGecko/wttr/etc. —
   conecta con la feature futura API-first → browser fallback).
2. Lee este handoff + `docs/known-issues.md` (KI-39 dos causas, KI-30 instrumentado).
3. Pregunta a Javier cómo se comportó el idioma (KI-39) y si hubo frases descartadas por el
   gate nuevo. Revisa `/tmp/jarvis-tui.log`: `grep -E "mismatch|TIMING (opencode|realtime)|descartada"`.
4. Si KI-39 sigue limpio y KI-30 queda aceptable → **Fase B (Parakeet)**: presentar diseño con
   tradeoffs ANTES de codear.
5. Memorias: [[reference_tui_logs]], [[feedback_root_cause_first]], [[project_voice_stack_target]],
   [[feedback_no_claude_in_commits]], [[feedback_testing_protocol]].

## Risks / surprises
- **El gate anti-alucinación llevaba meses siendo no-op con Groq** (formato json plano no trae
  confianza). Activarlo puede cambiar comportamiento — vigilar descartes falsos (arriba).
- Los índices ALSA son inestables por diseño con USB — cualquier doc/setup futuro debe usar
  nombres de device.
- opencode sin modelo pineado en `~/.config/opencode/opencode.jsonc` — su default puede cambiar
  bajo nuestros pies; si el A/B de KI-30 encuentra un modelo bueno, pinearlo en el `.env`.

## Tests / validation status
- Unit: ✅ core **707** (10 nuevos) · host **153** (3 nuevos) · tui **104** (1 nuevo).
  ruff/mypy limpios en lo tocado (3 errores mypy en orchestrator y 2 ruff en coding_agent son
  preexistentes, sin relación).
- Smoke real: mic `pipewire` abre a 16 kHz en el hub ✅.
- Live (Javier): voz revive tras el fix de devices ✅ · KI-39 (ambas causas) ⏳ ·
  gate de confianza ⏳ · C.2 pausas ⏳.

## Smoke tests pendientes (gate para avanzar)
- [ ] Precio de Bitcoin preguntado EN INGLÉS → respuesta en inglés (KI-39 causa 2).
- [ ] Varias sesiones de voz en inglés sin traducción EN→ES (KI-39 causa 1; ver WARN mismatch).
- [ ] Sin descartes falsos del gate ("transcripción descartada" en frases legítimas).
- [ ] Pausas pensando en voz alta no cortan (C.2; `TURN p=… waiting for fallback silence`).
