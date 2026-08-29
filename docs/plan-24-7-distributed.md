# Plan — Jarvis 24/7 distribuido (Opción B: cerebro remoto + ejecución distribuida)

> **Estado:** propuesto por el dueño 2026-08-28, aprobado como dirección ("la opción B cubre las cosas necesarias").
> Este documento es el mapa de trabajo multi-sesión para pasar del hub-local (Mac) al estado final:
> **cerebro 24/7 en la VPS + herramientas ejecutándose en el dispositivo que tiene la capacidad** (D7/4.4 generalizado).
> Los handoffs quedan en `docs/sessions/`; el estado operativo en `PROGRESS.md`.

## Visión (el dueño, textual)

> "Jarvis prendido 24/7, me conecto desde cualquiera de mis dispositivos en cualquier momento, y en
> estos se corren las herramientas que sean. Si estoy en mobile y le pido al core mostrarme algo en
> pantalla, [el móvil] no tiene esas herramientas."

Es exactamente el modelo de **nodos que anuncian capacidades** y el hub **despacha la tool al nodo que
puede ejecutarla** (D7 / patrón `host_*` del USB-extender, Phase 4.4). Hoy el dispatcher ejecuta TODAS
las tools localmente en el hub — esa es la pieza que no existe.

## Estado actual (qué hay vs qué falta)

| Pieza | Estado |
|---|---|
| Conectividad (Tailscale en el Mac) | ⬜ no instalado; `JARVIS_HOST=127.0.0.1` |
| Cerebro 24/7 (VPS con core) | ⬜ no instalado |
| **Ejecución distribuida** (registro de capacidades + RPC de tools + agente-nodo + consentimiento) | ⬜ **NO construido** (Phase 4.4 generalizado) |
| TUI / host-client como "thin client" (conectarse a un hub remoto por WS) | ⬜ no existe (TUI embece el cerebro hoy) |
| Hardening (backups, observabilidad, watchdog) | ⬜ Phase 6 sin empezar |
| Voz/browser/screenshots desde el móvil con el Mac de hub | ✅ parcial (4.2.3: screenshots a PWA; BrowserOS en el Mac) |

## Fases (por dependencia)

### Fase 0 — Conectividad (prerequisito de todo)
- Tailscale en el Mac hub + `JARVIS_HOST=<ip tailnet>` + reinicio del gateway.
- Re-test PWA e2e desde el iPhone contra el Mac (revalida ST-21/22 en Mac).
- **Entrega:** Jarvis alcanzable desde cualquier dispositivo YA (Mac como hub).
- **Tamaño:** ~15 min + 1 login SSO del dueño.

### Fase 1 — Cerebro 24/7 en la VPS
- VPS unida al tailnet (`tailscale up`).
- Core en la VPS: `uv` + deps (`voice` extra), `.env` (OPENCODE_API_KEY, JARVIS_MASTER_KEY, timezone),
  migrar `data/jarvis.db` + `lancedb` del Mac o arrancar limpio.
- Servicio: systemd (equivalente launchd del Mac).
- STT/TTS en la VPS (Parakeet/Kokoro CPU) para voz sin el Mac.
- **Entrega:** cerebro 24/7; móvil chatea/voz aunque el Mac esté apagado.
- **Tamaño:** ~1 sesión.

### Fase 2 — LA PIEZA GRANDE: ejecución distribuida (D7/4.4)
- **Registro de capacidades:** protocolo + persistencia de "qué tiene cada nodo"
  (screen, browser, mic, speaker, files, OS). Nada existe.
- **RPC de tools:** el hub despacha `{tool, args}` al nodo capaz; el nodo corre un agente ligero y
  devuelve el resultado. Generalización del patrón `host_*` de 4.4.
- **Agente-nodo:** proceso ligero por dispositivo. Mac: reusar host-client/core (ya tiene browser+voz).
  Móvil: alcance limitado (I/O + pantalla; no ejecuta tools arbitrarias).
- **Consentimiento en nodos ajenos:** tools en nodo temporal exigen consentimiento por sesión (D11/4.4).
- **Arranque recomendado:** UNA capacidad primero (browser/screen — el caso del dueño), no todas.
- **Tamaño:** ~3-5 sesiones.

### Fase 3 — Clientes como thin clients
- **TUI modo remoto:** conectarse al hub por WS (hoy embece el cerebro en `app.py:_boot_orchestrator`).
- **host-client modo remoto:** loop de voz contra un gateway remoto (la PWA ya lo hace; host-client no).
- **PWA:** screenshots ya están; quizá más tools "de pantalla".
- **Tamaño:** ~2 sesiones.

### Fase 4 — Hardening (antes de confiar la VPS desatendida)
- Backups nocturnos cifrados de memoria (roadmap 6.2).
- Observabilidad: health, métricas, logs estructurados (6.1).
- Watchdog / degradación elegante (6.4).
- **Entrega:** un hub que sobrevive una semana sin atención.
- **Tamaño:** ~2 sesiones.

## Decisiones de producto pendientes (bloquean partes de Fase 2)
1. **¿Dónde "se muestra" en pantalla?** cuando el dueño pide "muéstrame algo" desde el móvil:
   - (a) BrowserOS en el Mac (necesita que el Mac esté encendido — es el "browser supervisado" actual),
   - (b) browser headless en la VPS (solo screenshot, nada que ver en vivo),
   - (c) la pantalla del propio móvil (renderizar en la PWA).
   - Afecta el diseño del agente-nodo y del RPC de browser.
2. **Alcance de tools en el móvil:** solo I/O + pantalla, o más.
3. **Voz/biometría:** el voiceprint se queda en el nodo (verificador local, ya es así en host-client);
   el hub solo recibe "verificado sí/no" (ADR 0004). Confirmar en el diseño del agente-nodo.

## Orden recomendado de ejecución
**Fase 0** (valor inmediato) → **Fase 1** (cerebro 24/7 con lo que ya existe) → **Fase 2** (ejecución
distribuida, empezando por browser/screen) → **Fase 3** (clientes remotos) → **Fase 4** (hardening).

## Enlaces
- Topología y nodos: `docs/architecture.md` §3.6 (D7), ADR 0007.
- VPS como servidor 24/7: `docs/roadmap.md` §6.5, ADR 0008.
- USB-extender (patrón `host_*` + consentimiento): `docs/roadmap.md` §4.4.
- Hardening: `docs/roadmap.md` Phase 6.