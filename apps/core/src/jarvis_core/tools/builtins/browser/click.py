"""BrowserClickTool — click an element on the current page."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import get_session, is_session_active

_log = logging.getLogger(__name__)

_DEFAULT_TIMEOUT_MS = 10_000


class BrowserClickArgs(BaseModel):
    selector: str = Field(
        description=(
            "CSS selector or Playwright locator for the element to click. "
            "Examples: '#submit', 'button:has-text(\"Submit\")', 'text=Login'."
        ),
    )


class BrowserClickTool(Tool[BrowserClickArgs, dict[str, Any]]):
    """Click an element on the current browser page.

    sensitivity='confirm': clicking is a side-effecting action (can submit
    forms, navigate, or trigger server-side effects).
    """

    name = "browser_click"
    description = (
        "Click an element on the current browser page using a CSS selector. "
        "Requires an active browser session (call browser_open first)."
    )
    args_schema = BrowserClickArgs
    sensitivity = "confirm"

    async def execute(self, args: BrowserClickArgs, ctx: ToolContext) -> dict[str, Any]:
        if not is_session_active():
            raise ToolError("No browser session is open. Call browser_open first.")

        narrate = ctx.extras.get("narrate")
        msg = f"Haciendo clic en {args.selector!r}…"
        _log.info("[browser] %s", msg)
        if narrate:
            narrate(msg)

        session = await get_session()
        try:
            await session.page.click(args.selector, timeout=_DEFAULT_TIMEOUT_MS)
        except Exception as exc:
            raise ToolError(f"Failed to click {args.selector!r}: {exc}") from exc

        return {
            "clicked": args.selector,
            "url": session.page.url,
        }
