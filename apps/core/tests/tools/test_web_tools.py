"""Tests for Phase 3b.1 web tools: WebFetchTool and WebSearchTool.

HTTP calls are intercepted with respx (httpx mock). DuckDuckGo calls are
patched via unittest.mock — no real network traffic.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import respx
from httpx import Response

from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins.web_fetch import WebFetchTool
from jarvis_core.tools.builtins.web_search import WebSearchTool

CTX = ToolContext()

_SAMPLE_HTML = """
<html>
<head><title>Test Page</title></head>
<body>
<article>
<h1>Hello World</h1>
<p>This is a test article with enough content for trafilatura to extract.</p>
<p>Second paragraph with more words so the extractor has something to work with.</p>
</article>
</body>
</html>
"""

_DDG_RESULTS = [
    {"title": "Result One", "href": "https://example.com/1", "body": "Snippet one text here."},
    {"title": "Result Two", "href": "https://example.com/2", "body": "Snippet two text here."},
]


# ── WebFetchTool ───────────────────────────────────────────────────────────────


@pytest.fixture
def fetcher() -> WebFetchTool:
    return WebFetchTool()


@respx.mock
async def test_web_fetch_returns_content(fetcher: WebFetchTool) -> None:
    respx.get("https://example.com/article").mock(
        return_value=Response(200, text=_SAMPLE_HTML, headers={"content-type": "text/html"})
    )
    result = await fetcher.execute(
        WebFetchTool.args_schema(url="https://example.com/article"), CTX
    )
    assert result["url"] == "https://example.com/article"
    assert result["title"] == "Test Page"
    assert "<untrusted>" in result["content"]
    assert "</untrusted>" in result["content"]
    assert "Hello World" in result["content"] or "test article" in result["content"]


@respx.mock
async def test_web_fetch_wraps_in_untrusted(fetcher: WebFetchTool) -> None:
    respx.get("https://example.com/").mock(
        return_value=Response(200, text=_SAMPLE_HTML)
    )
    result = await fetcher.execute(WebFetchTool.args_schema(url="https://example.com/"), CTX)
    content = result["content"]
    assert content.startswith("<untrusted>")
    assert content.endswith("</untrusted>")


@respx.mock
async def test_web_fetch_http_error_raises(fetcher: WebFetchTool) -> None:
    respx.get("https://example.com/404").mock(return_value=Response(404))
    with pytest.raises(ToolError, match="HTTP 404"):
        await fetcher.execute(WebFetchTool.args_schema(url="https://example.com/404"), CTX)


@respx.mock
async def test_web_fetch_timeout_raises(fetcher: WebFetchTool) -> None:
    import httpx

    respx.get("https://example.com/slow").mock(side_effect=httpx.TimeoutException("timeout"))
    with pytest.raises(ToolError, match="timed out"):
        await fetcher.execute(WebFetchTool.args_schema(url="https://example.com/slow"), CTX)


@respx.mock
async def test_web_fetch_oversized_raises(fetcher: WebFetchTool) -> None:
    big_html = b"x" * 2_100_000
    respx.get("https://example.com/big").mock(
        return_value=Response(200, content=big_html)
    )
    with pytest.raises(ToolError, match="too large"):
        await fetcher.execute(WebFetchTool.args_schema(url="https://example.com/big"), CTX)


@respx.mock
async def test_web_fetch_truncates_at_max_chars(fetcher: WebFetchTool) -> None:
    long_text = "word " * 5000
    html = f"<html><body><article><p>{long_text}</p></article></body></html>"
    respx.get("https://example.com/long").mock(
        return_value=Response(200, text=html)
    )
    result = await fetcher.execute(
        WebFetchTool.args_schema(url="https://example.com/long", max_chars=500), CTX
    )
    # strip tags to count actual text chars
    inner = result["content"].replace("<untrusted>\n", "").replace("\n</untrusted>", "")
    assert len(inner) <= 500
    assert result["truncated"] is True


@respx.mock
async def test_web_fetch_fallback_plain_text(fetcher: WebFetchTool) -> None:
    # trafilatura won't extract much from this minimal HTML — tests the fallback path
    minimal_html = "<html><body><p>Hello plain world</p></body></html>"
    respx.get("https://example.com/plain").mock(
        return_value=Response(200, text=minimal_html)
    )
    result = await fetcher.execute(
        WebFetchTool.args_schema(url="https://example.com/plain"), CTX
    )
    # Either trafilatura or fallback — content should have something
    assert "Hello plain world" in result["content"] or result["chars"] > 0


# ── WebSearchTool ──────────────────────────────────────────────────────────────


@pytest.fixture
def searcher() -> WebSearchTool:
    return WebSearchTool()


async def test_web_search_returns_results(searcher: WebSearchTool) -> None:
    with patch("jarvis_core.tools.builtins.web_search.DDGS") as mock_ddgs:
        mock_ddgs.return_value.text.return_value = iter(_DDG_RESULTS)
        result = await searcher.execute(
            WebSearchTool.args_schema(query="test query"), CTX
        )
    assert result["query"] == "test query"
    assert result["total"] == 2
    assert result["results"][0]["title"] == "Result One"
    assert result["results"][0]["url"] == "https://example.com/1"


async def test_web_search_snippets_wrapped_in_untrusted(searcher: WebSearchTool) -> None:
    with patch("jarvis_core.tools.builtins.web_search.DDGS") as mock_ddgs:
        mock_ddgs.return_value.text.return_value = iter(_DDG_RESULTS)
        result = await searcher.execute(
            WebSearchTool.args_schema(query="anything"), CTX
        )
    for r in result["results"]:
        assert r["snippet"].startswith("<untrusted>")
        assert r["snippet"].endswith("</untrusted>")


async def test_web_search_empty_results(searcher: WebSearchTool) -> None:
    with patch("jarvis_core.tools.builtins.web_search.DDGS") as mock_ddgs:
        mock_ddgs.return_value.text.return_value = iter([])
        result = await searcher.execute(
            WebSearchTool.args_schema(query="nothing found"), CTX
        )
    assert result["total"] == 0
    assert result["results"] == []


async def test_web_search_ddg_error_raises(searcher: WebSearchTool) -> None:
    with patch("jarvis_core.tools.builtins.web_search.DDGS") as mock_ddgs:
        mock_ddgs.return_value.text.side_effect = RuntimeError("rate limited")
        with pytest.raises(ToolError, match="DuckDuckGo search failed"):
            await searcher.execute(
                WebSearchTool.args_schema(query="fail"), CTX
            )


async def test_web_search_max_results_respected(searcher: WebSearchTool) -> None:
    many = [
        {"title": f"R{i}", "href": f"https://ex.com/{i}", "body": f"body {i}"}
        for i in range(10)
    ]
    with patch("jarvis_core.tools.builtins.web_search.DDGS") as mock_ddgs:
        mock_ddgs.return_value.text.return_value = iter(many[:3])
        result = await searcher.execute(
            WebSearchTool.args_schema(query="q", max_results=3), CTX
        )
    # DDGS is told max_results=3; whatever it returns we pass through
    assert result["total"] == 3


async def test_web_search_region_passed_to_ddgs(searcher: WebSearchTool) -> None:
    with patch("jarvis_core.tools.builtins.web_search.DDGS") as mock_ddgs:
        mock_ddgs.return_value.text.return_value = iter(_DDG_RESULTS)
        await searcher.execute(
            WebSearchTool.args_schema(query="chile noticias", region="cl-es"), CTX
        )
    call_kwargs = mock_ddgs.return_value.text.call_args.kwargs
    assert call_kwargs["region"] == "cl-es"


# ── dispatcher integration ─────────────────────────────────────────────────────


@respx.mock
async def test_web_fetch_registered_in_dispatcher() -> None:
    from jarvis_core.tools.dispatcher import ToolDispatcher

    respx.get("https://example.com/").mock(
        return_value=Response(200, text=_SAMPLE_HTML)
    )
    d = ToolDispatcher()
    d.register(WebFetchTool())
    result = await d.dispatch("web_fetch", {"url": "https://example.com/"}, ToolContext())
    assert "<untrusted>" in result["content"]


async def test_web_search_registered_in_dispatcher() -> None:
    from jarvis_core.tools.dispatcher import ToolDispatcher

    with patch("jarvis_core.tools.builtins.web_search.DDGS") as mock_ddgs:
        mock_ddgs.return_value.text.return_value = iter(_DDG_RESULTS)
        d = ToolDispatcher()
        d.register(WebSearchTool())
        result = await d.dispatch(
            "web_search", {"query": "test"}, ToolContext()
        )
    assert result["total"] == 2
