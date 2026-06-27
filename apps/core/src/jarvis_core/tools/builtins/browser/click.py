"""BrowserClickTool — click an element by its snapshot ref (BrowserOS MCP)."""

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
    ref: str = Field(
        description=(
            "The element ref from the most recent browser_snapshot — the value "
            'inside [ref=…], e.g. "e12" for `- link "…" [ref=e12]`.'
        ),
    )


class BrowserClickTool(Tool[BrowserClickArgs, dict[str, Any]]):
    """Click an element on the current page by its snapshot ref.

    Call browser_snapshot first to get element refs. After clicking, the page may
    change — take a fresh snapshot before clicking again. sensitivity='safe':
    the supervised-browser flow gates risky actions at the modality layer.
    """

    name = "browser_click"
    description = (
        "Click an element on the current page by its browser_snapshot ref "
        '(browser_click(ref="e12")). Call browser_snapshot first to get refs.'
    )
    args_schema = BrowserClickArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserClickArgs, ctx: ToolContext) -> dict[str, Any]:
        if not is_session_active():
            raise ToolError("No browser session is open. Call browser_open first.")

        narrate = ctx.extras.get("narrate")
        msg = f"Haciendo clic en el elemento [{args.ref}]…"
        _log.info("[browser] %s", msg)
        if narrate:
            narrate(msg)

        try:
            page = await get_current_page()
            result = await call_tool("act", {"page": page, "kind": "click", "ref": args.ref})
        except Exception as exc:
            raise ToolError(f"Failed to click element [{args.ref}]: {exc}") from exc

        return {"clicked": args.ref, "page": page, "status": result[:300]}
