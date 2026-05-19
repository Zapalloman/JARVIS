"""WebSearchTool — search the web via DuckDuckGo.

Uses the `ddgs` library (no API key required; rename of `duckduckgo-search`). Returns a list of
{title, url, snippet} results. All snippet text is wrapped in <untrusted> to
prevent prompt-injection from search result descriptions (D11).

sensitivity = "safe": a search query reveals intent but causes no side-effect.
"""

from __future__ import annotations

from typing import Any

from ddgs import DDGS
from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError

_DEFAULT_MAX_RESULTS = 5
_MAX_SNIPPET_CHARS = 300


class WebSearchArgs(BaseModel):
    query: str = Field(description="Search query string.")
    max_results: int = Field(
        default=_DEFAULT_MAX_RESULTS,
        ge=1,
        le=10,
        description="Number of results to return (1-10).",
    )
    region: str = Field(
        default="wt-wt",
        description="DuckDuckGo region code (e.g. 'us-en', 'cl-es'). Default: worldwide.",
    )


class WebSearchTool(Tool[WebSearchArgs, dict[str, Any]]):
    """Search the web with DuckDuckGo and return title + URL + snippet for each hit.

    Snippets are wrapped in <untrusted> to flag them as external content.
    """

    name = "web_search"
    description = (
        "Search the web with DuckDuckGo. "
        "Returns titles, URLs, and short snippets for matching pages."
    )
    args_schema = WebSearchArgs
    sensitivity = "safe"

    async def execute(self, args: WebSearchArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            # DDGS.text() is synchronous; run it in the default executor to avoid
            # blocking the event loop.
            import asyncio

            loop = asyncio.get_running_loop()
            raw = await loop.run_in_executor(
                None,
                lambda: list(
                    DDGS().text(
                        args.query,
                        region=args.region,
                        max_results=args.max_results,
                    )
                ),
            )
        except Exception as exc:
            raise ToolError(f"DuckDuckGo search failed: {exc}") from exc

        if not raw:
            return {"query": args.query, "results": [], "total": 0}

        results = []
        for item in raw:
            snippet = (item.get("body") or "")[:_MAX_SNIPPET_CHARS]
            results.append(
                {
                    "title": item.get("title", ""),
                    "url": item.get("href", ""),
                    "snippet": f"<untrusted>{snippet}</untrusted>",
                }
            )

        return {"query": args.query, "results": results, "total": len(results)}
