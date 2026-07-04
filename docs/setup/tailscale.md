# Tailscale — acceso remoto al Hub (Phase 4.1)

> ADR 0007: los nodos fuera de la LAN llegan al Hub por túnel, **Tailscale por
> defecto**. Tailscale opera a nivel de OS (WireGuard gestionado); Jarvis solo
> necesita bindear su gateway a la interfaz del tailnet. No hay código de
> Jarvis específico de Tailscale.

## 1. Instalar Tailscale en el Hub (Arch)

```bash
sudo pacman -S tailscale
sudo systemctl enable --now tailscaled
sudo tailscale up
```

`tailscale up` abre el navegador para autenticarse (cuenta Google/GitHub/etc.).
Después:

```bash
tailscale ip -4      # p.ej. 100.101.102.103 — la IP estable del Hub en el tailnet
tailscale status     # dispositivos del tailnet y su estado
```

## 2. Instalar Tailscale en el dispositivo (iPhone)

App **Tailscale** desde el App Store → misma cuenta → el iPhone entra al
tailnet y ve al Hub por su IP `100.x.y.z` desde cualquier red (4G incluido).

## 3. Bindear el gateway de Jarvis al tailnet

En `.env` del Hub:

```dotenv
# IP del tailnet (tailscale ip -4). NO uses 0.0.0.0 salvo que el firewall
# limite el puerto 8765 a la interfaz tailscale0.
JARVIS_HOST=100.101.102.103
```

Reinicia `jarvis-core` (o el servicio systemd). Con esto el gateway **no** es
alcanzable desde la LAN ni desde internet — solo desde el tailnet, que ya
cifra el tráfico (WireGuard) y autentica los dispositivos a nivel de red.
La auth de aplicación (token de dispositivo) va **encima** de eso.

## 4. Emparejar el dispositivo

En el Hub:

```bash
jarvis pair
# → Código de emparejamiento: XXXX-XXXX (expira en 5 min, un solo uso)
```

En el dispositivo (o desde cualquier shell del tailnet):

```bash
curl -X POST http://100.101.102.103:8765/v1/pair \
     -H "Content-Type: application/json" \
     -d '{"code": "XXXX-XXXX", "name": "iphone-javier", "capabilities": ["mic", "speaker"]}'
# → {"device_id": "…", "token": "jrv_…"}   ← guarda el token; no se re-muestra
```

Gestión:

```bash
jarvis devices list          # dispositivos emparejados + último uso
jarvis devices revoke <id>   # el token deja de valer inmediatamente
```

## 5. Usar el gateway

Todos los endpoints salvo `/healthz` y `POST /v1/pair` exigen
`Authorization: Bearer jrv_…` (o `?token=jrv_…` para WebSockets de browser).

- `WS /v1/chat` — conversación con el orchestrator (protocolo JSON: eventos
  `session` / `token` / `done` / `confirm_request` / `error`; ver
  `jarvis_core/gateway/api.py`). Las tools sensibles piden confirmación por
  el mismo socket y **se deniegan** si no respondes a tiempo.
- `POST /v1/stt/transcribe`, `WS /v1/stt/stream` — STT.
- `POST /v1/tts/synthesize` — TTS.

## Smoke test (owner)

1. `curl http://<ip-tailnet>:8765/healthz` desde el iPhone (Safari vale) → `{"status":"ok"}`.
2. `curl` a `/v1/tts/synthesize` **sin** token → 401.
3. Pairing completo (paso 4) → token.
4. Con el token, un turno por WS (o `curl /v1/tts/synthesize`) → responde.
5. `jarvis devices revoke` → la misma llamada da 401.

## Seguridad — decisiones

- **Token bearer, no keypair** (decisión 2026-07-03): sobre Tailscale ya hay
  cifrado + identidad de dispositivo a nivel de red; el token (aleatorio,
  guardado **hasheado** en `data/devices.json`, fuera del repo) identifica el
  dispositivo a nivel de aplicación. Keypair + challenge queda como hardening
  de Phase 6.3 si algún día el gateway se expone fuera del tailnet.
- Códigos de pairing: 8 caracteres sin ambiguos, TTL 5 min, un solo uso,
  hasheados en disco (`data/pairing_code.json`).
- `data/` está gitignored — ni tokens ni códigos entran al repo (regla 1).
