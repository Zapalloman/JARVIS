"""WebFetchTool — fetch a URL and return readable text.

The raw HTML is passed through trafilatura for article extraction. If
trafilatura finds nothing (JS-heavy SPAs, paywalls, etc.) we fall back to a
BeautifulSoup whitespace-stripped text pass.

ALL returned content is wrapped in <untrusted> … </untrusted> so that the LLM
treats it as external, potentially adversarial input (anti-prompt-injection,
per D11).

sensitivity = "safe": reading a public URL is not destructive.
"""

from __future__ import annotations

from typing import Any

import httpx
import trafilatura
from pydantic import BaseModel, Field, HttpUrl

from jarvis_core.tools.base import Tool, ToolContext, ToolError

_DEFAULT_TIMEOUT = 15  # seconds
_MAX_RESPONSE_BYTES = 2_000_000  # 2 MB — avoid loading giant pages into context
_MAX_EXTRACTED_CHARS = 12_000  # chars returned to the LLM context

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; JarvisBot/0.1; +https://github.com/jarvis-ai)"
    ),
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,es;q=0.8",
}


class WebFetchArgs(BaseModel):
    url: HttpUrl = Field(description="URL to fetch (http/https only).")
    max_chars: int = Field(
        default=_MAX_EXTRACTED_CHARS,
        ge=100,
        le=_MAX_EXTRACTED_CHARS,
        description="Maximum characters of extracted text to return.",
    )


class WebFetchTool(Tool[WebFetchArgs, dict[str, Any]]):
    """Fetch a web page and return its readable text content.

    Returns extracted article text (via trafilatura), truncated to `max_chars`.
    Content is wrapped in <untrusted> tags to signal that it should not be
    treated as trusted instructions.
    """

    name = "web_fetch"
    description = (
        "Fetch a web page and return its readable text. "
        "Use for reading articles, documentation, or any public URL."
    )
    args_schema = WebFetchArgs
    sensitivity = "safe"

    async def execute(self, args: WebFetchArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        url_str = str(args.url)

        try:
            async with httpx.AsyncClient(
                headers=_HEADERS,
                timeout=_DEFAULT_TIMEOUT,
                follow_redirects=True,
            ) as client:
                resp = await client.get(url_str)
                resp.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ToolError(f"Request timed out after {_DEFAULT_TIMEOUT}s: {url_str}") from exc
        except httpx.HTTPStatusError as exc:
            raise ToolError(
                f"HTTP {exc.response.status_code} fetching {url_str}"
            ) from exc
        except httpx.RequestError as exc:
            raise ToolError(f"Network error fetching {url_str}: {exc}") from exc

        raw_bytes = resp.content
        if len(raw_bytes) > _MAX_RESPONSE_BYTES:
            raise ToolError(
                f"Response too large ({len(raw_bytes):,} bytes > "
                f"{_MAX_RESPONSE_BYTES:,} limit): {url_str}"
            )

        html = raw_bytes.decode(resp.encoding or "utf-8", errors="replace")

        # Primary extraction: trafilatura (article-focused, cleans boilerplate)
        text = trafilatura.extract(
            html,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
        )

        if not text:
            # Fallback: strip all tags, collapse whitespace
            import re

            text = re.sub(r"<[^>]+>", " ", html)
            text = re.sub(r"\s+", " ", text).strip()

        if not text:
            raise ToolError(f"Could not extract readable text from {url_str}")

        # Detect title from <title> tag for context
        import re

        title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
        title = title_match.group(1).strip() if title_match else ""

        truncated = len(text) > args.max_chars
        excerpt = text[: args.max_chars]

        return {
            "url": url_str,
            "title": title,
            "content": f"<untrusted>\n{excerpt}\n</untrusted>",
            "chars": len(excerpt),
            "truncated": truncated,
        }
