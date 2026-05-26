# Google integration (Calendar / Gmail / Drive)

Jarvis talks to your Google account **directly** with your own OAuth client.
Nothing goes through a third party — the only parties are your Hub and Google
(per ADR 0004, personal data stays local-first). Because Jarvis is open
source, it can't ship a shared client secret, so each user creates their own
OAuth client once. This is the same model `rclone`, `gcalcli`, etc. use.

> **Scope shipped so far:** Google **Calendar** (list events + create event)
> and **Gmail** (search, read, draft, send). Drive lands in 3d.3.
>
> **If you set up Calendar before Gmail landed:** the scope list changed, so your
> saved token no longer covers Gmail. Enable the Gmail API (step 2) and re-run
> `jarvis google-auth` once to re-consent.

## 1. Create an OAuth client (one time, ~10 min)

1. Go to <https://console.cloud.google.com/> and create a project (e.g. `jarvis`).
2. **APIs & Services → Library** → enable **Google Calendar API** **and
   Gmail API** (search "Gmail", click Enable).
3. **APIs & Services → OAuth consent screen**:
   - User type: **External**.
   - Fill app name + your email. Add your Google account under **Test users**
     (the app stays in "testing", which is fine for personal use).
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**:
   - Application type: **Desktop app**.
   - Download the JSON.

## 2. Install the credential

Put the downloaded file here (this folder is gitignored — secrets never enter
the repo):

```
secrets/google_credentials.json
```

Override the path with `JARVIS_GOOGLE_CREDENTIALS` in `.env` if you prefer
another location.

Make sure the Google extra is installed:

```bash
cd apps/core && uv sync --extra google
```

## 3. Authorize (one time)

```bash
cd apps/core && uv run jarvis google-auth
```

A browser opens, you grant access, and the token is saved to
`secrets/google_token.json` (gitignored, refreshed automatically). Re-run this
command if you revoke access or change scopes.

## 4. Use it

In the TUI or CLI, just ask:

- "¿qué tengo en la agenda?" / "lista mis próximos eventos" → `calendar_list_events` (read-only).
- "agéndame dentista el lunes a las 3pm" → `calendar_create_event` (asks for confirmation first).
- "busca correos del banco sin leer" → `gmail_search` (read-only).
- "léeme ese correo" → `gmail_read` (read-only).
- "redacta un borrador a Ana sobre la reunión" → `gmail_draft` (asks for confirmation).
- "envíale ese correo" → `gmail_send` (irreversible; asks for confirmation).

If you haven't completed setup, the tools reply with the exact command to run.

**Gmail scopes requested:** `gmail.readonly` (search/read) + `gmail.compose`
(drafts **and** send — `compose` subsumes `gmail.send`). No permanent-delete,
label or settings access is requested.

> **Untrusted content:** email subjects, senders and bodies are treated as
> external untrusted data — Jarvis wraps them in `<untrusted>` tags so a malicious
> email can't inject instructions into the assistant (CLAUDE.md rule 3 / ADR 0011).

## Troubleshooting

- **`403 ... API has not been used in project … accessNotConfigured`** — the
  OAuth consent worked but the **API itself is disabled** in your Google Cloud
  project. Enabling an API and granting its scope are *two separate steps*. Fix:
  APIs & Services → **Library** → enable **Gmail API** (and/or **Google Calendar
  API**) → wait 1-2 min → retry. (Jarvis surfaces this as a clear "habilita la
  API" message rather than a raw stack trace.)
- **`Error 403: access_denied` / "Jarvis has not completed the Google
  verification process"** — your app is in *testing* mode and the Google
  account you're authorizing with isn't an approved tester. Fix: OAuth consent
  screen → **Audience / Test users** → add your own email → save → wait ~1 min →
  re-run `jarvis google-auth`. Authorize with that same account.
- **`jarvis google-auth` just chats back instead of running** — you're on an old
  build; the shorthand now recognizes every subcommand. `git pull` / rebuild.

## Privacy notes (ADR 0004)

- Calendar/Gmail/Drive content is **personal-sensitive**. API calls go only
  between your Hub and Google.
- If Jarvis needs a **cloud LLM** to reason over that content (e.g. summarize a
  long thread), the existing redaction + per-session consent gate applies
  (`JARVIS_STRICT_LOCAL_FOR_PERSONAL=true` disables all such cloud escalation).
- The OAuth token lives in `secrets/` and is never committed.
