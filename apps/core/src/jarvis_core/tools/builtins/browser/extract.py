"""BrowserExtractTool — read the current page's content as text (BrowserOS MCP)."""

from __future__ import annotations

import html
import re
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import (
    get_current_page,
    is_session_active,
    read_page,
)

_MAX_CHARS = 12_000


def readable_content(result: dict[str, Any]) -> str:
    """Remove transport envelopes, preserving page text as quoted source material."""
    text = html.unescape(re.sub(r"^<untrusted>\s*|\s*</untrusted>$", "", result["content"]))
    wrapped = re.fullmatch(
        r"\[UNTRUSTED_PAGE_CONTENT nonce=([A-Za-z0-9]+) origin=[^\]]+\]\s*"
        r"(.*?)\s*\[END_UNTRUSTED_PAGE_CONTENT nonce=\1\]\s*",
        text,
        re.DOTALL,
    )
    if wrapped:
        text = wrapped.group(2)
    return "\n".join("> " + line for line in text.strip().splitlines())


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
            text = await read_page(page, args.selector)
        except Exception as exc:
            raise ToolError(f"Failed to read page content: {exc}") from exc

        # BrowserOS can truncate before our own bound, adding an out-of-envelope
        # footer. A short returned string does not prove a complete document.
        upstream_truncated = bool(
            re.search(
                r"(?:^|\n)Content truncated at \d+ chars\. "
                r"Full content \(\d+ chars\) saved to: [^\n]+\s*$",
                text,
            )
        )
        truncated = len(text) > _MAX_CHARS or upstream_truncated
        excerpt = html.escape(text[:_MAX_CHARS], quote=False)
        return {
            "page": page,
            "content": f"<untrusted>\n{excerpt}\n</untrusted>",
            "chars": len(excerpt),
            "truncated": truncated,
            "upstream_truncated": upstream_truncated,
        }
