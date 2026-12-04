"""Fire due reminders: a background loop in the core service.

Delivery goes to every registered notifier. The built-in one shows a desktop
notification on the Hub (macOS ``osascript`` or Linux ``notify-send``); other
surfaces (the PWA, voice) register their own. A reminder that came due while
the service was down fires once on start, marked as late.
"""

from __future__ import annotations

import asyncio
import logging
import platform
import shutil
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from jarvis_core.reminders.store import Reminder, ReminderStore

log = logging.getLogger(__name__)

Notifier = Callable[[Reminder, bool], Awaitable[None]]

TICK_SECONDS = 15.0
LATE_AFTER = timedelta(minutes=2)

_notifiers: list[Notifier] = []


def register_notifier(notifier: Notifier) -> Callable[[], None]:
    """Add a delivery surface; returns a function that removes it."""
    _notifiers.append(notifier)
    return lambda: _notifiers.remove(notifier) if notifier in _notifiers else None


def _applescript_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


async def desktop_notifier(reminder: Reminder, late: bool) -> None:
    """Show the reminder on the Hub's desktop. No shell: arguments are passed as a list."""
    title = "Recordatorio (atrasado)" if late else "Recordatorio"
    text = reminder.text[:200]
    if platform.system() == "Darwin" and shutil.which("osascript"):
        script = (
            f"display notification {_applescript_string(text)} "
            f"with title {_applescript_string('Jarvis')} subtitle {_applescript_string(title)} "
            'sound name "Glass"'
        )
        args = ["osascript", "-e", script]
    elif shutil.which("notify-send"):
        args = ["notify-send", "--app-name=Jarvis", f"Jarvis · {title}", text]
    else:
        return
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
    )
    await asyncio.wait_for(proc.wait(), timeout=10)


async def fire_due(store: ReminderStore, now: datetime) -> list[Reminder]:
    """Deliver every due reminder once. Marked fired before delivery (at most once)."""
    fired = []
    for reminder in store.due(now):
        store.mark_fired(reminder.id, now)
        late = now - reminder.due_at > LATE_AFTER
        for notifier in list(_notifiers):
            try:
                await notifier(reminder, late)
            except Exception:
                log.exception("reminder notifier failed")
        fired.append(reminder)
    return fired


async def run(store: ReminderStore, timezone: str | None) -> None:
    """Loop until cancelled."""
    zone = ZoneInfo(timezone) if timezone else None
    while True:
        try:
            await fire_due(store, datetime.now(zone).astimezone())
        except Exception:
            log.exception("reminder tick failed")
        await asyncio.sleep(TICK_SECONDS)
