"""BrowserClickTool — click an element by its snapshot ref (BrowserOS MCP)."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import (
    click_ref,
    format_page_view,
    get_current_page,
    is_session_active,
)

_log = logging.getLogger(__name__)


class BrowserClickArgs(BaseModel):
    ref: str = Field(
        description=(
            "The element id/ref from the most recent snapshot — the value inside "
            'the brackets, e.g. "132" for `[132] link "…"` or "e12" for '
            '`- link "…" [ref=e12]`.'
        ),
    )


class BrowserClickTool(Tool[BrowserClickArgs, dict[str, Any]]):
    """Click an element on the current page by its snapshot ref.

    Get refs from the snapshot returned by browser_open/browser_snapshot. Returns
    a fresh snapshot of the resulting page, so you can keep acting without a
    separate browser_snapshot. sensitivity='safe': the supervised-browser flow
    gates risky actions at the modality layer.
    """

    name = "browser_click"
    description = (
        'Click an element by its ref (browser_click(ref="e12")) and return a '
        "fresh snapshot of the resulting page. Get refs from the snapshot that "
        "browser_open/browser_snapshot returned; act on the new refs directly."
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
            result = await click_ref(page, args.ref)
            # click_ref may adopt a NEW tab the click opened (Gmail opens messages
            # in a new tab); report the page we actually ended up on, not the one
            # we clicked from.
            current = await get_current_page()
        except Exception as exc:
            raise ToolError(f"Failed to click element [{args.ref}]: {exc}") from exc

        # click_ref returns a fresh snapshot of the resulting page; hand it back
        # so the model can act on the new state without a separate
        # browser_snapshot round-trip (KI-25).
        return {"clicked": args.ref, "page": current, **format_page_view(result)}
