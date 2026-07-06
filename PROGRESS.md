# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **Phase 4 — Ecosystem**: **4.2.3 (screenshots browser→PWA) y 4.2.4
(icono mic) SHIPPED 2026-07-06** + backlog chico (pre-extract BrowserOS,
KI-41 resuelto). Handoff:
`docs/sessions/2026-07-06-phase-4.2.3-screenshots-backlog.md` (= `latest.md`).

## Done (sesión 2026-07-06, 9ª — 4.2.3 + backlog)
- **4.2.3**: turno con `browser_*` → tras `done`, screenshot JPEG q60 del
  BrowserOS → `MediaCache` en memoria (LRU 16, TTL 10 min, nunca disco) →
  evento WS `attachment` → burbuja imagen autenticada en la PWA. E2E live
  completo (attachment + media 200 / anon 401).
- **4.2.4**: PTT con SVG inline (mic de trazo fino sobre base ◆), pulso
  ripple al grabar.
- **Pre-extract BrowserOS**: `scripts/extract-browseros.sh` +
  `_resolve_appimage` (launch sin re-extracción por arranque). Ejecutado.
- **KI-41 resuelto**: `ExecStartPre=wait-for-host-ip.sh` en la user unit
  (espera la IP de Tailscale ≤90s); validado con restart, falta boot real.
- Core **864** tests (+18). Rama `hub-2026-07-03` ya no existía.

## Next (por orden)
1. **Re-test desde el iPhone** (Javier): voz EN/ES con/sin pin, PTT nuevo
   (icono), multi-oración, confirm una-vez-por-sesión, **burbuja de
   screenshot tras un turno de browser**.
2. **5.0 Router v2** (KI-28, dolor #1) — recomendada y pospuesta a propósito
   hoy; sesión de diseño + primera rebanada.
3. Backlog: cancel de turno por WS, KI-36 (eco), KI-40 (modo auto),
   wake-word cp312, validar KI-41 en boot real.

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/gateway/media.py` | MediaCache + GET /v1/media (nuevo) |
| `apps/core/src/jarvis_core/gateway/api.py` | attachment post-done + protocolo WS |
| `apps/core/src/jarvis_core/tools/builtins/browser/session.py` | screenshot_page, _resolve_appimage |
| `apps/mobile-pwa/components/Chat.tsx` | burbuja imagen + MicIcon SVG |
| `scripts/extract-browseros.sh` | pre-extracción idempotente del AppImage |
| `scripts/systemd/wait-for-host-ip.sh` | espera de IP para KI-41 |
| `docs/sessions/2026-07-06-phase-4.2.3-screenshots-backlog.md` | handoff completo |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
# Tests: core 864 ✅ · e2e 4.2.3 live ✅ · servicio jarvis-core redeployado
# Siguiente: re-test iPhone → 5.0 Router v2 (diseño + slice 1).
```

---
Last updated: 2026-07-06 15:45 (4.2.3 + 4.2.4 + backlog; pendiente de Javier: re-test iPhone).
