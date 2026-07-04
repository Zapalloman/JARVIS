# Jarvis — PROGRESS.md

## Goal
Asistente personal IA 24/7, multi-LLM, multi-dispositivo. Roadmap en `docs/roadmap.md`.

## Current phase / status
Roadmap **Phase 4 — Ecosystem (multi-device)**. **Sesión 2026-07-03 (4ª) CERRADA:**
**4.1 Server mode + tunnel — core shipped y validado e2e en el hub.** Gateway
con auth de dispositivos (pairing → token bearer hasheado), orchestrator dentro
del server (WS `/v1/chat` streaming), confirmaciones human-in-the-loop por WS
(fail-closed), docs de Tailscale. **ST-21 ✅:** Tailscale instalado en Hub +
iPhone, healthz OK desde el teléfono vía tailnet; bind solo-tailnet verificado.
**4.1 completa.** También quedó **cerrada 2.8** en el roadmap (Fases A/B/C/D
shipped o descartadas con datos).
Handoff completo: `docs/sessions/2026-07-03-phase-4.1-server-mode-pairing.md` (= `latest.md`).

## Done (sesión 2026-07-03, 4ª — Phase 4.1)
- **Revisión del avance previo de Javier (Fase D):** aprobado; fix menor de
  `TIMING prefetch` (medía acumulado, no por provider) + roadmap 2.8 cerrado
  (`5e57b7a`).
- **`gateway/` nuevo en core:** `devices.py` (DeviceStore con tokens SHA-256 en
  `data/devices.json` 0600 + PairingCodes de un solo uso/TTL en archivo),
  `auth.py` (`require_device` sobre `HTTPConnection` — sirve HTTP **y** WS;
  401 / close 1008 antes del accept), `api.py` (`POST /v1/pair`,
  `WS /v1/chat` con eventos `session`/`token`/`done`/`confirm_request`/`error`),
  `confirm.py` (ContextVar por conexión; sin canal/timeout ⇒ **denegado**),
  `runtime.py` (stack completo del orchestrator en el lifespan, best-effort).
- **Auth en todo:** solo `/healthz` y `POST /v1/pair` quedan abiertos; STT/TTS
  (HTTP y WS) exigen token de dispositivo emparejado. `?token=` para WS de
  browser (PWA 4.2).
- **CLI:** `jarvis pair` (código 8 chars, TTL 5 min) + `jarvis devices
  list/revoke`. Fix del shorthand `jarvis "<texto>"`: no reconocía sub-typers
  (grupos) como subcomandos.
- **Decisión:** token bearer, NO keypair (ADR 0007 decía keypair) — Tailscale
  ya da cifrado + identidad de red; keypair = hardening Phase 6.3.
- **Validado e2e en el hub (live):** server real → `jarvis pair` → curl
  `/v1/pair` (201; replay 403) → turno WS completo (`opencode-fast` respondió
  en persona "Buenas, señor. Le escucho.") → revoke → 401 inmediato.
- Tests: core **788** (+32 gateway) · host 164 · tui 111 — verdes. Ruff/mypy
  sin errores nuevos (2 ruff + 5 mypy preexistentes en archivos no tocados).

## Next (por orden)
1. **4.2 — Mobile PWA (L):** Next.js en `apps/mobile-pwa/`, push-to-talk,
   audio streaming, continuidad de sesión. El gateway ya expone todo lo que
   necesita (`/v1/chat` WS + STT/TTS + `?token=`). Diseño primero (restricciones
   de mic en iOS Safari).
2. **systemd unit para `jarvis-core` (D8):** template + installer listos
   (`scripts/systemd/jarvis-core.service`, `scripts/install-systemd.sh`);
   **falta que Javier corra** `scripts/install-systemd.sh` (instala unit user,
   enable --now, enable-linger — requiere su autorización, no la de Claude).
3. Backlog: KI-36 (eco acústico), wake-word real (cp312), fast-path familias
   nuevas, Phase 5.0 Router v2 (KI-28 frases naturales), borrar rama remota
   `hub-2026-07-03`, housekeeping sudo (`pacman -Sc`, `journalctl vacuum`).

## Artifacts & paths
| Archivo | Contenido |
|---|---|
| `apps/core/src/jarvis_core/gateway/` | devices, auth, api (pair + chat WS), confirm, runtime |
| `apps/core/src/jarvis_core/app.py` | lifespan (device store + orchestrator) + auth en routers |
| `apps/core/src/jarvis_core/cli.py` | `jarvis pair`, `jarvis devices list/revoke` |
| `apps/core/tests/gateway/` | 32 tests (devices/pairing/auth/WS chat/confirm) |
| `docs/setup/tailscale.md` | instalación, bind al tailnet, pairing, smoke test owner |
| `.env.example` | sección Gateway multi-dispositivo (Phase 4.1) |

## How to resume
```bash
cd /home/javier/coding/jarvis && cat docs/sessions/latest.md   # handoff completo
# Tests: core 788 ✅ · host 164 ✅ · tui 111 ✅
# Siguiente: smoke test iPhone (docs/setup/tailscale.md) → luego 4.2 PWA.
```

---
Last updated: 2026-07-03 (cierre 4ª sesión: Phase 4.1 server mode + pairing + tunnel docs; validado e2e en hub, falta smoke desde iPhone).
