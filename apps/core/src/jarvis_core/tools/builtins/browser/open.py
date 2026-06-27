"""BrowserOpenTool — navigate the browser to a URL (BrowserOS MCP)."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field, HttpUrl

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import (
    call_tool,
    find_page_for_url,
    format_page_view,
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
    already in use this session; otherwise reuses an already-open tab on the
    same site (e.g. Gmail), falling back to a new visible tab. Returns a fresh
    snapshot of the loaded page (with [ref=eN] elements) so you can click
    straight away — no separate browser_snapshot needed.
    """

    name = "browser_open"
    description = (
        "Open a URL in the browser and return a fresh snapshot of the page "
        "(elements tagged [ref=eN]). Act on those refs with browser_click/"
        "browser_fill directly — no separate browser_snapshot needed. Reuses the "
        "current tab within a session (or an open tab on the same site)."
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
                    "navigate", {"page": page, "action": "url", "url": url_str}
                )
            else:
                # First navigation of the session: reuse an already-open tab on
                # the same site (e.g. Gmail already open) instead of piling up
                # tabs; otherwise open a visible tab and adopt it as current.
                existing = await find_page_for_url(url_str)
                if existing is not None:
                    result = await call_tool(
                        "navigate", {"page": existing, "action": "url", "url": url_str}
                    )
                    page = existing
                else:
                    # `tabs` (action=new) opens the tab; bring it to the front
                    # (background=False) so the owner sees it. Re-list to learn
                    # its page id, then navigate it to the target URL.
                    await call_tool("tabs", {"action": "new", "url": url_str, "background": False})
                    set_current_page(None)
                    found = await find_page_for_url(url_str)
                    page = found if found is not None else await get_current_page()
                    result = await call_tool(
                        "navigate", {"page": page, "action": "url", "url": url_str}
                    )
        except ImportError as exc:
            raise ToolError(str(exc)) from exc
        except Exception as exc:
            raise ToolError(f"Failed to open {url_str}: {exc}") from exc

        set_current_page(page)
        # `navigate` auto-includes a fresh accessibility snapshot in its result;
        # hand it back so the model can click straight away without a separate
        # browser_snapshot round-trip (KI-25).
        return {"url": url_str, "page": page, **format_page_view(result)}
