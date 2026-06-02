"""BrowserFillTool — fill a text input on the current page."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import get_session, is_session_active

_log = logging.getLogger(__name__)

_DEFAULT_TIMEOUT_MS = 10_000


class BrowserFillArgs(BaseModel):
    selector: str = Field(
        description="CSS selector for the input element to fill.",
    )
    value: str = Field(
        description="Text value to type into the input.",
    )


class BrowserFillTool(Tool[BrowserFillArgs, dict[str, Any]]):
    """Fill a text input on the current browser page.

    Clears the field first, then types the value character by character
    (Playwright `fill` semantics). sensitivity='confirm' because filling
    a form can submit data or trigger server-side effects.
    """

    name = "browser_fill"
    description = (
        "Fill a text input on the current browser page. "
        "Clears the field first and sets the given value. "
        "Requires an active browser session (call browser_open first)."
    )
    args_schema = BrowserFillArgs
    sensitivity = "confirm"

    async def execute(self, args: BrowserFillArgs, ctx: ToolContext) -> dict[str, Any]:
        if not is_session_active():
            raise ToolError("No browser session is open. Call browser_open first.")

        narrate = ctx.extras.get("narrate")
        msg = f"Escribiendo en {args.selector!r}…"
        _log.info("[browser] %s", msg)
        if narrate:
            narrate(msg)

        session = await get_session()
        try:
            await session.page.fill(args.selector, args.value, timeout=_DEFAULT_TIMEOUT_MS)
        except Exception as exc:
            raise ToolError(f"Failed to fill {args.selector!r}: {exc}") from exc

        return {
            "filled": args.selector,
            "url": session.page.url,
        }
