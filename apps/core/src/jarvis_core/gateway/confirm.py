"""Per-connection tool confirmation for server mode (human-in-the-loop).

The server-mode dispatcher is shared across WebSocket connections, but each
confirmation must be answered by the device that started the turn. A
ContextVar carries the active connection's confirmer through the async call
chain of its turn; when no confirmer is attached (or it fails), the tool is
**denied** — sensitive tools fail closed, never open (CLAUDE.md rule 2).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar, Token
from typing import Any

from pydantic import BaseModel

from jarvis_core.tools.base import Tool, ToolContext

log = logging.getLogger(__name__)

Confirmer = Callable[[Tool[Any, Any], BaseModel, ToolContext], Awaitable[bool]]

_current_confirmer: ContextVar[Confirmer | None] = ContextVar(
    "gateway_confirmer",
    default=None,
)


def set_confirmer(confirmer: Confirmer) -> Token[Confirmer | None]:
    """Attach the calling context's confirmer; reset with the returned token."""
    return _current_confirmer.set(confirmer)


def reset_confirmer(token: Token[Confirmer | None]) -> None:
    _current_confirmer.reset(token)


async def contextual_confirmation_provider(
    tool: Tool[Any, Any],
    args: BaseModel,
    ctx: ToolContext,
) -> bool:
    """Dispatcher-facing ConfirmationProvider that delegates to the ContextVar."""
    confirmer = _current_confirmer.get()
    if confirmer is None:
        log.warning(
            "tool %r requires confirmation but the turn has no confirm channel — denied",
            tool.name,
        )
        return False
    try:
        return await confirmer(tool, args, ctx)
    except Exception:
        log.exception("confirm channel for tool %r failed — denied", tool.name)
        return False
