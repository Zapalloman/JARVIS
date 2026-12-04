# Reminders — "Recuérdame a las 8 sacar la basura"

Say or type it; Jarvis saves it on the Hub and confirms the exact time it understood. No LLM decides this: fixed patterns on your own turn.

## What it understands
- Relative: "en 20 minutos", "en media hora", "en 2 horas".
- Clock: "a las 8", "a las 22:15", "a las 4 de la tarde", "a las 9 pm", "a las 7 hrs".
- Day: "hoy", "mañana", "pasado mañana", a weekday ("el martes").
- "A las 8" with no part of day means the next 8:00 or 20:00, whichever comes first. The confirmation always says which.
- No time ("recuérdame mañana comprar pan"), or a time already past today: Jarvis asks instead of guessing.
- "¿Qué recordatorios tengo?" lists pending ones; "Cancela el recordatorio de la basura" cancels the one that matches.

## Where they go
- Stored in `data/reminders.json` (git-ignored, mode 0600).
- While the service runs, a loop checks every 15 s and fires each due reminder once. One that came due while the service was down fires on start, marked "atrasado".
- Delivery: a desktop notification on the Hub (macOS Notification Center or Linux `notify-send`). Other surfaces register as notifiers.
- PWA endpoints (paired devices only): `GET /v1/reminders` (pending and recent), `DELETE /v1/reminders/{id}`.

## Planned
- Reach the iPhone when the PWA is closed (Web Push) and speak them on the Hub. Needs a decision on HTTPS for the PWA.
- A reminders panel in the PWA.
- Recurring reminders and routines ("cada domingo revisa Canvas").
