"""BrowserFillTool — type into an element by its snapshot ref (BrowserOS MCP)."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import (
    fill_ref,
    format_page_view,
    get_current_page,
    is_session_active,
)

_log = logging.getLogger(__name__)


class BrowserFillArgs(BaseModel):
    ref: str = Field(
        description=(
            "The input/textarea element id/ref from the most recent snapshot — the "
            'value inside the brackets, e.g. "189" for `[189] textbox "…"` or "e8" '
            'for `- textbox "…" [ref=e8]`.'
        ),
    )
    value: str = Field(description="Text value to type into the input.")


class BrowserFillTool(Tool[BrowserFillArgs, dict[str, Any]]):
    """Fill a text input on the current page by its snapshot ref.

    Clears the field first, then types the value. Call browser_snapshot first to
    get element refs. sensitivity='safe': the supervised-browser flow gates risky
    actions at the modality layer.
    """

    name = "browser_fill"
    description = (
        "Type text into an input on the current page by its browser_snapshot ref "
        '(browser_fill(ref="e8", value="…")) and return a fresh page snapshot. '
        "Use refs from the latest returned snapshot and continue with the new refs directly."
    )
    args_schema = BrowserFillArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserFillArgs, ctx: ToolContext) -> dict[str, Any]:
        if not is_session_active():
            raise ToolError("No browser session is open. Call browser_open first.")

        narrate = ctx.extras.get("narrate")
        msg = f"Escribiendo en el elemento [{args.ref}]…"
        _log.info("[browser] %s", msg)
        if narrate:
            narrate(msg)

        try:
            page = await get_current_page()
            result = await fill_ref(page, args.ref, args.value)
        except Exception as exc:
            raise ToolError(f"Failed to fill element [{args.ref}]: {exc}") from exc

        return {"filled": args.ref, "page": page, **format_page_view(result)}
