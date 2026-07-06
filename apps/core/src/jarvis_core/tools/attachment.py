"""Per-turn attachment channel (Phase 4.2.3, on-demand path).

A tool that produces something visual (a browser screenshot) needs to push
that image to whichever connection owns the current turn. Like the tool-
activity channel (`jarvis_core/tools/activity.py`) and the confirm channel,
a ContextVar carries the active turn's sink through the async call chain, so
the shared dispatcher can hand an image to the gateway without depending on
it. Everywhere else (CLI, TUI, tests) the default ``None`` makes it a no-op
and the tool simply reports that no preview channel was available.

The sink returns True if the attachment was delivered, so the tool can tell
the model whether the owner actually received the image.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar, Token

log = logging.getLogger(__name__)

# (image_bytes, mime_type) -> delivered?
AttachmentSink = Callable[[bytes, str], Awaitable[bool]]

_current_sink: ContextVar[AttachmentSink | None] = ContextVar(
    "attachment_sink",
    default=None,
)


def set_attachment_sink(sink: AttachmentSink) -> Token[AttachmentSink | None]:
    """Attach the calling context's sink; reset with the returned token."""
    return _current_sink.set(sink)


def reset_attachment_sink(token: Token[AttachmentSink | None]) -> None:
    _current_sink.reset(token)


async def send_attachment(data: bytes, mime: str) -> bool:
    """Deliver an image to the turn's owner. False when no channel is attached."""
    sink = _current_sink.get()
    if sink is None:
        return False
    try:
        return await sink(data, mime)
    except Exception:
        log.debug("attachment sink failed (ignored)", exc_info=True)
        return False
