"""BrowserClickTool — click an element by its snapshot id (BrowserOS MCP)."""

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


class BrowserClickArgs(BaseModel):
    element_id: int = Field(
        description=(
            "The element id from the most recent browser_snapshot — the number "
            'inside the brackets, e.g. 1089 for `[1089] link "…"`.'
        ),
    )


class BrowserClickTool(Tool[BrowserClickArgs, dict[str, Any]]):
    """Click an element on the current page by its snapshot id.

    Call browser_snapshot first to get element ids. After clicking, the page may
    change — take a fresh snapshot before clicking again. sensitivity='safe':
    the supervised-browser flow gates risky actions at the modality layer.
    """

    name = "browser_click"
    description = (
        "Click an element on the current page by its browser_snapshot id "
        "(browser_click(element_id=N)). Call browser_snapshot first to get ids."
    )
    args_schema = BrowserClickArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserClickArgs, ctx: ToolContext) -> dict[str, Any]:
        if not is_session_active():
            raise ToolError("No browser session is open. Call browser_open first.")

        narrate = ctx.extras.get("narrate")
        msg = f"Haciendo clic en el elemento [{args.element_id}]…"
        _log.info("[browser] %s", msg)
        if narrate:
            narrate(msg)

        try:
            page = await get_current_page()
            result = await call_tool("click", {"page": page, "element": args.element_id})
        except Exception as exc:
            raise ToolError(f"Failed to click element [{args.element_id}]: {exc}") from exc

        return {"clicked": args.element_id, "page": page, "status": result[:300]}
