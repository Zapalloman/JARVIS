"""BrowserCloseTool — shut down the active browser session."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from jarvis_core.tools.base import Tool, ToolContext
from jarvis_core.tools.builtins.browser.session import close_session


class BrowserCloseArgs(BaseModel):
    pass


class BrowserCloseTool(Tool[BrowserCloseArgs, dict[str, Any]]):
    """Close the active browser session (disconnects from BrowserOS MCP).

    Call this when you are done with browser automation to free resources.
    If no session is open, returns immediately with status='already_closed'.

    sensitivity='safe': closing is always safe and has no external side effects.
    """

    name = "browser_close"
    description = (
        "Close the active browser session and free resources. "
        "Safe to call even if no session is open."
    )
    args_schema = BrowserCloseArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserCloseArgs, ctx: ToolContext) -> dict[str, Any]:
        del args, ctx
        was_open = await close_session()
        return {"status": "closed" if was_open else "already_closed"}
