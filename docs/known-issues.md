# Known Issues & Pre-Phase Checklist

> Cosas a verificar/arreglar antes de avanzar a la siguiente fase. Se actualiza cada sesión.
> Última actualización: 2026-05-20

---

## Críticos (bloquean funcionalidad real)

### ~~KI-12 — Llama 4 Scout (groq-fast) inestable en tool-calling~~ ✅ RESUELTO (2026-05-23)
**Fix shipped:** Phase 3f con pivot a opencode CLI delegation (no Kimi como se planeó originalmente). Scout ya nunca ve tool schemas en turnos realtime — opencode hace toda la búsqueda con APIs reales y Scout solo reformatea en voz Jarvis. Para chat puro Scout usa persona variant `CHAT_ONLY_GUIDANCE` que prohíbe explícitamente sintaxis de tool-call en texto.
**Verificación live 2026-05-23:** "qué temperatura en Santiago" → 7°C real (era 35°C inventado); "precio Bitcoin" → $76,793.51 (1¢ de delta); "Wordle de hoy" → palabra real; "y ethereum" (chat puro) → "no puedo verificar ese dato" (no más raw function calls).

### ~~KI-09 — Tool calls no funcionan en path streaming (TUI/voz)~~ ✅ RESUELTO (2026-05-23)
**Fix shipped:** Phase 3f. El path streaming (`begin_stream`) tiene routing 3-way:
1. `needs_realtime=True` → `_cli_agent_stream` (opencode + Scout reformat con dato inyectado).
2. `needs_action_tool=True` → `_tool_aware_stream` (tool loop con dispatcher local).
3. Pure chat → `provider.chat_stream` SIN tool schemas + persona tool-less.

Tools locales (`get_time`, `recall`, `file_read/write`, `app_launch`, `knowledge_search`, `coding_agent`) funcionan en streaming vía path #2. Tools de búsqueda externa delegadas a opencode en path #1.

---

## Menores (no bloquean pero degradan experiencia)

### ~~KI-01 — Tool-call loop no implementado~~ ✅ RESUELTO (path no-streaming)
Implementado en `orchestrator._run_tool_loop()`. El LLM ahora puede invocar herramientas realmente vía `process_text`. Streaming path queda como KI-09.

### ~~KI-02 — Voz no conectada al TUI~~ ✅ RESUELTO
Phase 2 completa. STT (Groq), TTS (EdgeTTS streaming sentence-by-sentence), continuous VAD, barge-in (3× threshold + interrupt), autostart. Ver handoff 2026-05-18.

### ~~KI-03 — Personalidad: ajustes pendientes del usuario~~ ✅ RESUELTO (2026-05-18)
Modismos chilenos eliminados. Regla de brevedad explícita (1-2 frases por defecto). Voz TTS masculina (`es-ES-AlvaroNeural`). D9 en memoria + `CLAUDE.md` actualizados.

### ~~KI-04 — Cost tracking acumulativo no implementado~~ ✅ RESUELTO (2026-05-24)
**Fix shipped:** `SystemPanel` (sección SISTEMA) ahora muestra `costo $X` acumulado por sesión con tabla de precios por modelo (`_PRICES_PER_1K`, Groq=$0) + un sparkline `turnos` de tokens de los últimos 14 turnos. Sub-cent se imprime con 4 decimales.

### KI-05 — `jarvis-tui` requiere `uv run` + `cd`
**Detalle:** Para lanzar el TUI hay que hacer `cd apps/tui && uv run jarvis-tui`. No hay alias global ni servicio.
**Solución propuesta:** Instalar en el venv del sistema (`uv tool install`) o crear un script wrapper en `~/bin/jarvis-tui`.
**Prioridad:** Baja (calidad de vida).

### ~~KI-06 — LLM puede alucinar tool calls (no wired)~~ ⤴ MIGRADO a KI-09
Mismo síntoma; KI-09 es la versión actualizada con root cause concreto (streaming sin tool wiring) y plan.

### KI-07 — Browser session no persiste entre sesiones CLI
**Detalle:** `BrowserOpenTool` crea un singleton en memoria — si el proceso termina, la sesión del browser se pierde. Login flows que requieren cookies entre invocaciones no funcionan.
**Archivo:** `apps/core/src/jarvis_core/tools/builtins/browser/session.py`
**Prioridad:** Baja — se necesita cuando el usuario quiera automatizar flujos con login.

### ~~KI-08 — mypy error pre-existente en embedder.py~~ ✅ RESUELTO
`cast(list[float], vec.tolist())` aplicado en `embedder.py:57`.

### KI-10 — `pipewire-alsa` no instalado en hub silenciosamente rompe device 8 🟡 NUEVO
**Detalle:** Al setup nuevo de cualquier nodo, si `pipewire-alsa` no está instalado, `sounddevice` enumera el device `pipewire` (idx típico 8) pero **devuelve rms=0** sin error visible. La voz parece "no detectar audio".
**Diagnóstico rápido:** `pactl info | grep Default` y luego `python -c "import sounddevice as sd, numpy as np; r=sd.rec(int(2*16000), 16000, 1, 'float32', device=8); sd.wait(); print(np.sqrt(np.mean(r**2)))"`. Si rms=0 → falta el bridge.
**Soluciones:**
1. `sudo pacman -S pipewire-alsa` (Arch) o equivalente.
2. Usar device `pulse` (idx típico 9) que viene con `pipewire-pulse`. Aplicado en este hub vía `JARVIS_MIC_DEVICE=9 / JARVIS_SPEAKER_DEVICE=9`.
**Prioridad:** Documentar en `README.md` o setup checklist.

### ~~KI-13 — PortAudio `Invalid number of channels [PaErrorCode -9998]`~~ ✅ RESUELTO (2026-05-23)
**Root cause confirmado:** `JARVIS_SPEAKER_DEVICE=9` (spdif) tiene 2 canales IN y **0 canales OUT** — funciona para el mic pero rompe TTS. PortAudio rechaza cualquier `channels>0` en un device sin salida.
**Fix shipped:** `player._resolve_output_device()` consulta `sd.query_devices(idx)` al construir `AudioPlayer` y si `max_output_channels==0` cae a `None` (default del sistema) con un warning único — en vez de explotar por cada frase de TTS.
**`.env` actualizado:** `JARVIS_SPEAKER_DEVICE=14` (pulse, 32 canales out).

### ~~KI-14 — Whisper alucina sobre silencio/ruido~~ ✅ RESUELTO (2026-05-24)
**Detalle:** Whisper small/cpu insertaba frases de su entrenamiento (Amara.org, outros de YouTube "nos vemos en el próximo vídeo / hasta la próxima", "¡Suscríbete!", "¡Belá!") sobre ruido de sala. Cada una disparaba un turn falso.
**Root cause real (diagnosticado con logs 2026-05-24):** el modelo **local small/cpu es demasiado débil** — alucina Y transcribe mal voz real ("Jarvis"→"Yorvi"). El gate de confianza (`no_speech_prob`/`avg_logprob`) **no separa**: las alucinaciones tienen `no_speech_prob` bajísimo (0.03–0.29) y `avg_logprob` solapado con voz real.
**Fix shipped (en capas):**
1. `whisper.py`: `condition_on_previous_text=False` + `hallucination_silence_threshold=2.0` + captura de `no_speech_prob`/`avg_logprob` por segmento (loggeados para tuning).
2. `transcript_filter.is_low_confidence()` (gate genérico, solo atrapa silencio puro) + deny-list extendido.
3. **El fix real: `JARVIS_STT_BACKEND=groq`** → whisper-large-v3-turbo en la nube. Alucinaciones desaparecen, calidad sube, bilingüe funciona. Verificado live por el usuario 2026-05-24.

### ~~KI-15 — TUI no podía conceder consentimiento de routing (personal-sensitive → nube)~~ ✅ RESUELTO (2026-05-26)
**Síntoma:** en el TUI, cualquier consulta `personal-sensitive` (ej. "envíame un correo a **mi** correo") con `JARVIS_STRICT_LOCAL_FOR_PERSONAL=false` reventaba con `error: consent required to route to groq-fast for personal-sensitive`. El TUI pasaba `consent_granted=False` hardcodeado y no tenía UI para concederlo.
**Fix shipped:** consentimiento persistido (ADR 0004 + preferencia de autonomía). `jarvis_core/consent.py` + settings `consent_personal_cloud` / `consent_state_path` (default `data/consent.json`, gitignored). El TUI captura `ConsentRequiredError` en `begin_stream`, pregunta y/n **una sola vez** reusando `_confirm_pending`, **recuerda** el grant en disco y reintenta — turnos siguientes y reinicios rutean sin re-preguntar. El CLI también lee el grant persistido (autónomo sin `--consent`). `begin_stream` ahora persiste el turno del usuario *después* del gate de consent (sin doble-persist al reintentar).

### ~~KI-16 — Confirmación de tools (y/n) se rompía en modo voz~~ ✅ RESUELTO (2026-05-26)
**Síntoma:** al pedir una acción `confirm`/`dangerous` (ej. `gmail_send`) en el TUI con voz activa, aparecía la compuerta "escribe y para confirmar", pero al dar `y` no se ejecutaba nada y la compuerta quedaba huérfana. El correo "se enviaba" solo en la narración del modelo (alucinación).
**Root cause:** `_send_message` es `@work(exclusive=True)`. Mientras la compuerta esperaba la confirmación (worker bloqueado en `_confirm_pending`), el watcher de voz reenviaba **cualquier** transcript (ruido ambiente o el "sí" hablado) a `_send_message` → al ser *exclusive*, **cancelaba el worker bloqueado** → la confirmación moría y el tool nunca corría. Incluso el `y` tipeado fallaba porque el ruido ya había cancelado el worker (dejando `_confirm_pending=None`).
**Fix shipped:** `_consume_for_pending_confirm()` — mientras hay una confirmación pendiente, **todo** input (tecla o voz) lo consume la compuerta y nunca arranca un worker nuevo. Solo un sí/no claro la resuelve; lo ambiguo se ignora (loggeado). Cableado en `handle_submit` y en `_run_voice_watcher`. Ahora el "sí" hablado también confirma. Backend de envío verificado independientemente (GmailClient envió un correo real id `19e631fb…`). 10 tests nuevos.

### KI-17 — TUI: "No puedo enviar correos" sin compuerta (envío no ocurre) 🔴 ABIERTO
**Síntoma (2026-05-26):** en el TUI, "envíame un correo a mí mismo" → Jarvis responde "No puedo enviar correos sin la configuración adecuada de Google", **sin** compuerta de confirmación y sin enviar.
**Descartado con evidencia:** token OK, Gmail API habilitada, backend envía (id `19e631fb…`), compuerta funciona (pilot tests verdes), clasificador rutea a tools. El **CLI sí envía** (`echo y | uv run jarvis "envíame un correo…"` → "Se ha enviado"). **Nota:** ese comando se corre **desde `apps/core`** (ahí vive el script `jarvis`); desde `apps/tui` no es fiable — `apps/tui` solo define `jarvis-tui`.
**Hipótesis:** (1) proceso del TUI no reiniciado (código viejo) — verificar con `pkill -f jarvis-tui` PRIMERO; (2) Scout no llama la tool en el path streaming y alucina un refusal (KI-12); (3) `gmail_draft` en vez de `gmail_send` → borradores que no llegan (mitigado en `bf0ad3d`).
**Plan:** correr TUI con `JARVIS_LOG_LEVEL=DEBUG`, leer logs de `begin_stream`/`_run_tool_loop` (¿`needs_action_tool`? ¿`tool_calls` en round 1?). Detalle completo + pasos en `docs/sessions/2026-05-26-gmail-send-debug.md`.

### KI-11 — Ambient stream STT sin language hint 🟡
**Detalle:** `apps/host-client/src/jarvis_host/ambient/transcript_stream.py:139` llama `self._stt.transcribe(wav)` sin idioma. Whisper autodetect funciona bien para audios largos (modo meeting) pero podría alucinar en silencios.
**Update 2026-05-24:** el path de **requests** (no ambient) ahora usa Groq large-v3 con `JARVIS_STT_LANGUAGE=` vacío → auto-detect bilingüe fiable. El ambient stream sigue con su propio path; revalidar si hay transcripciones extrañas en sesiones ambient (y considerar moverlo también a Groq).
**Prioridad:** Baja.

---

## Verificar antes de cada avance de fase

- [ ] `uv run pytest -q` en `apps/core/` → 542+ passed
- [ ] `uv run pytest -q` en `apps/host-client/` → 109+ passed
- [ ] `uv run pytest -q` en `apps/tui/` → 62+ passed
- [ ] `uv run mypy src/` en `apps/core/` → 0 errores nuevos
- [ ] Pre-commit clean: `git add . && git commit` no falla por ruff/mypy
- [ ] `uv run jarvis-tui` arranca, autostartea voz, "qué hora es" responde Santiago, `ctrl+c` sale sin assertion PortAudio.
- [ ] Verificar `.env` tiene `JARVIS_MASTER_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `JARVIS_TIMEZONE`, `JARVIS_MIC_DEVICE`, `JARVIS_SPEAKER_DEVICE`.
- [ ] No hay secrets en el diff: `git diff HEAD` no contiene keys/tokens.
