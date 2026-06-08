"""BrowserOpenTool — navigate the browser to a URL (BrowserOS MCP)."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field, HttpUrl

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import (
    call_tool,
    get_current_page,
    is_session_active,
    set_current_page,
)

_log = logging.getLogger(__name__)


class BrowserOpenArgs(BaseModel):
    url: HttpUrl = Field(description="URL to navigate to (http/https).")


class BrowserOpenTool(Tool[BrowserOpenArgs, dict[str, Any]]):
    """Open a URL in the owner's BrowserOS browser.

    Connects to BrowserOS if needed. Navigates the current tab when one is
    already in use this session; otherwise opens a new visible tab. Follow with
    browser_snapshot to see the interactive elements before clicking.
    """

    name = "browser_open"
    description = (
        "Open a URL in the browser. Use before browser_snapshot/browser_click/"
        "browser_fill. Reuses the current tab within a session, else opens a new one."
    )
    args_schema = BrowserOpenArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserOpenArgs, ctx: ToolContext) -> dict[str, Any]:
        url_str = str(args.url)
        narrate = ctx.extras.get("narrate")
        msg = f"Abriendo {url_str} en el navegador…"
        _log.info("[browser] %s", msg)
        if narrate:
            narrate(msg)

        try:
            if is_session_active():
                page = await get_current_page()
                result = await call_tool(
                    "navigate_page", {"page": page, "action": "url", "url": url_str}
                )
            else:
                # First navigation of the session: open a visible tab, then adopt
                # it as the current page.
                result = await call_tool("new_page", {"url": url_str, "background": False})
                set_current_page(None)
                page = await get_current_page()
        except ImportError as exc:
            raise ToolError(str(exc)) from exc
        except Exception as exc:
            raise ToolError(f"Failed to open {url_str}: {exc}") from exc

        set_current_page(page)
        return {"url": url_str, "page": page, "status": result[:300]}
