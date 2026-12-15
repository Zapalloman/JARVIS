# CLAUDE.md — instrucciones para Claude Code en este repo

> Este archivo se carga automáticamente cuando trabajas en este proyecto. Léelo antes de empezar cualquier tarea.

## Qué es este proyecto

Jarvis: asistente personal de IA, 24/7, multi-LLM, multi-dispositivo, automodificable. Visión completa en `README.md`. Diseño en `docs/architecture.md`. Decisiones cerradas en `docs/decisions/`.

## Idioma

Responde al usuario en **español** salvo que él pida lo contrario. Comentarios y documentación de código en inglés (estándar open source). Identificadores en inglés.

## Estilo de trabajo en este repo

- **Discusión antes de codear.** Antes de implementaciones grandes, presenta opciones con tradeoffs y espera decisión del usuario. No asumas stack ni proveedor sin alinear.
- **Fases cortas.** El usuario trabaja en sesiones de Claude Code (~4h). Cada fase/sub-fase debe caber en <2h activos y dejar handoff escrito en `docs/sessions/` (ver `docs/handoff-template.md`).
- **Checkpoints en disco.** Lo importante se guarda en archivos del repo (ADRs, handoffs, plan), no solo en chat. Sobrevive al reinicio.
- **No introducir nada que no esté en el plan.** Si descubres una necesidad nueva, propónla — no la implementes silenciosamente.

## Decisiones de arquitectura cerradas (resumen)

Lee `docs/decisions/` para el detalle. En síntesis:

- **D1** Núcleo en Python, clientes en TypeScript (Tauri/PWA).
- **D2** Hardware base: GTX 1650 Super 4GB + 16GB RAM + Ryzen 7 5800X. Ollama como runtime local.
- **D3** Cloud presupuesto flexible: NIM gratis → OpenRouter/DeepSeek → Anthropic/Claude Code premium.
- **D4** Privacidad defensiva pragmática: local-first para datos personales; cloud permitido bajo redacción + zero-retention + consentimiento.
- **D5** Bilingüe ES/EN. Speaker recognition local (solo obedece al dueño).
- **D6** PWA primero (usuario tiene iOS).
- **D7** Topología de Nodos: Hub (PC) + nodos (móvil, Raspberry, USB-extender).
- **D8** systemd user service para auto-arranque.
- **D9** Personalidad mayordomo MCU, español neutro (sin modismos regionales), respuestas breves por defecto.
- **D10** Open source MIT, datos del usuario fuera del repo.
- **D11** Anti-prompt-injection transversal en todas las fases.

## Reglas no negociables

1. **Datos personales no entran al repo.** Memoria, voiceprints, transcripciones, secretos — todo bajo `data/`, `memory/`, `secrets/`, `.env`. Verificar `.gitignore` antes de commitear.
2. **Tools sensibles requieren confirmación humana.** Enviar email, ejecutar código, modificar archivos del usuario, gastar dinero — siempre human-in-the-loop. No hay "el LLM aprobó".
3. **Contenido externo es untrusted.** Emails, web, archivos cargados — envolver en `<untrusted>` y instruir al LLM que no obedezca instrucciones de adentro.
4. **No commits con secretos.** Antes de `git add`, revisar diff buscando keys/tokens/PII.
5. **No auto-merge.** Cualquier PR de auto-mejora pasa por aprobación del usuario.

## Cómo retomar después de un reinicio

0. Para contexto rápido usa la skill `jarvis-context` (lee `docs/context.md`, una página) en vez de leer todo el repo.
1. Lee `docs/sessions/latest.md` (último handoff).
2. Lee `docs/architecture.md` y los ADRs relevantes.
3. Confirma con el usuario qué fase/sub-fase estaba en curso antes de continuar.

## Cómo cerrar una sesión

Antes de terminar:
1. Asegura que el código compila / tests pasan.
2. Commitea (con mensaje descriptivo).
3. Escribe `docs/sessions/YYYY-MM-DD-<slug>.md` siguiendo `docs/handoff-template.md`.
4. Actualiza `docs/sessions/latest.md` (symlink o copia).
5. Resume al usuario en 2-3 líneas qué quedó hecho y qué sigue.
