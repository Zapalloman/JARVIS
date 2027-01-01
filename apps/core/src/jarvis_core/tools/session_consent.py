"""Session-scoped consent memory for `confirm` tools.

The owner asked to be prompted **once per session** per tool, not on every
call (autonomy preference): the first "yes" for e.g. `shell_run` is
remembered for the rest of the session; later calls run without a prompt.

Scope rules:
- Only `confirm` tools are cached, and not those with `per_call_consent`
  (desktop actions ask on every step). `dangerous` tools always re-prompt —
  their blast radius justifies per-call consent (CLAUDE.md rule 2).
- A "no" is never cached: denying one call must not lock the tool for the
  whole session.
- A "session" is whatever owns the cache instance: one WebSocket connection
  (gateway), one app run (TUI/CLI). Nothing is persisted to disk.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from jarvis_core.tools.base import ConfirmationProvider, Tool, ToolContext


class SessionConsentCache:
    """Wrap a ConfirmationProvider so per-tool grants stick for the session."""

    def __init__(self) -> None:
        self._granted: set[str] = set()

    def wrap(self, provider: ConfirmationProvider) -> ConfirmationProvider:
        async def _cached(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
            effective = getattr(ctx, "extras", {}).get("confirm_sensitivity", tool.sensitivity)
            if effective != "confirm" or getattr(tool, "per_call_consent", False):
                return await provider(tool, args, ctx)
            if tool.name in self._granted:
                return True
            approved = await provider(tool, args, ctx)
            if approved:
                self._granted.add(tool.name)
            return approved

        return _cached
