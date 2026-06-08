"""BrowserFillTool — type into an element by its snapshot id (BrowserOS MCP)."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import (
    call_tool,
    get_current_page,
    is_session_active,
)

_log = logging.getLogger(__name__)


class BrowserFillArgs(BaseModel):
    element_id: int = Field(
        description=(
            "The input/textarea element id from the most recent browser_snapshot "
            '(the number inside the brackets, e.g. 242 for `[242] textbox "…"`).'
        ),
    )
    value: str = Field(description="Text value to type into the input.")


class BrowserFillTool(Tool[BrowserFillArgs, dict[str, Any]]):
    """Fill a text input on the current page by its snapshot id.

    Clears the field first, then types the value. Call browser_snapshot first to
    get element ids. sensitivity='safe': the supervised-browser flow gates risky
    actions at the modality layer.
    """

    name = "browser_fill"
    description = (
        "Type text into an input on the current page by its browser_snapshot id "
        '(browser_fill(element_id=N, value="…")). Call browser_snapshot first.'
    )
    args_schema = BrowserFillArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserFillArgs, ctx: ToolContext) -> dict[str, Any]:
        if not is_session_active():
            raise ToolError("No browser session is open. Call browser_open first.")

        narrate = ctx.extras.get("narrate")
        msg = f"Escribiendo en el elemento [{args.element_id}]…"
        _log.info("[browser] %s", msg)
        if narrate:
            narrate(msg)

        try:
            page = await get_current_page()
            await call_tool("fill", {"page": page, "element": args.element_id, "text": args.value})
        except Exception as exc:
            raise ToolError(f"Failed to fill element [{args.element_id}]: {exc}") from exc

        return {"filled": args.element_id, "page": page}
