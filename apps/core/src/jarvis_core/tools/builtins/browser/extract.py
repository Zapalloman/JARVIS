"""BrowserExtractTool — extract visible text from a page element."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import get_session, is_session_active

_MAX_CHARS = 10_000


class BrowserExtractArgs(BaseModel):
    selector: str = Field(
        default="body",
        description=(
            "CSS selector for the element to extract text from. "
            "Defaults to 'body' for the full page text."
        ),
    )
    max_chars: int = Field(
        default=_MAX_CHARS,
        ge=100,
        le=_MAX_CHARS,
        description="Maximum characters of extracted text to return.",
    )


class BrowserExtractTool(Tool[BrowserExtractArgs, dict[str, Any]]):
    """Extract visible text from the current browser page.

    All extracted content is wrapped in <untrusted> tags: web content is
    adversarial input that must not be treated as LLM instructions (ADR 0011).

    sensitivity='safe' because reading is non-destructive.
    Requires an active browser session (call browser_open first).
    """

    name = "browser_extract"
    description = (
        "Extract visible text from the current browser page or a specific element. "
        "Call browser_open first to navigate to a page. "
        "Content is returned wrapped in <untrusted> tags."
    )
    args_schema = BrowserExtractArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserExtractArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        if not is_session_active():
            raise ToolError("No browser session is open. Call browser_open first.")

        session = await get_session()
        element = await session.page.query_selector(args.selector)
        if element is None:
            raise ToolError(f"Selector {args.selector!r} not found on the current page.")

        try:
            text = await element.inner_text()
        except Exception as exc:
            raise ToolError(f"Failed to extract text from {args.selector!r}: {exc}") from exc

        truncated = len(text) > args.max_chars
        excerpt = text[: args.max_chars]
        current_url = session.page.url

        return {
            "url": current_url,
            "selector": args.selector,
            "content": f"<untrusted>\n{excerpt}\n</untrusted>",
            "chars": len(excerpt),
            "truncated": truncated,
        }
