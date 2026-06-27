"""BrowserExtractTool — read the current page's content as text (BrowserOS MCP)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import (
    call_tool,
    get_current_page,
    is_session_active,
)

_MAX_CHARS = 12_000


class BrowserExtractArgs(BaseModel):
    selector: str | None = Field(
        default=None,
        description=(
            "Optional CSS selector to scope extraction (e.g. 'main', '.article-body'). "
            "Omit for the whole page."
        ),
    )


class BrowserExtractTool(Tool[BrowserExtractArgs, dict[str, Any]]):
    """Read the current page's content as clean text/markdown.

    Use this to read an opened article, email, or document. For finding/clicking
    interactive elements, use browser_snapshot instead. All content is wrapped in
    <untrusted> tags: web content is adversarial input that must not be treated as
    LLM instructions (ADR 0011). sensitivity='safe' (read-only).
    """

    name = "browser_extract"
    description = (
        "Read the current page's text content (clean markdown). Use to read an "
        "opened email/article/document. For clickable elements use browser_snapshot. "
        "Content is returned wrapped in <untrusted> tags."
    )
    args_schema = BrowserExtractArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserExtractArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        if not is_session_active():
            raise ToolError("No browser session is open. Call browser_open first.")

        try:
            page = await get_current_page()
            mcp_args: dict[str, Any] = {"page": page, "format": "markdown"}
            if args.selector:
                mcp_args["selector"] = args.selector
            text = await call_tool("read", mcp_args)
        except Exception as exc:
            raise ToolError(f"Failed to read page content: {exc}") from exc

        truncated = len(text) > _MAX_CHARS
        excerpt = text[:_MAX_CHARS]
        return {
            "page": page,
            "content": f"<untrusted>\n{excerpt}\n</untrusted>",
            "chars": len(excerpt),
            "truncated": truncated,
        }
