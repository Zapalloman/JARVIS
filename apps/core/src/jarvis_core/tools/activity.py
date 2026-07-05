"""Per-turn tool-activity notifications (Phase 4.2.1).

Devices want to see *what* Jarvis is doing while the tool loop holds the
turn ("ejecutando web_search…"). Like the gateway's confirm channel
(`jarvis_core/gateway/confirm.py`), a ContextVar carries the active turn's
notifier through the async call chain, so the shared dispatcher can report
to whichever connection owns the turn. Everywhere else (CLI, TUI, tests)
the default ``None`` makes notification a no-op.

Notification is observability, not correctness — a failing notifier never
breaks the tool call.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar, Token

log = logging.getLogger(__name__)

ToolActivityNotifier = Callable[[str], Awaitable[None]]

_current_notifier: ContextVar[ToolActivityNotifier | None] = ContextVar(
    "tool_activity_notifier",
    default=None,
)


def set_activity_notifier(notifier: ToolActivityNotifier) -> Token[ToolActivityNotifier | None]:
    """Attach the calling context's notifier; reset with the returned token."""
    return _current_notifier.set(notifier)


def reset_activity_notifier(token: Token[ToolActivityNotifier | None]) -> None:
    _current_notifier.reset(token)


async def notify_tool_activity(tool_name: str) -> None:
    """Tell the turn's owner (if any) that *tool_name* is about to execute."""
    notifier = _current_notifier.get()
    if notifier is None:
        return
    try:
        await notifier(tool_name)
    except Exception:
        log.debug("tool-activity notifier failed for %r (ignored)", tool_name, exc_info=True)
