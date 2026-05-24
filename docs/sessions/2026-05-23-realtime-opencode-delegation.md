# Session handoff — Phase 3f: realtime via opencode delegation ✅

## Date
`2026-05-23`

## Phase / sub-phase
- **Phase 3f ✅ COMPLETADA** (con pivot vs plan original)
- **ST-16 ✅ VERIFICADO LIVE** por el usuario
- **KI-09, KI-12, KI-13, KI-14 cerrados**
- **Phase 3d desbloqueada** (Productividad — Gmail/Calendar/Drive)
- Próximo elegido por el usuario: **Phase 1.7 polish visual** (TUI animations)

## Goal of this session
Resolver definitivamente la cadena de bugs de tool-calling que persistía
después de 3 sesiones de parches. El usuario pidió análisis de root cause
en vez de seguir parchando.

## Pivot vs plan 3f original
El plan original (handoff `2026-05-20-kimi-bridge-architecture.md`)
proponía Kimi K2.6 como tool executor. Live test mostró que Kimi sí emite
tool_calls limpios PERO los datos siguen siendo stale (web_search → ddgs
cacheado). Pivotamos a **opencode CLI como tool executor** (GitHub
Copilot backend, $0.00) con un wrapper anti-hallucination.

## Arquitectura final (3-way routing)
```
Classification
├── needs_realtime (precios, clima, noticias, "actual", "hoy", "ahora")
├── needs_action_tool (guardar, ejecutar, abrir, send, schedule)
└── neither → pure chat

Orchestrator.begin_stream / process_text:
├── needs_realtime=True   → _cli_agent_stream → opencode → Scout reformat
├── needs_action_tool=True → _tool_aware_stream → Scout tool loop (9 tools)
└── else                  → provider.chat_stream SIN tool schemas
                            + persona variant CHAT_ONLY_GUIDANCE
```

### Dispatcher reducido 18 → 9 tools
- **Borrados** (opencode los cubre con APIs reales): `web_search`,
  `web_fetch`, `browser_open/click/extract/fill/close`, `shell_run`,
  `code_run`.
- **Conservados** (acceso local que opencode no tiene): `get_time`,
  `recall`, `file_read/write`, `app_launch`, `knowledge_search`,
  `coding_agent` + variants.

### Wrapper anti-hallucination (`cli_agent.py`)
- Sentinel `NO_DATA` para refusal explícito.
- Directiva "REQUIRED: use real tools, PROHIBITED: training data".
- **Timezone block** inyectado para disambiguar lugares (sin esto,
  opencode/Gemini resolvía "Santiago" a Spain en vez de Chile).
- Output format estricto: ONE short sentence con dato concreto.

### Anti-mix injection (`orchestrator._inject_realtime_data`)
Ex-wrapper "[Dato obtenido en tiempo real: X] Responde con este dato
preciso" era demasiado suave — Scout mezclaba training+opencode ("$3,716.79
dólares, no; ... $2,114.79"). Reemplazado con directiva all-caps numerada
que prohíbe explícitamente "aproximadamente", "no;", "según otra fuente".

## Bugs adicionales encontrados live y arreglados

1. **Scout emite phantom `<function=web_search(...)>>` como texto** en
   chat puro porque la persona advertise tools en system prompt aunque la
   API no los reciba → nuevo `CHAT_ONLY_GUIDANCE` que prohíbe explícitamente
   sintaxis de tool-call. `_rebuild_messages_without_tools` reconstruye el
   system prompt con `tools=()` antes del chat-only branch.

2. **TTS pausa dentro de "76.829,60"** (EdgeTTS interpreta cada `.` como
   fin de frase) → `_SENTENCE_RE` ignora `.` entre dígitos
   (lookbehind/lookahead); `strip_for_tts` colapsa `digit.digit → digitdigit`
   antes de mandar a EdgeTTS.

3. **PortAudio -9998** con `JARVIS_SPEAKER_DEVICE=9` (spdif, 0 canales
   out) → `player._resolve_output_device()` valida en construcción y cae a
   default del sistema con warning. `.env` actualizado a `=14` (pulse).

4. **Whisper alucina "Subtítulos por Amara.org"** sobre silencio →
   `transcript_filter.is_whisper_hallucination` deny-list (ES+EN+YouTube
   training leaks).

## Tests
- Core: **541 passed**, 4 skipped (+ live opencode test optional)
- Host-client: **109 passed** (+19 nuevos para transcript_filter + player resolver)
- TUI: **29 passed** (+9 nuevos para extract_sentences + strip_for_tts)
- **Total: 679 verdes**

## Commits
- `2f5e648` feat(realtime): force opencode to search, refuse instead of hallucinate
- `62a4a6d` fix(audio+stt): auto-fallback bad speaker device, drop Whisper Amara hallucinations
- `0e25230` fix: action-tool routing, anti-mix prompt, TTS number cadence
- `32c944c` fix(persona): strip tool ads from chat-only system prompt

## Verificación live (usuario)
| Query | Resultado | OK |
|---|---|---|
| "qué temperatura en Santiago" | "7°C con neblina, señor" | ✅ (era 35°C inventado) |
| "precio del Bitcoin" | "$76,793.51 USD, señor" | ✅ (1¢ de delta) |
| "y ethereum" (chat puro corto) | "no puedo verificar ese dato en este momento, señor" | ✅ (antes raw function call) |
| "Wordle de hoy" | palabra real del día | ✅ |
| TTS de números | sin pausas raras dentro de "76.829,60" | ✅ |

## Lessons learned (memoria nueva)
- `feedback_root_cause_first.md` — Tras 2 parches fallidos en la misma
  clase de bug, **STOP y diagnóstico con logs antes del siguiente intento**.
  Saltarse este paso costó 3 sesiones en este caso.

## What is NOT done (carry-over)
### Phase 1.7 polish visual — siguiente sesión (elegido por usuario)
El TUI shell básico existe pero las animaciones (typing dots, idle breath,
streaming token render, header con scanlines) están pendientes. Ver
`docs/roadmap.md` § 1.7 — el contrato visual ya estaba documentado.

### Backlog menor (no bloquea)
- KI-04 Cost tracking acumulativo
- KI-05 jarvis-tui sin `cd`/wrapper
- KI-07 Browser session persistence (puede deprecarse — borramos browser tools)
- KI-10 pipewire-alsa silent failure (documentar en setup)
- KI-11 Ambient stream STT sin language hint

### Phase 3d (Gmail/Calendar/Drive) — ahora desbloqueada
Lista para abrir cuando se quiera. Probablemente vía MCP connectors o
delegando a opencode (que ya tiene Gmail OAuth si se configura).

## How to retake
```bash
cd apps/core && uv run pytest -q   # 541 passed, 4 skipped
cd ../tui    && uv run pytest -q   # 29 passed
cd ../host-client && uv run pytest -q  # 109 passed
```

Para continuar con Phase 1.7:
1. Auditar `apps/tui/src/jarvis_tui/app.py` — qué widgets existen, qué falta.
2. Mockup ASCII de las animaciones objetivo (typing dots, idle breath).
3. Implementar incrementalmente con tests.
