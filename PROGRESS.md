# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Fase **"Voz"** (calidad/latencia STT/TTS) + browser sólido. **Estado live al 2026-06-30** → handoff:
`docs/sessions/2026-06-30-voice-stack-kokoro-stt.md` (= `docs/sessions/latest.md`).
Validado live: **Gmail + YouTube por voz ✅ (KI-32)**; **inglés + voz bm_daniel ✅**. Esta sesión:
**investigación profunda** (`docs/research/voice-stack-2026.md`: trío Parakeet+Kokoro+Silero, plan A→D)
+ **Fase A** (STT Groq `large-v3`+prompt+temp0; **TTS Kokoro local**) + **pivote**: Javier rechazó todo
el catálogo de voces → voz final por **clonación XTTS-v2 (opcional, al final)**; usa Jarvis **en inglés**
(bm_daniel, `JARVIS_STT_LANGUAGE=en`), acento chileno ES **aparcado**. + **fix** del bug de idioma TTS
(`b9f2bb6`) + **Fase C arrancada** (instrumentación `TIMING` en `loop.py`). Tests: core 697 / host 123 /
tui 100 ✅.
**TRABAJO ACTIVO (retomar aquí):** Fase C, paso **Silero VAD (onnxruntime) — DECIDIDO** → ver
"How to resume" del handoff. Luego turn-detector semántico; después Fase B (Parakeet), D (streaming).
Backlog: Router v2 (5.0). **Nota dispositivo nuevo:** modelos Kokoro + `.env` son gitignored → ver
"Setup en un DISPOSITIVO NUEVO" del handoff. Commits voz 06-30: `971ea48` `a346a6d` `b9f2bb6`
`b57db70` `950ce1e`.

## Done (sesión 2026-06-17)
### Bloque 1 — KI-25 (latencia browser)
1. **Poda de snapshots viejos del tool-loop** ✅ (`a889992`) — `_prune_stale_snapshots()`
   en `orchestrator.py`. −66% del historial. Validada live. Filtro de estructura descartado
   (take_snapshot ya es lista plana). Detalle en handoff `2026-06-17-ki25-snapshot-prune.md`.

### Bloque 2 — Proveedor LLM → OpenCode Go + latencia
2. **LLM migrado a OpenCode Go** ✅ (`9f684ad`, config-only) — suscripción plana $10/mes,
   endpoint OpenAI-compatible `https://opencode.ai/zen/go/v1`. **STT sigue en Groq, TTS en
   EdgeTTS** (la voz NO cambió). Mapeo: rápido=`minimax-m3`, razonamiento+tools=`kimi-k2.6`
   (tool_calls verificados live), fallbacks razonamiento `glm-5.1`/`qwen3.7-plus`/`deepseek-v4-pro`.
   Groq/Ollama quedan como fallback. **Decisión de Javier: "STT Groq + LLM Go"** (NO meter Groq
   como generador de respuestas; el "híbrido" se descartó). Privacidad D4: solo modelos de PAGO
   de Go (los `*-Free` de Zen entrenan con inputs). Ver [[project_llm_voice_stack]].
3. **Fix clasificador: chitchat con palabra temporal ya no va al CLI realtime** ✅ (`b726196`) —
   "¿cómo estás hoy?" se clasificaba `needs_realtime=True` por "hoy" → delegaba al CLI de
   opencode → **~20s para decir "bien"**. Añadidos `_CHITCHAT_PATTERNS` (substrings folded:
   "como estas", "que tal", "how are you", …) que marcan el turno chat-only. Quirúrgico: "Wordle
   de hoy"/"dólar ahora" siguen siendo realtime. 4 tests de regresión. **Re-probado por Javier:
   ya responde bien.**

## Hallazgos clave de la sesión
- **Formato real de `take_snapshot`**: lista plana `[id] role "label"` (no árbol indentado).
- **Latencia OpenCode Go**: TTFT **~2s** para chat (minimax-m3) vs **sub-200ms** de Groq LPU.
  Es latencia de cola/red del **gateway**, NO de routing → Router v2 NO la baja. Javier la
  encontró aceptable ("mejor que antes, no tan rápido como Groq, vamos probando"). Palanca si
  molesta: probar otro modelo de Go (no Groq como LLM). kimi-k2.6 en streaming a veces no emite
  texto hasta gastar reasoning (medir si se usa para chat).
- **deepseek-v4-flash NO sirve para "rápido"**: thinking obligatorio no apagable.

## Next — decidido por Javier (NO ahora; retomar luego)
**Router v2 (Phase 5.0) unificado con [[KI-28]].** Spec completa en `docs/roadmap.md` §5.0.
- **Por qué juntos:** KI-28 ("no entra al navegador con lenguaje natural") es, en el fondo, el
  mismo problema que Router v2: clasificación de intención frágil por keywords. Un clasificador
  **semántico** entiende "léeme el correo" → intención browser sin substrings literales, y mata
  los parches whack-a-mole (como el de "hoy" de hoy).
- **Plan de arranque (sub-fases <2h):** empezar por el **clasificador semántico**
  (`SentenceTransformerEmbedder` ya existe, <50ms, kNN/lineal + confianza, sin JSON), **sembrado
  con las peticiones reales que Javier le hace a Jarvis** (incluida intención de browser →
  resuelve KI-28). Luego execution tiers en `router.yaml` aplicados también a los paths de CLI.
- **OJO:** Router v2 optimiza QUÉ modelo/path por intención; NO baja el TTFT base de Go.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `config/providers.yaml` | 5 providers `opencode-*` (base_url zen/go/v1) |
| `config/router.yaml` | matrix + tools_chain apuntando a OpenCode Go; Groq/Ollama fallback |
| `apps/core/src/jarvis_core/router/classifier.py` | `_CHITCHAT_PATTERNS` + `is_chitchat` |
| `apps/core/src/jarvis_core/orchestrator.py` | `_prune_stale_snapshots` (KI-25); paths de chat 480-560; `_cli_agent_stream` (el lento) |
| `docs/roadmap.md` §5.0 | spec Router v2 (clasificador híbrido + tiers) |

## How to resume
```bash
cd /home/javier/coding/jarvis/apps/core && uv run pytest -q   # 659 passed, 4 skipped
# Próximo: Router v2 (Phase 5.0) que absorbe KI-28. Empezar por el clasificador
# semántico sembrado con peticiones reales. DISCUTIR alcance con Javier antes de codear.
# BrowserOS (si se prueba browser): ~/apps/BrowserOS.AppImage --appimage-extract-and-run ; MCP :9000.
# OpenCode Go ya activo (OPENCODE_API_KEY en .env). Default provider = opencode-fast.
```

---
Last updated: 2026-06-17 (cierre bloque 2: OpenCode Go + decisión Router v2)
