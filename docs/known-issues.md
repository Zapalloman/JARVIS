# Known Issues & Pre-Phase Checklist

> Cosas a verificar/arreglar antes de avanzar a la siguiente fase. Se actualiza cada sesión.
> Última actualización: 2026-05-20

---

## Críticos (bloquean funcionalidad real)

### KI-12 — Llama 4 Scout (groq-fast) inestable en tool-calling 🔴 NUEVO
**Impacto:** Scout falla de tres formas distintas en turnos con tools: (a) emite tool como texto plano (`web_search(query=...)` literal en `content`), (b) llama tool correcta con argumentos placeholder (`content=\"noticias_spacex.txt contiene las últimas noticias\"`), (c) llama tool correcta + recibe resultado correcto + responde con cifras alucinadas en vez del snippet. Tres sesiones de tweaks de persona/descripciones/schema-relax no eliminan el techo.
**Evidencia:** handoff `2026-05-19-st16-tool-quality.md`, smoke ST-16 #1/#2/#3.
**Root cause:** modelos familia Llama tienen techo bajo en tool-calling complejo. No es bug parchable.
**Fix planeado:** Phase 3f (handoff `2026-05-20-kimi-bridge-architecture.md`) — añadir provider `moonshot-kimi` (Kimi K2.6 vía Moonshot OpenAI-compat directo), clasificar turnos `needs_tools`, rutear vía `BridgeHandle` (Scout responde inmediato "Claro señor, ahora lo busco…", Kimi corre tool loop en background). Verificado live: Kimi K2.6 emite tool_calls limpios, ~$0.003/turno, latencia 6s.
**Prioridad:** Crítica — bloquea ST-16 y Phase 3d.

### KI-09 — Tool calls no funcionan en path streaming (TUI/voz) 🔴
**Impacto:** Cualquier tool (`get_time`, `recall`, browser, code-exec, futuras connectors) es invisible para el LLM cuando la TUI usa `Orchestrator.begin_stream`. El modelo termina hablando *de* la tool en vez de llamarla.
**Workaround actual** (2026-05-18): `tools=()` en `PersonaContext` desde `begin_stream` para que el modelo no mencione tools que no puede invocar. Funciona para preguntas factuales/saludos; falla para acciones reales.
**Archivos:** `apps/core/src/jarvis_core/orchestrator.py` (`begin_stream`), `apps/core/src/jarvis_core/llm/openai_compatible_provider.py` (`chat_stream`).
**Fix propuesto:** Phase 2.7 — tool-aware streaming. Dos approaches:
1. Pre-roll: una llamada `chat()` no-streaming con tools; si hay tool_calls, ejecutar; luego `chat_stream()` con resultados. Costo: +1 round trip cuando no hay tools.
2. Parsear `tool_calls` deltas dentro del stream OpenAI-compatible; ejecutar y reinyectar mid-stream. Más complejo, sin penalidad cuando no hay tools.
**Update 2026-05-20:** KI-09 se solapa con KI-12. Resolver vía bridge pattern (Phase 3f) cierra ambos: el `BridgeHandle` corre tool loop completo en background, TTS habla el `outcome` cuando llega — sin necesidad de inyectar tool_calls mid-stream.
**Prioridad:** Alta — se resuelve junto a KI-12.

---

## Menores (no bloquean pero degradan experiencia)

### ~~KI-01 — Tool-call loop no implementado~~ ✅ RESUELTO (path no-streaming)
Implementado en `orchestrator._run_tool_loop()`. El LLM ahora puede invocar herramientas realmente vía `process_text`. Streaming path queda como KI-09.

### ~~KI-02 — Voz no conectada al TUI~~ ✅ RESUELTO
Phase 2 completa. STT (Groq), TTS (EdgeTTS streaming sentence-by-sentence), continuous VAD, barge-in (3× threshold + interrupt), autostart. Ver handoff 2026-05-18.

### ~~KI-03 — Personalidad: ajustes pendientes del usuario~~ ✅ RESUELTO (2026-05-18)
Modismos chilenos eliminados. Regla de brevedad explícita (1-2 frases por defecto). Voz TTS masculina (`es-ES-AlvaroNeural`). D9 en memoria + `CLAUDE.md` actualizados.

### KI-04 — Cost tracking acumulativo no implementado
**Detalle:** La MetaBar muestra tokens por turno (`Ntok`) pero no el costo monetario acumulado por sesión. Con Groq como primary el costo es ~0 (tier gratis generoso), pero conviene tener visibilidad para tareas hard que vayan a OpenRouter/Kimi.
**Archivo:** `apps/tui/src/jarvis_tui/app.py` — agregar acumulador + tabla de precios por modelo.
**Prioridad:** Baja.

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

### KI-13 — PortAudio `Invalid number of channels [PaErrorCode -9998]` 🟡 NUEVO
**Detalle:** Durante ST-16 (2026-05-20) el TTS de Jarvis falló múltiples veces con `sd.play()` reventando con `PortAudioError: Error opening OutputStream: Invalid number of channels [PaErrorCode -9998]`. Traceback en `/tmp/jarvis-tui.log`, origen `apps/host-client/src/jarvis_host/player.py:44`. Familia de KI-10 pero síntoma distinto (allá era rms=0, aquí es channels mismatch).
**Hipótesis:**
1. Default speaker device cambió (pipewire reconfiguró) y el wav que entrega EdgeTTS tiene channelCount fuera del rango soportado.
2. Race condition entre barge-in (que detiene el stream) y nuevo `sd.play()`.
**Diagnóstico rápido:** `pactl list short sinks` y `python -c "import sounddevice as sd; print(sd.query_devices())"`. Verificar `JARVIS_SPEAKER_DEVICE` en `.env`.
**Prioridad:** Media — degrada UX de voz pero no bloquea texto.

### KI-11 — Ambient stream STT sin language hint 🟡 NUEVO
**Detalle:** `apps/host-client/src/jarvis_host/ambient/transcript_stream.py:139` llama `self._stt.transcribe(wav)` sin idioma. Whisper autodetect funciona bien para audios largos (modo meeting) pero podría alucinar en silencios. No tocado intencionalmente porque ambient es multilingual.
**Archivo:** `apps/host-client/src/jarvis_host/ambient/transcript_stream.py`
**Prioridad:** Baja — revalidar si hay reportes de transcripciones extrañas en sesiones ambient.

---

## Verificar antes de cada avance de fase

- [ ] `uv run pytest -q` en `apps/core/` → 434+ passed
- [ ] `uv run pytest -q` en `apps/host-client/` → 84+ passed
- [ ] `uv run pytest -q` en `apps/tui/` → 20+ passed
- [ ] `uv run mypy src/` en `apps/core/` → 0 errores nuevos
- [ ] Pre-commit clean: `git add . && git commit` no falla por ruff/mypy
- [ ] `uv run jarvis-tui` arranca, autostartea voz, "qué hora es" responde Santiago, `ctrl+c` sale sin assertion PortAudio.
- [ ] Verificar `.env` tiene `JARVIS_MASTER_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `JARVIS_TIMEZONE`, `JARVIS_MIC_DEVICE`, `JARVIS_SPEAKER_DEVICE`.
- [ ] No hay secrets en el diff: `git diff HEAD` no contiene keys/tokens.
