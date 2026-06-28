# Session handoff — KI-35 + KI-34 (voz) + KI-32 (3er flip de BrowserOS) + KI-36 (eco)

## Date
2026-06-28

---

## TL;DR
Tres entregas + un bug nuevo documentado:
1. **KI-35** (persona): en modo navegador la respuesta hablada es 1 frase, NO recita el correo.
2. **KI-34** (voz): research `docs/research/voice-latency.md` + 2 quick wins (endpointing 1.5→0.8 s,
   TTS local Piper).
3. **KI-32 RE-RESUELTO**: BrowserOS cambió su API MCP por **3ª vez** → adaptador que **auto-detecta el
   dialecto**. Verificado live contra el BrowserOS de Javier.
4. **KI-36 NUEVO**: eco acústico (el mic capta el TTS del parlante y Jarvis se repite) — documentado
   con fix recomendado, **sin implementar** (Javier lo bajó a "solo informo").

Todo commiteado y **pusheado** a `main`. Pendiente: validación live de Javier.

---

## What was done (committed)

- `0025861` **fix(persona) KI-35** — `SUPERVISED_BROWSER_DIRECTIVE` (persona.py) endurecido: el dueño
  ve la pantalla → respuesta hablada **brevísima** (1 frase), NUNCA volcar el cuerpo del correo/bandeja.
  Test `test_supervised_browser_directive_enforces_brief_spoken_reply`.
- `cd4ba32` **docs(research) KI-34** — `docs/research/voice-latency.md`. Hallazgo: el cuello NO es
  Groq, es el **endpointing** (`silence_seconds=1.5` fijo por turno). Plan priorizado.
- `ac2d38a` **perf(voice) KI-34** — 2 quick wins:
  1. **Endpointing 1.5→0.8 s**: `host-client/config.py` default + env `JARVIS_SILENCE_SECONDS`, y
     **cableado en el TUI** (`voice.py` no lo pasaba al `VoiceLoop` → usaba 1.5). Test en
     `host-client/tests/test_config.py`. ~0.7 s menos por turno.
  2. **TTS local Piper**: modelos ES/EN descargados a `data/tts_models/` (gitignored) + `piper-tts`
     añadido al venv del TUI (faltaba; patrón [[KI-17]]). `voice.py` ya prefiere Piper → sin red
     EdgeTTS ni subprocess ffmpeg, D4-limpio. Cae a EdgeTTS si no hay modelos/dep.
- `1cc63fa` **fix(browser) KI-32 regresión** — **3er cambio de API de BrowserOS.** El server vivo
  expone la API **vieja** (`list_pages`/`navigate_page`/`take_snapshot`/`click`/`fill`/
  `get_page_content`, ids enteros `[N]`); el código del 06-27 usaba la nueva → `Tool tabs not found`
  → "la sesión no responde". **Fix:** `session.py` auto-detecta el dialecto (`_detect_dialect` sobre
  `list_tools()`) y mapea ops (`nav_page`/`open_new_tab`/`snapshot_page`/`click_ref`/`fill_ref`/
  `read_page`) a la API viva. Soporta **ambos** dialectos. `click`/`fill` viejos no devuelven snapshot
  → `click_ref`/`fill_ref` re-snapshotean (mantiene KI-25). Refs neutrales (`[132]` o `[ref=e12]`).
  Tests: detección + mapeo old (open/click/extract).
- `8f5f83e` **docs** — known-issues: KI-32 re-resuelto, KI-36 nuevo.

**Verificación:** 687 core + 122 host + 98 tui passed. ruff/mypy limpios. **Browser probado
end-to-end contra el BrowserOS vivo** (`dialect=old`): `browser_open` abre Gmail con snapshot inline.

---

## KI-36 (eco TTS↔mic) — fix recomendado, NO implementado
**Síntoma (Javier, live 2026-06-28):** parlante de monitor (no auriculares) → el mic capta el TTS y
Jarvis repite lo que dice. La mitigación actual (umbral VAD ×3 durante TTS en `loop.py`) no basta.
**Fix recomendado (preserva barge-in): supresión de auto-eco por transcript.** La UI/loop recuerda el
texto que el TTS acaba de decir; si una transcripción nueva (dentro de ~unos s) es muy similar, se
descarta. Implementación probable: en el TUI (`voice.py`/donde se consume `text_queue`) guardar las
últimas frases habladas y comparar (similitud normalizada, accent-fold) antes de procesar el turno.
Alternativas (en KI-36): multiplicador de barge-in configurable; supresión total durante TTS + cola;
AEC real (webrtc/speexdsp). **Mientras tanto: con auriculares no ocurre.**

---

## What is NOT done (carry-over para la próxima)
- **Validación live de Javier (gate):** (1) "muéstrame mi correo" → entra al navegador, responde 1
  frase (KI-35) y completa el flujo (KI-32 re-resuelto); (2) la voz responde más rápido y **suena**
  con Piper es-davefx (KI-34 + KI-33); si no suena, fijar `JARVIS_SPEAKER_DEVICE`.
- **KI-36 (eco):** implementar la supresión de auto-eco (arriba) — pendiente decisión de Javier.
- **KI-34 resto:** instrumentar latencia real; Silero VAD; benchmark STT local-GPU vs Groq; STT
  streaming. Ver `docs/research/voice-latency.md`.
- **KI-25 opt #2** (`browser_grep` quirúrgico) sin empezar.

---

## Decisiones de esta sesión
- **Adaptador de dialecto en vez de re-migrar.** BrowserOS flip-flopea su API (3 veces); auto-detectar
  + mapear es robusto y deja el próximo flip como un cambio de un solo sitio. Ver [[project_browseros_eval]]
  (actualizada). Lección: **listar las tools reales (`list_tools()`) antes de asumir bug propio.**
- **Endpointing como palanca #1 de voz**, no reemplazar Groq. Bajar `silence_seconds` es gratis y de
  alto impacto; Groq queda.
- **TTS Piper local** sobre EdgeTTS: D4-limpio, sin red, sin ffmpeg. Quick win porque ya estaba cableado.
- **KI-36 documentado, no implementado** (Javier "solo informo" + regla del repo: discutir antes).

## Riesgos / sorpresas
- El venv de `apps/core` se re-sincronizó a `--extra dev --extra mcp --extra google` (NO `audio`:
  `openwakeword`→`tflite-runtime` no tiene wheel cp312). El runtime de voz corre desde el venv del
  **TUI** (sí tiene audio+piper), así que core está bien para tests/CLI.
- Si BrowserOS vuelve a cambiar a un dialecto desconocido, extender `_detect_dialect` + las ops en
  `session.py` (un solo sitio).

## How to resume
1. Lee este handoff + `docs/known-issues.md` (KI-32/34/35/36) + `docs/research/voice-latency.md`.
2. Pide a Javier el smoke live (los 2 puntos del gate de arriba). Si pasan, marca KI-32/34/35 ✅.
3. Si quiere el fix del eco: implementar supresión de auto-eco por transcript (KI-36).
4. Memorias: [[project_browseros_eval]], [[reference_tui_logs]], [[project_llm_voice_stack]],
   [[reference_browseros_launch]], [[project_per_app_venvs_extras]].

## Tests / validation status
- Unit: ✅ core 687, host 122, tui 98. ruff/mypy limpios en lo tocado.
- Browser: ✅ probado live contra BrowserOS (dialect=old) — abre Gmail con snapshot.
- Live por voz (Javier): ⏳ pendiente — gate para cerrar KI-32/34/35.
