"""Tests for browser automation tools (3b.2).

All Playwright calls are mocked via `_launch` patching so no real browser
is required. Each test resets the module-level singleton between runs.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import jarvis_core.tools.builtins.browser.session as sess_mod
from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins.browser.click import BrowserClickTool
from jarvis_core.tools.builtins.browser.close import BrowserCloseTool
from jarvis_core.tools.builtins.browser.extract import BrowserExtractTool
from jarvis_core.tools.builtins.browser.fill import BrowserFillTool
from jarvis_core.tools.builtins.browser.open import BrowserOpenTool
from jarvis_core.tools.dispatcher import ToolDispatcher, always_grant

# ── Fixtures ────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
async def _reset_session() -> AsyncGenerator[None, None]:
    """Ensure module-level browser session is cleared between tests."""
    sess_mod._session = None
    sess_mod._supervised = False
    # Reset the lock too so async state is clean across tests.
    sess_mod._lock = asyncio.Lock()
    yield
    sess_mod._session = None
    sess_mod._supervised = False
    sess_mod._lock = asyncio.Lock()


def _make_mock_page(
    *,
    title: str = "Test Page",
    url: str = "https://example.com",
    inner_text: str = "Hello world",
    query_selector_returns: Any = ...,  # ... means "return a mock element"
) -> MagicMock:
    """Build a mock Playwright Page object."""
    page = MagicMock()
    page.url = url
    page.title = AsyncMock(return_value=title)
    page.goto = AsyncMock(return_value=MagicMock(status=200))
    page.click = AsyncMock()
    page.fill = AsyncMock()

    element = MagicMock()
    element.inner_text = AsyncMock(return_value=inner_text)

    if query_selector_returns is ...:
        page.query_selector = AsyncMock(return_value=element)
    else:
        page.query_selector = AsyncMock(return_value=query_selector_returns)

    return page


def _make_mock_handles(
    page: MagicMock | None = None, *, supervised: bool = False
) -> sess_mod._BrowserHandles:
    """Return a _BrowserHandles with mocked playwright/browser/page."""
    if page is None:
        page = _make_mock_page()
    browser = MagicMock()
    browser.close = AsyncMock()
    playwright = MagicMock()
    playwright.stop = AsyncMock()
    return sess_mod._BrowserHandles(
        playwright=playwright, browser=browser, page=page, supervised=supervised
    )


def _patch_launch(handles: sess_mod._BrowserHandles) -> Any:
    """Return a context manager that patches `_launch` to return `handles`."""
    return patch.object(sess_mod, "_launch", new=AsyncMock(return_value=handles))


CTX = ToolContext()


# ── Session helpers ──────────────────────────────────────────────────────


async def test_get_session_creates_on_first_call() -> None:
    handles = _make_mock_handles()
    with _patch_launch(handles):
        session = await sess_mod.get_session()
    assert session is handles
    assert sess_mod.is_session_active()


async def test_get_session_reuses_existing() -> None:
    handles = _make_mock_handles()
    with _patch_launch(handles) as mock_launch:
        await sess_mod.get_session()
        await sess_mod.get_session()
    mock_launch.assert_awaited_once()


async def test_close_session_returns_true_when_open() -> None:
    handles = _make_mock_handles()
    with _patch_launch(handles):
        await sess_mod.get_session()
    result = await sess_mod.close_session()
    assert result is True
    assert not sess_mod.is_session_active()
    handles.browser.close.assert_awaited_once()
    handles.playwright.stop.assert_awaited_once()


async def test_close_session_returns_false_when_none() -> None:
    result = await sess_mod.close_session()
    assert result is False


# ── CDP attach (3g.3, KI-23) ─────────────────────────────────────────────


def _make_mock_pw(
    *, cdp_succeeds: bool = True, existing_page: bool = True
) -> tuple[MagicMock, MagicMock]:
    """Build a mock Playwright object and the page its browser exposes."""
    page = _make_mock_page()
    context = MagicMock()
    context.pages = [page] if existing_page else []
    context.new_page = AsyncMock(return_value=page)
    context.close = AsyncMock()

    browser = MagicMock()
    browser.contexts = [context]
    browser.new_context = AsyncMock(return_value=context)
    browser.new_page = AsyncMock(return_value=page)
    browser.close = AsyncMock()

    pw = MagicMock()
    if cdp_succeeds:
        pw.chromium.connect_over_cdp = AsyncMock(return_value=browser)
    else:
        pw.chromium.connect_over_cdp = AsyncMock(side_effect=ConnectionError("refused"))
    pw.chromium.launch_persistent_context = AsyncMock(return_value=context)
    pw.chromium.launch = AsyncMock(return_value=browser)
    pw.stop = AsyncMock()
    return pw, page


def _patch_async_playwright(pw: MagicMock) -> Any:
    """Patch `playwright.async_api.async_playwright` to yield `pw` on start()."""
    ap = MagicMock()
    ap.start = AsyncMock(return_value=pw)
    return patch("playwright.async_api.async_playwright", return_value=ap)


async def test_connect_cdp_attaches_to_existing_browser() -> None:
    pw, page = _make_mock_pw(cdp_succeeds=True)
    handles = await sess_mod._connect_cdp(pw)
    assert handles is not None
    assert handles.cdp is True
    assert handles.supervised is True
    assert handles.page is page
    assert handles.browser is not None
    pw.chromium.connect_over_cdp.assert_awaited_once_with(sess_mod._CDP_URL)


async def test_connect_cdp_returns_none_when_unreachable() -> None:
    pw, _ = _make_mock_pw(cdp_succeeds=False)
    handles = await sess_mod._connect_cdp(pw)
    assert handles is None


async def test_launch_supervised_prefers_cdp(monkeypatch: pytest.MonkeyPatch) -> None:
    pw, _ = _make_mock_pw(cdp_succeeds=True)
    monkeypatch.setattr(sess_mod, "_supervised", True)
    monkeypatch.setattr(sess_mod, "_CDP_ENABLED", True)
    with _patch_async_playwright(pw):
        handles = await sess_mod._launch()
    assert handles.cdp is True
    pw.chromium.connect_over_cdp.assert_awaited_once()
    pw.chromium.launch_persistent_context.assert_not_awaited()


async def test_launch_supervised_falls_back_to_persistent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    pw, _ = _make_mock_pw(cdp_succeeds=False)
    monkeypatch.setattr(sess_mod, "_supervised", True)
    monkeypatch.setattr(sess_mod, "_CDP_ENABLED", True)
    monkeypatch.setattr(sess_mod, "_USER_DATA_DIR", tmp_path / "profile")
    with _patch_async_playwright(pw):
        handles = await sess_mod._launch()
    assert handles.cdp is False
    assert handles.supervised is True
    pw.chromium.connect_over_cdp.assert_awaited_once()
    pw.chromium.launch_persistent_context.assert_awaited_once()


async def test_launch_supervised_skips_cdp_when_disabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    pw, _ = _make_mock_pw(cdp_succeeds=True)
    monkeypatch.setattr(sess_mod, "_supervised", True)
    monkeypatch.setattr(sess_mod, "_CDP_ENABLED", False)
    monkeypatch.setattr(sess_mod, "_USER_DATA_DIR", tmp_path / "profile")
    with _patch_async_playwright(pw):
        handles = await sess_mod._launch()
    assert handles.cdp is False
    pw.chromium.connect_over_cdp.assert_not_awaited()
    pw.chromium.launch_persistent_context.assert_awaited_once()


async def test_close_session_cdp_disconnects_without_closing_chrome() -> None:
    page = _make_mock_page()
    browser = MagicMock()
    browser.close = AsyncMock()
    playwright = MagicMock()
    playwright.stop = AsyncMock()
    handles = sess_mod._BrowserHandles(
        playwright=playwright,
        browser=browser,
        page=page,
        context=MagicMock(),
        supervised=True,
        cdp=True,
    )
    with _patch_launch(handles):
        await sess_mod.get_session()
    result = await sess_mod.close_session()
    assert result is True
    browser.close.assert_not_awaited()  # owner's Chrome stays open
    playwright.stop.assert_awaited_once()  # we only disconnect


# ── BrowserOpenTool ──────────────────────────────────────────────────────


async def test_browser_open_returns_title_and_url() -> None:
    page = _make_mock_page(title="Google", url="https://google.com")
    handles = _make_mock_handles(page)
    tool = BrowserOpenTool()

    with _patch_launch(handles):
        result = await tool.execute(
            tool.args_schema(url="https://google.com"),
            CTX,
        )

    assert result["title"] == "Google"
    assert result["url"] == "https://google.com"
    assert result["status_code"] == 200
    page.goto.assert_awaited_once()


async def test_browser_open_sensitivity_is_safe() -> None:
    assert BrowserOpenTool.sensitivity == "safe"


async def test_browser_open_raises_tool_error_on_goto_failure() -> None:
    page = _make_mock_page()
    page.goto = AsyncMock(side_effect=Exception("network error"))
    handles = _make_mock_handles(page)
    tool = BrowserOpenTool()

    with _patch_launch(handles), pytest.raises(ToolError, match="network error"):
        await tool.execute(
            tool.args_schema(url="https://example.com"),
            CTX,
        )


async def test_browser_open_raises_tool_error_when_playwright_missing() -> None:
    tool = BrowserOpenTool()
    missing_msg = "playwright is not installed"

    async def _raise_import(*_: Any, **__: Any) -> sess_mod._BrowserHandles:
        raise ImportError(missing_msg)

    with (
        patch.object(sess_mod, "_launch", new=_raise_import),
        pytest.raises(ToolError, match="playwright is not installed"),
    ):
        await tool.execute(
            tool.args_schema(url="https://example.com"),
            CTX,
        )


# ── BrowserExtractTool ───────────────────────────────────────────────────


async def test_browser_extract_wraps_in_untrusted() -> None:
    page = _make_mock_page(inner_text="Some page content")
    handles = _make_mock_handles(page)
    tool = BrowserExtractTool()

    sess_mod._session = handles  # pre-seed session
    result = await tool.execute(tool.args_schema(), CTX)

    assert result["content"].startswith("<untrusted>")
    assert result["content"].endswith("</untrusted>")
    assert "Some page content" in result["content"]


async def test_browser_extract_truncates_to_max_chars() -> None:
    long_text = "x" * 20_000
    page = _make_mock_page(inner_text=long_text)
    handles = _make_mock_handles(page)
    tool = BrowserExtractTool()

    sess_mod._session = handles
    result = await tool.execute(tool.args_schema(max_chars=100), CTX)

    assert result["chars"] == 100
    assert result["truncated"] is True


async def test_browser_extract_raises_when_no_session() -> None:
    tool = BrowserExtractTool()
    with pytest.raises(ToolError, match="No browser session"):
        await tool.execute(tool.args_schema(), CTX)


async def test_browser_extract_raises_when_selector_not_found() -> None:
    page = _make_mock_page(query_selector_returns=None)
    handles = _make_mock_handles(page)
    sess_mod._session = handles
    tool = BrowserExtractTool()

    with pytest.raises(ToolError, match="not found"):
        await tool.execute(tool.args_schema(selector="#missing"), CTX)


async def test_browser_extract_sensitivity_is_safe() -> None:
    assert BrowserExtractTool.sensitivity == "safe"


# ── BrowserClickTool ─────────────────────────────────────────────────────


async def test_browser_click_calls_page_click() -> None:
    page = _make_mock_page()
    handles = _make_mock_handles(page)
    sess_mod._session = handles
    tool = BrowserClickTool()

    result = await tool.execute(tool.args_schema(selector="#btn"), CTX)

    page.click.assert_awaited_once()
    assert result["clicked"] == "#btn"


async def test_browser_click_raises_when_no_session() -> None:
    tool = BrowserClickTool()
    with pytest.raises(ToolError, match="No browser session"):
        await tool.execute(tool.args_schema(selector="#btn"), CTX)


async def test_browser_click_raises_tool_error_on_failure() -> None:
    page = _make_mock_page()
    page.click = AsyncMock(side_effect=Exception("element not found"))
    handles = _make_mock_handles(page)
    sess_mod._session = handles
    tool = BrowserClickTool()

    with pytest.raises(ToolError, match="element not found"):
        await tool.execute(tool.args_schema(selector="#missing"), CTX)


async def test_browser_click_sensitivity_is_safe() -> None:
    assert BrowserClickTool.sensitivity == "safe"


# ── BrowserFillTool ──────────────────────────────────────────────────────


async def test_browser_fill_calls_page_fill() -> None:
    page = _make_mock_page()
    handles = _make_mock_handles(page)
    sess_mod._session = handles
    tool = BrowserFillTool()

    result = await tool.execute(tool.args_schema(selector="#email", value="user@example.com"), CTX)

    page.fill.assert_awaited_once()
    assert result["filled"] == "#email"


async def test_browser_fill_raises_when_no_session() -> None:
    tool = BrowserFillTool()
    with pytest.raises(ToolError, match="No browser session"):
        await tool.execute(tool.args_schema(selector="#q", value="hello"), CTX)


async def test_browser_fill_sensitivity_is_safe() -> None:
    assert BrowserFillTool.sensitivity == "safe"


# ── BrowserCloseTool ─────────────────────────────────────────────────────


async def test_browser_close_returns_closed_when_session_exists() -> None:
    handles = _make_mock_handles()
    sess_mod._session = handles
    tool = BrowserCloseTool()

    result = await tool.execute(tool.args_schema(), CTX)

    assert result["status"] == "closed"
    handles.browser.close.assert_awaited_once()
    handles.playwright.stop.assert_awaited_once()


async def test_browser_close_returns_already_closed_when_no_session() -> None:
    tool = BrowserCloseTool()
    result = await tool.execute(tool.args_schema(), CTX)
    assert result["status"] == "already_closed"


async def test_browser_close_sensitivity_is_safe() -> None:
    assert BrowserCloseTool.sensitivity == "safe"


# ── Dispatcher registration ──────────────────────────────────────────────


async def test_all_browser_tools_register_in_dispatcher() -> None:
    d = ToolDispatcher(confirmation_provider=always_grant)
    d.register(BrowserOpenTool())
    d.register(BrowserClickTool())
    d.register(BrowserExtractTool())
    d.register(BrowserFillTool())
    d.register(BrowserCloseTool())

    names = {t.name for t in d.list_tools()}
    assert "browser_open" in names
    assert "browser_click" in names
    assert "browser_extract" in names
    assert "browser_fill" in names
    assert "browser_close" in names


async def test_browser_open_runs_without_consent() -> None:
    """browser_open is safe — dispatcher runs it without needing consent."""
    page = _make_mock_page(title="Test", url="https://example.com")
    handles = _make_mock_handles(page)

    from jarvis_core.tools.dispatcher import always_deny

    d = ToolDispatcher(confirmation_provider=always_deny)
    d.register(BrowserOpenTool())

    with _patch_launch(handles):
        result = await d.dispatch("browser_open", {"url": "https://example.com"}, CTX)
    assert result["title"] == "Test"
