# Session handoff — LLM → OpenCode Go + plan Router v2 (absorbe KI-28)

## Date
2026-06-17 (segundo bloque del día; el primero fue KI-25, ver
`2026-06-17-ki25-snapshot-prune.md`)

## Phase / sub-phase
Cierre de "Browser sólido" + **giro de proveedor LLM**. Decisión de dirección para lo siguiente:
**Router v2 (Phase 5.0)**. Commits en `main`: `9f684ad`, `b726196` (+ los de KI-25 `a889992`,
`99aba45`).

## Contexto / pregunta del usuario
Javier no tenía claro qué servicio usábamos para voz/LLM, y pagó **OpenCode Go** (suscripción
$10/mes, muchos LLMs en ventana de 5h). Preguntó si podíamos usar Go (API o CLI) para las
respuestas de Jarvis, para que **lo único pagado sea OpenCode Go**.

## What was done
1. **Aclarado el stack de voz** — STT: Groq `whisper-large-v3-turbo` (free tier ~2000 req/día).
   TTS: **EdgeTTS** (Microsoft, gratis, sin key) — NO es Groq. Groq además era el LLM de chat.
2. **LLM migrado a OpenCode Go** (`9f684ad`, config-only — el registry ya soporta
   `kind: openai_compatible`):
   - Endpoint OpenAI-compatible `https://opencode.ai/zen/go/v1` (verificado live: `/models` da
     19 modelos del plan Go). `OPENCODE_API_KEY` en `.env` (pegada por Javier).
   - **STT sigue Groq, TTS sigue EdgeTTS.** Solo cambió el LLM.
   - Mapeo (`providers.yaml` + `router.yaml`): rápido=`minimax-m3`; razonamiento+tools=`kimi-k2.6`
     (tool_calls limpios verificados live); fallbacks `glm-5.1`/`qwen3.7-plus`/`deepseek-v4-pro`.
     Groq/Ollama quedan como fallback. **Default provider = opencode-fast.**
   - **deepseek-v4-flash descartado para "rápido":** es thinking obligatorio no apagable
     (`reasoning_effort:none`→400, `thinking:false` ignorado) → lento. minimax-m3 responde directo.
   - **Privacidad D4:** solo modelos de PAGO de Go (las variantes `*-Free` de Zen entrenan con
     inputs). Los de pago son zero-retention. Cumple D4 (a diferencia de NIM).
3. **Fix clasificador (`b726196`, [[KI-29]]):** "¿cómo estás hoy?" tardaba **~20s** porque "hoy"
   disparaba `needs_realtime` → CLI de opencode. `_CHITCHAT_PATTERNS` lo marca chat-only.
   Quirúrgico (no rompe "Wordle de hoy"). 4 tests. **Re-probado por Javier: ya responde bien.**

## Decisión de arquitectura (clave)
**"STT Groq + LLM OpenCode Go"** — la idea principal de Javier. NO meter Groq como generador de
respuestas (el "híbrido" que ofrecí se descartó). Aceptamos el **TTFT ~2s** del gateway de Go
([[KI-30]]) como precio de tenerlo todo en Go. Javier: "mejor que antes, no tan rápido como Groq,
vamos probando".

## Next — decidido (NO ahora; "es tarde, seguir luego")
**Router v2 (Phase 5.0) unificado con [[KI-28]].** Spec en `docs/roadmap.md` §5.0.
- **Por qué juntos:** KI-28 (no entra al navegador con lenguaje natural) y la fragilidad del
  clasificador (parches whack-a-mole como el de "hoy") son el MISMO problema: clasificación de
  intención por keywords. El **clasificador semántico** de Router v2 los resuelve de raíz.
- **Plan de arranque (sub-fases <2h):** (a) clasificador semántico (`SentenceTransformerEmbedder`
  ya existe, <50ms, kNN/lineal + confianza, sin JSON), **sembrado con las peticiones reales de
  Javier**, incluida intención de browser → resuelve KI-28; (b) execution tiers en `router.yaml`
  aplicados también a los paths de CLI (`run_opencode`, coding-agent).
- **OJO:** Router v2 NO baja el TTFT de Go (eso es gateway, KI-30).

## How to retake
1. Lee este handoff + `PROGRESS.md` + `docs/known-issues.md` (KI-28 vía Router v2; KI-29 fix
   clasificador; KI-30 latencia Go) + `docs/roadmap.md` §5.0.
2. Memorias: [[project_llm_voice_stack]], [[project_browser_entry_detection_ki28]].
3. **Primer paso:** discutir con Javier el alcance del clasificador semántico (qué categorías,
   qué peticiones reales sembrar) ANTES de codear (CLAUDE.md).

## Tests / validation status
- Unit: ✅ 659 passed, 4 skipped. Ruff limpio. Mypy 0 nuevos.
- Live: ✅ OpenCode Go chat + tool-calling verificados; fix clasificador re-probado por Javier.
- ⬜ Router v2 sin empezar.

## Commits
`9f684ad` feat(router): route LLM through OpenCode Go · `b726196` fix(router): chitchat temporal
no va al CLI realtime. En `main`.
