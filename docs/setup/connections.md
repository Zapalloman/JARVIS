# Connections — signing Jarvis into the services it uses

Jarvis operates your accounts through the BrowserOS browser. BrowserOS keeps sessions like any browser, so you sign in once per service and Jarvis reuses the session. **Jarvis never stores, reads or types passwords.**

## In the app
Open the PWA (`/app` on the Hub) and tap the link icon in the chat header to reach **Conexiones**:
- Your accounts as cards, each showing its status (Conectada, Sesión vencida, Sin conectar).
- **Conectar / Reconectar** opens the sign-in page in BrowserOS on the Hub. The card switches to "Esperando inicio de sesión…" and turns green by itself once you are in.
- **Comprobar todo** re-checks every session; an amber banner lists expired ones with a one-click reconnect.
- **Agregar servicio** offers a searchable catalog by category plus "Otro sitio" for any URL. You can name each account and add several accounts of one service.

Endpoints (paired devices only): `GET/POST /v1/connections`, `DELETE /v1/connections/{id}`, `POST /v1/connections/{id}/check`, `POST /v1/connections/{id}/sign-in`.

## Commands (terminal fallback)
```bash
jarvis setup                 # pick services from the catalog (or any URL) and sign in, guided
jarvis conexiones            # check which sessions are active; offers to reopen expired ones
jarvis conexiones --login    # same, reopening expired sessions without asking
jarvis conexiones --listar   # list only, no checks
jarvis conexiones --quitar "Gmail trabajo"
```

## How it works
- **Catalog**: `apps/core/src/jarvis_core/connections/catalog.py`. It is the same for every install and has no personal data.
  - Each service has a signed-in home URL, a sign-in URL and a rule for recognising a signed-out page: a sign-in redirect, or sign-in text for services such as WhatsApp Web that keep the same URL.
  - Canvas and Moodle ask for your institution's address. "Otro sitio" accepts any URL.
- **Your list**: `data/connections.json` (git-ignored, mode 0600).
  - Add several accounts of one service with different labels ("Gmail personal", "Gmail trabajo").
  - Re-run `jarvis setup` to add more, or use `--quitar` to remove one.
- **Status check**: the service's home opens in a background tab. A session is reported as active only when the page stays on the service's own host and is not a sign-in screen. The tab is closed afterwards.
- **Guided sign-in**: the sign-in page opens in front. Sign in with your password manager, a passkey or 2FA. Jarvis polls the tab for up to 5 minutes and marks the service once it reaches the signed-in page. Close the tab to skip a service.

## By chat or voice
Fixed patterns on your own turn (never decided by the LLM, never taken from a page or mail):
- "Conecta Gmail", "Reconecta Gmail trabajo", "Inicia sesión en mi cuenta de Spotify": opens that service's sign-in page in BrowserOS on the Hub, adding catalog services to your list on the fly. Canvas and Moodle need their address, so Jarvis asks you to add them in Conexiones. Anything that is not a service ("conecta la impresora") is a normal turn.
- "¿Qué servicios tengo conectados?", "Muestra mis conexiones": lists each account and its last known status.

## When a task hits a sign-in page
If a browser task stops on a sign-in screen, Jarvis names the service instead of a generic failure:
- A service on your list: "Tu sesión de Gmail trabajo está cerrada… di «reconecta Gmail trabajo»". The card is also marked as expired in Conexiones.
- A catalog service not on your list: offers "conecta Instagram".
- Any other site (sign-in path and sign-in wording on the page): suggests adding it as "Otro sitio".

Google and Microsoft sign-ins serve several services, so the service is told apart by the URL the sign-in returns to (`continue=`) or by the page the task came from.

## Automated check
`uv run --project apps/core python scripts/e2e_connections.py` runs the whole flow against synthetic sites on localhost and the real BrowserOS (16 steps: redirect, Canvas-like and same-URL services; expiry; abandoned sign-in; a sign-in that lands on another host; sign-in walls in a task). The harness flips each fake site's session itself: no password, cookie or real account is used. Last result: `docs/evaluations/2026-12-03-connections-e2e.json`.

## Planned
- A morning check that warns about expired sessions; this depends on routines.
