# Session handoff — Phase 1.7b: TUI polish + HUD panel + persona name-tolerance

## Date
`2026-05-23` (continuación de la sesión anterior — `2026-05-23-realtime-opencode-delegation.md`)

## Phase / sub-phase
- **Phase 1.7b ✅ COMPLETADA** — pulido visual del TUI (Stark HUD vibe)
- **Persona patch ✅** — tolerar variantes STT del nombre "Jarvis"

## Goal of this session
1. Hacer que el TUI se vea vivo INCLUSO en una captura quieta (sin animaciones).
2. Añadir el panel lateral con telemetría real para la vibra MCU.
3. Hacer que Jarvis NO corrija al usuario cuando STT escucha mal su nombre.

## What was done

### 1. Pulido visual incremental — tres pasadas
**Iteración 1 (commit `d20f801`)** — animaciones puras:
- `HeaderTitle` con breath cycle de 6 frames cyan.
- `ScanlineBar` con sweep de 6 chars cruzando la pantalla cada ~16s.
- `VoiceIndicator` con animación por estado (dots/pulse/spinner/waveform).
- Streaming cursor `▌` parpadeando al final del mensaje en vuelo.

**User feedback:** "literalmente no cambió nada, solo se ve la línea de arriba". En una captura estática solo el scanline es visible — las otras animaciones requieren movimiento para apreciarse.

**Iteración 2 (commit `4969031`)** — estructura visible al reposo:
- Borde redondeado cyan en `ConversationPane` con título "conversación".
- Splash ASCII con logo + 3 prompts sugeridos cuando la conversación está vacía.
- Labels de hablante en colores distintos: `tú` ámbar bold (#ffb74d), `jarvis` cyan bold (#4fc3f7).
- Header bump de 1 row a 3 (rounded cyan border + content row).
- Input bar con borde redondeado y chevron `▌` en placeholder.
- Logotype actualizado a `◆  J A R V I S` con breath más contrastado (#82e9ff → #0288d1).

**User feedback:** "le falta más esa vibra como en el MCU". Adjuntó imagen del Stark Industries HUD (paneles laterales, telemetría densa, glyphs circulares).

**Iteración 3 (commit `007be31`)** — panel HUD lateral:
- Nuevo widget `SystemPanel` docked a la derecha (34 cols).
- Tres secciones con datos REALES (no decorativos):
  - **✦ SISTEMA**: provider, model, voz (animada por estado), tokens, sesión
  - **✦ RUTEO**: clase (difficulty/sensitivity), modo (chat/realtime/action)
  - **✦ HERRAMIENTAS**: lista de tools registrados con glyph ⊙
- Wired desde el orchestrator: boot setea provider+tools; refresh timer 0.4s actualiza voz; cada turn empuja classification/mode/tokens/session.

### 2. Persona: tolerar variantes STT del nombre
**Problema observado:** Whisper small/cpu transcribe "Jarvis" como "Yarvis", "Yarbis", "Yardis", "Jervis", etc. Cuando Jarvis recibe "¡Hola Yarbis!" responde con "Me llamo Jarvis, no Yarbis" — corte de flujo conversacional innecesario.

**Fix:** nueva regla en `OPERATING_PRINCIPLES` que whitelistea las variantes comunes y prohíbe explícitamente corregir la pronunciación. Solo menciona su nombre si el señor lo pregunta.

Test añadido en `test_persona.py::test_persona_tolerates_mispronounced_name`.

### 3. Bug pillado durante el trabajo
Definir `_render()` en subclase de `Static` shadow al `_render()` interno de Textual (que debe retornar el visual). Resultado: `NoneType.get_height` crash en layout pass inicial. Renombré helpers a `_redraw` / `_compose_line` / `_format_frame` / `_format_panel`. Las funciones puras quedaron extraídas para tests sin asyncio loop.

## Decisions taken

- **Densidad informativa vs minimalismo**: el primer pase fue muy limpio pero el usuario explícitamente quería más densidad (Stark HUD). Pivot a panel lateral con telemetría real (no widgets decorativos).
- **Datos reales, no simulados**: el SystemPanel muestra solo valores del estado real (provider, voz, tools registrados, último turno). Cero datos falsos / fake CPU bars / sparkles aleatorios.
- **Animaciones lentas**: 4.2s breath, 16s scanline sweep, 0.4s voz refresh. Suficiente para "vivo", insuficiente para distraer.
- **Pure render functions extraídas**: todos los widgets exponen `_format_*` puros para testabilidad sin asyncio. Patrón replicable.
- **STT tolerance en persona**: en vez de filtrar las variantes en el transcript filter (que sería frágil), instruir al LLM que las acepte. Más flexible si aparecen variantes nuevas.

## Tests / validation status

- Core: **542 passed**, 4 skipped (+1 test nuevo de persona name-tolerance)
- Host-client: **109 passed**
- TUI: **62 passed** (+33 nuevos: HeaderTitle, VoiceIndicator, ScanlineBar, ConversationPane streaming, SystemPanel)
- **Total: 713 verdes**
- ST-16 verificado live por usuario en sesión anterior.

## Verificación live (usuario)
| Test | Resultado |
|---|---|
| Iteración 1: animaciones | ⚠️ "no cambió nada" (motion no visible en captura) |
| Iteración 2: borders + splash + colores | ✅ visible al rest, pero faltaba "vibra" |
| Iteración 3: panel HUD lateral | ⏳ pendiente confirmación final del usuario |

## Commits de la sesión
- `d20f801` — feat(tui): Phase 1.7 visual polish — alive-feeling header + voice + stream
- `4969031` — feat(tui): visible-at-rest visual structure — borders, splash, role colors
- `007be31` — feat(tui): right-docked HUD telemetry panel — MCU dashboard vibe
- `_pendiente_` — feat(persona): ignore STT mispronunciations of "Jarvis" + docs

## What is NOT done (carry-over)

### TUI fine-tuning (post-user-feedback)
Una vez el usuario confirme la iteración 3, posibles ajustes finos:
- Ancho del SystemPanel (34 cols vs más / menos)
- Densidad de la sección HERRAMIENTAS (¿collapse si hay >8 tools?)
- Color del provider en SISTEMA (ahora blanco, podría ir cyan para destacar)
- Animación pulsante en el ⊙ glyph cuando una tool se acaba de usar
- Mini-sparkline de tokens por turno (las últimas 10 respuestas)
- Costo acumulado (KI-04)

### Phase 3d (Gmail/Calendar/Drive) — desbloqueada
Ya está libre. Plan original: integración vía MCP connectors o delegación a opencode con OAuth. Ver `docs/roadmap.md` § 3d.

### Backlog menor (no bloquea)
- KI-04 cost tracking acumulativo
- KI-05 `jarvis-tui` sin `cd`/wrapper
- KI-07 Browser session persistence (probablemente deprecable — borramos browser tools)
- KI-10 pipewire-alsa silent failure (documentar)
- KI-11 Ambient stream STT sin language hint

## How to retake
```bash
cd apps/core && uv run pytest -q       # 542 passed
cd ../host-client && uv run pytest -q  # 109 passed
cd ../tui && uv run pytest -q          # 62 passed
```

Para abrir el TUI con todas las mejoras:
```bash
cd apps/tui && uv run jarvis-tui
```

Lo que vas a ver al rest:
- Header de 3 rows con borde cyan + "◆ J A R V I S" pulsando
- Scanline barriendo bajo el header cada 16s
- Conversation pane con borde + splash o mensajes con labels coloreados
- Panel derecho fijo con SISTEMA / RUTEO / HERRAMIENTAS
- Input bar con borde + chevron `▌`
- "Yarbis", "Yarvis", "Jervis" etc. ya no son corregidos — Jarvis responde normalmente
