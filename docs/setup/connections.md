# Connections — signing Jarvis into the services it uses

Jarvis operates your accounts through the BrowserOS browser. BrowserOS keeps sessions like any browser, so you sign in once per service and Jarvis reuses the session. **Jarvis never stores, reads or types passwords.**

## Commands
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

## Planned (phase 2)
- A "Conexiones" screen in the PWA, and the voice request "¿en qué estoy conectado?".
- When a task hits a sign-in page for a service that is not on the list, offer to add it.
- A morning check that warns about expired sessions; this depends on routines.
