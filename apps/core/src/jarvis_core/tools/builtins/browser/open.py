"""BrowserOpenTool — navigate the browser to a URL (BrowserOS MCP)."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field, HttpUrl

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import (
    _list_pages_pairs,
    find_page_for_url,
    format_page_view,
    get_current_page,
    has_current_page,
    nav_page,
    open_new_tab,
    page_scope,
    set_current_page,
)

_log = logging.getLogger(__name__)


class BrowserOpenArgs(BaseModel):
    url: HttpUrl = Field(description="URL to navigate to (http/https).")


class BrowserOpenTool(Tool[BrowserOpenArgs, dict[str, Any]]):
    """Open a URL in the owner's BrowserOS browser.

    Connects to BrowserOS if needed. Navigates the current tab when one is
    already owned by this conversation; otherwise opens an independent tab.
    Returns a fresh snapshot of the loaded page so you can click
    straight away — no separate browser_snapshot needed.
    """

    name = "browser_open"
    description = (
        "Open a URL in the browser and return a fresh snapshot of the page "
        "with revision-qualified element refs. Copy those refs to browser_click/"
        "browser_fill directly — no separate browser_snapshot needed. Reuses the "
        "conversation's owned tab, or creates an independent one."
    )
    args_schema = BrowserOpenArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserOpenArgs, ctx: ToolContext) -> dict[str, Any]:
        url_str = str(args.url)
        narrate = ctx.extras.get("narrate")
        msg = f"Abriendo {url_str} en el navegador…"
        _log.info("[browser] opening requested URL")
        if narrate:
            narrate(msg)

        try:
            if has_current_page():
                page = await get_current_page()
                result = await nav_page(page, url_str)
            else:
                # First navigation of the session: reuse an already-open tab on
                # the same site (e.g. Gmail already open) instead of piling up
                # tabs; otherwise open a visible tab and adopt it as current.
                existing = await find_page_for_url(url_str)
                if existing is not None:
                    result = await nav_page(existing, url_str)
                    page = existing
                else:
                    # Open the tab and bring it to the front so the owner sees
                    # it. Re-list to learn its page id, then navigate it.
                    if page_scope.get() is not None:
                        before = {pid for pid, _ in await _list_pages_pairs()}
                        await open_new_tab(url_str)
                        after = await _list_pages_pairs()
                        scope = page_scope.get()
                        if scope is not None:
                            scope.observation_urls = dict(after)
                        created = [pid for pid, url in after if pid not in before]
                        if len(created) != 1:
                            raise ToolError("Could not uniquely identify the new tab")
                        page = created[0]
                        set_current_page(page)
                        from jarvis_core.tools.builtins.browser.session import snapshot_page

                        result = await snapshot_page(page)
                    else:
                        await open_new_tab(url_str)
                        set_current_page(None)
                        found = await find_page_for_url(url_str)
                        page = found if found is not None else await get_current_page()
                        result = await nav_page(page, url_str)
        except ImportError as exc:
            raise ToolError(str(exc)) from exc
        except Exception as exc:
            raise ToolError(f"Failed to open {url_str}: {exc}") from exc

        set_current_page(page)
        # `navigate` auto-includes a fresh accessibility snapshot in its result;
        # hand it back so the model can click straight away without a separate
        # browser_snapshot round-trip (KI-25).
        return {"url": url_str, "page": page, **format_page_view(result)}
