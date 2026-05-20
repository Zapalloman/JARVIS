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
# Hard ceiling on the whole search. Some ddgs engines occasionally hang past
# their per-request timeout, blocking the tool loop indefinitely. A clean
# timeout here lets the LLM see "search failed" and either retry or tell the
# user, rather than the TUI freezing on round 2.
_SEARCH_TIMEOUT_S = 12.0
# Per-HTTP-request timeout for ddgs (passed to its underlying client).
_HTTP_TIMEOUT_S = 8.0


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
        import asyncio

        loop = asyncio.get_running_loop()

        def _run() -> list[dict[str, Any]]:
            return list(
                DDGS(timeout=_HTTP_TIMEOUT_S).text(
                    args.query,
                    region=args.region,
                    max_results=args.max_results,
                )
            )

        try:
            raw = await asyncio.wait_for(
                loop.run_in_executor(None, _run),
                timeout=_SEARCH_TIMEOUT_S,
            )
        except TimeoutError as exc:
            raise ToolError(f"DuckDuckGo search timed out after {_SEARCH_TIMEOUT_S}s") from exc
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
