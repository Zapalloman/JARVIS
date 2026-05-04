"""Tool dispatcher.

Public surface: the `Tool` ABC, the `ToolDispatcher`, sensitivity / initiator
literals, and the canonical errors. Builtin tools live under
`jarvis_core.tools.builtins` and are not auto-registered — callers wire the
ones they want into the dispatcher explicitly.
"""

from __future__ import annotations

from jarvis_core.tools.base import (
    ConfirmationProvider,
    Initiator,
    Sensitivity,
    Tool,
    ToolConsentDeniedError,
    ToolContext,
    ToolDuplicateError,
    ToolError,
    ToolNotFoundError,
    ToolValidationError,
)
from jarvis_core.tools.dispatcher import ToolDispatcher, always_deny, always_grant

__all__ = [
    "ConfirmationProvider",
    "Initiator",
    "Sensitivity",
    "Tool",
    "ToolConsentDeniedError",
    "ToolContext",
    "ToolDispatcher",
    "ToolDuplicateError",
    "ToolError",
    "ToolNotFoundError",
    "ToolValidationError",
    "always_deny",
    "always_grant",
]
