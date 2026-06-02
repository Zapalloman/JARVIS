"""BrowserOpenTool — navigate the browser to a URL."""

from __future__ import annotations

import logging
from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import get_session

_log = logging.getLogger(__name__)
_DEFAULT_TIMEOUT_MS = 30_000


class BrowserOpenArgs(BaseModel):
    url: HttpUrl = Field(description="URL to navigate to (http/https).")
    wait_until: Literal["load", "domcontentloaded", "networkidle"] = Field(
        default="domcontentloaded",
        description="When to consider navigation done.",
    )


class BrowserOpenTool(Tool[BrowserOpenArgs, dict[str, Any]]):
    """Open a URL in the managed Chromium browser.

    Creates a browser session if one is not already running. Requires
    confirmation (sensitivity='confirm') because navigating can trigger
    logins, track sessions, or consume network resources.
    """

    name = "browser_open"
    description = (
        "Open a URL in a browser. Use before browser_click, browser_extract, "
        "or browser_fill. Returns the page title after navigation."
    )
    args_schema = BrowserOpenArgs
    sensitivity = "confirm"

    async def execute(self, args: BrowserOpenArgs, ctx: ToolContext) -> dict[str, Any]:
        url_str = str(args.url)
        narrate = ctx.extras.get("narrate")
        msg = f"Abriendo {url_str} en el navegador…"
        _log.info("[browser] %s", msg)
        if narrate:
            narrate(msg)
        try:
            session = await get_session()
            response = await session.page.goto(
                url_str,
                wait_until=args.wait_until,
                timeout=_DEFAULT_TIMEOUT_MS,
            )
        except ImportError as exc:
            raise ToolError(str(exc)) from exc
        except Exception as exc:
            raise ToolError(f"Failed to open {url_str}: {exc}") from exc

        status = response.status if response else None
        title = await session.page.title()
        current_url = session.page.url

        return {
            "url": current_url,
            "title": title,
            "status_code": status,
        }
