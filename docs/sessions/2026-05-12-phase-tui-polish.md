# Handoff — TUI polish: MetaBar, token tracking, voice status

**Date:** 2026-05-12
**Branch:** main
**Commit:** fee8e81

---

## What was done

### MetaBar — provider siempre visible
Nueva barra de 1 línea (`MetaBar`) encima de la status bar. Después de cada turno muestra:

```
último: deepseek-flash  ·  standard/technical-public  ·  124tok
```

Siempre visible — no requiere `ctrl+r`. El log drawer sigue funcionando para detalles adicionales.

### Token tracking en streaming
- `chat_stream()` acepta parámetro `usage_sink: list[Usage] | None`
- `OpenAICompatibleProvider` añade `stream_options={"include_usage": True}` — OpenRouter/OpenAI entrega el conteo de tokens en el chunk final
- `StreamHandle.completion_tokens` expone el conteo después de que termina la iteración

### Estado de la voz — aclaración
La infraestructura de voz **existe** pero **no está wired al TUI**:

| Componente | Estado |
|---|---|
| STT (faster-whisper) | ✅ implementado en `stt/whisper.py` |
| TTS (Piper) | ✅ implementado en `tts/piper.py` |
| Speaker ID (SpeechBrain) | ✅ implementado en `speaker/` |
| Wake word | ✅ base en `wakeword/base.py` |
| VoiceLoop (state machine) | ✅ implementado en `host-client/loop.py` |
| **Integración con TUI** | ❌ pendiente (Phase 2.x) |

La voz NO funciona actualmente para conversación diaria. El TUI es solo texto. Para tener voz habría que conectar el `VoiceLoop` al TUI o al CLI — eso es trabajo de una sesión separada.

---

## Commits de esta sesión (cronológico)

```
e7bdddf perf(core): rule-based classifier + lazy embedder + OpenRouter config
a519e59 docs: phase 3b.3 handoff, roadmap update
edc6058 feat(core,tui): streaming LLM responses — first token in ~1-2s
365e5f7 docs: phase 3b.4 handoff — streaming + TUI fix
fee8e81 feat(tui,core): MetaBar + token tracking in streaming
```

---

## Estado actual del sistema (Hub PC)

**Para usar el TUI:**
```bash
cd /home/javier/coding/jarvis/apps/tui
uv run jarvis-tui --timezone America/Santiago
```

**Pipeline por turno:**
1. Python startup: ~2.5s (solo la primera vez — TUI queda vivo)
2. Clasificación: ~0ms (RuleBasedClassifier — keyword matching)
3. Primer token: ~1-2s (DeepSeek Flash via OpenRouter)
4. Streaming: texto aparece fluidamente
5. MetaBar muestra: `deepseek-flash · standard/technical-public · Ntok`

**Keybindings:**
- `Enter` — enviar
- `ctrl+r` — log drawer (detalles de routing + historial)
- `ctrl+l` — nueva sesión (limpia contexto)
- `ctrl+y` — copiar último reply
- `ctrl+c` — salir

---

## Lo que falta / próximas prioridades

1. **Tool-call loop** — el cuello de botella más grande. LLMs no pueden invocar herramientas realmente. Dispatcher está wired, clasificación también, pero el orquestador no parsea tool calls del LLM ni hace el loop.
2. **Personalidad** — el usuario quiere ajustes pequeños al prompt (`persona.py`). Pendiente discutir qué cambiar.
3. **Voz al TUI** — conectar VoiceLoop al TUI (Phase 2.x). Infraestructura lista.
4. **Cost tracking** — acumulativo por sesión. Los tokens por turno ya se muestran; falta sumar costo por modelo.
5. **Alias / systemd** — que `jarvis-tui` se pueda lanzar sin `uv run` ni `cd`.
