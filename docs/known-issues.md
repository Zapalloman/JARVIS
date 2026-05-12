# Known Issues & Pre-Phase Checklist

> Cosas a verificar/arreglar antes de avanzar a la siguiente fase. Se actualiza cada sesión.
> Última actualización: 2026-05-12

---

## Críticos (bloquean funcionalidad real)

### KI-01 — Tool-call loop no implementado
**Impacto:** El LLM conoce las herramientas (system prompt) pero no puede invocarlas realmente.
`WebSearchTool`, `ShellRunTool`, `BrowserOpenTool`, `KnowledgeSearchTool`, etc. están registradas en el dispatcher pero el orquestador no parsea tool calls de la respuesta del LLM ni hace el re-llamado.
**Archivo:** `apps/core/src/jarvis_core/orchestrator.py` — falta el loop `while response.has_tool_calls`.
**Prioridad:** Alta — sin esto el asistente solo puede conversar, no actuar.

### KI-02 — Voz no conectada al TUI
**Impacto:** El asistente es texto puro. La infraestructura existe (Whisper STT, Piper TTS, speaker ID, wake word, VoiceLoop en `host-client/`) pero no hay conexión con el TUI.
**Archivo:** `apps/tui/src/jarvis_tui/app.py` — falta input de micrófono + playback de audio.
**Prioridad:** Media — Phase 2.x.

---

## Menores (no bloquean pero degradan experiencia)

### KI-03 — Personalidad: ajustes pendientes del usuario
**Detalle:** El usuario quiere pequeños ajustes al prompt de personalidad. Pendiente discutir qué cambiar exactamente.
**Archivo:** `apps/core/src/jarvis_core/persona.py`
**Prioridad:** Baja — discutir al inicio de próxima sesión.

### KI-04 — Cost tracking acumulativo no implementado
**Detalle:** La MetaBar muestra tokens por turno (`Ntok`) pero no el costo monetario acumulado por sesión. OpenRouter cobra por token según modelo.
**Nota:** DeepSeek V4 Flash en OpenRouter es **gratuito** (modelo ofrecido sin costo en el tier free). Kimi K2.6 puede tener costo — verificar dashboard de OpenRouter antes de usar intensivamente para tareas hard.
**Archivo:** `apps/tui/src/jarvis_tui/app.py` — agregar acumulador de tokens + tabla de precios por modelo.
**Prioridad:** Baja.

### KI-05 — `jarvis-tui` requiere `uv run` + `cd`
**Detalle:** Para lanzar el TUI hay que hacer `cd apps/tui && uv run jarvis-tui`. No hay alias global ni servicio.
**Solución propuesta:** Instalar en el venv del sistema (`uv tool install`) o crear un script wrapper en `~/bin/jarvis-tui`.
**Prioridad:** Baja (calidad de vida).

### KI-06 — LLM puede alucinar tool calls (no wired)
**Detalle:** DeepSeek Flash a veces responde como si hubiera ejecutado una búsqueda web cuando no lo hizo. Es consecuencia de KI-01 (las herramientas aparecen en el prompt pero el loop no existe).
**Mitigación temporal:** El system prompt advierte al LLM que solo puede invocar lo que esté disponible, pero no es 100% efectivo.
**Prioridad:** Se resuelve al implementar KI-01.

### KI-07 — Browser session no persiste entre sesiones CLI
**Detalle:** `BrowserOpenTool` crea un singleton en memoria — si el proceso termina, la sesión del browser se pierde. Login flows que requieren cookies entre invocaciones no funcionan.
**Archivo:** `apps/core/src/jarvis_core/tools/builtins/browser/session.py`
**Prioridad:** Baja — se necesita cuando el usuario quiera automatizar flujos con login.

### KI-08 — mypy error pre-existente en embedder.py
**Detalle:** `embedder.py:57` — `vec.tolist()` retorna `Any` (numpy stubs sin tipo de elemento). No es funcional pero rompe mypy --strict.
**Archivo:** `apps/core/src/jarvis_core/memory/embedder.py:57`
**Fix:** `return cast(list[float], vec.tolist())`
**Prioridad:** Baja (cosmético).

---

## Verificar antes de cada avance de fase

- [ ] `uv run pytest -q` en `apps/core/` → 379+ passed
- [ ] `uv run mypy src/` en `apps/core/` → 0 errores nuevos (el de embedder es conocido)
- [ ] `uv run pytest -q` en `apps/tui/` → 12+ passed
- [ ] `uv run mypy src/` en `apps/tui/` → 0 errores
- [ ] Pre-commit clean: `git add . && git commit` no falla por ruff/mypy
- [ ] `uv run jarvis-tui` arranca y muestra header con `rule_based`
- [ ] Verificar `.env` tiene `JARVIS_MASTER_KEY` y `OPENROUTER_API_KEY`
- [ ] No hay secrets en el diff: `git diff HEAD` no contiene keys/tokens
