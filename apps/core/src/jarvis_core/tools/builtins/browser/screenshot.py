"""BrowserScreenshotTool — send the owner a picture of the current page.

On-demand companion to the gateway's automatic post-turn screenshot (4.2.3):
lets the owner say "send me a photo of what you see" / "muéstrame la pantalla"
and get the current browser view pushed to the chat as an image. The capture
travels over the per-turn attachment channel (`tools/attachment.py`); on
surfaces without one (CLI/TUI today) the tool reports that it couldn't be
delivered instead of failing the turn.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from jarvis_core.tools.attachment import send_attachment
from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import get_current_page, screenshot_page


class BrowserScreenshotArgs(BaseModel):
    pass


class BrowserScreenshotTool(Tool[BrowserScreenshotArgs, dict[str, Any]]):
    """Take a screenshot of the current browser page and send it to the owner's chat.

    Use when the owner asks to *see* the page ("send me a photo", "show me the
    screen", "muéstrame lo que ves"). Requires an open tab (browser_open first).
    sensitivity='safe' (read-only capture).
    """

    name = "browser_screenshot"
    description = (
        "Capture the current browser page and send it to the owner's chat as an "
        "image. Use when the owner wants to SEE the page, not read its text. "
        "Requires an open tab (call browser_open first)."
    )
    args_schema = BrowserScreenshotArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserScreenshotArgs, ctx: ToolContext) -> dict[str, Any]:
        del args, ctx
        try:
            page = await get_current_page()
            data, mime = await screenshot_page(page)
        except ImportError as exc:
            raise ToolError(str(exc)) from exc
        except Exception as exc:
            raise ToolError(f"Failed to capture the page: {exc}") from exc

        delivered = await send_attachment(data, mime)
        if not delivered:
            return {
                "delivered": False,
                "note": "Captured, but this device can't display images — no preview channel.",
            }
        return {"delivered": True, "bytes": len(data), "note": "Screenshot sent to the chat."}
