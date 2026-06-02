"""Tests for supervised (headed + persistent-profile) browser mode (Phase 3g.2).

All Playwright calls are mocked so no real browser is required.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import jarvis_core.tools.builtins.browser.session as sess_mod
from jarvis_core.tools.base import ToolContext
from jarvis_core.tools.builtins.browser.click import BrowserClickTool
from jarvis_core.tools.builtins.browser.fill import BrowserFillTool
from jarvis_core.tools.builtins.browser.open import BrowserOpenTool

# ── Fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
async def _reset() -> None:
    sess_mod._session = None
    sess_mod._supervised = False
    sess_mod._lock = asyncio.Lock()
    yield
    sess_mod._session = None
    sess_mod._supervised = False
    sess_mod._lock = asyncio.Lock()


def _make_supervised_handles(page: MagicMock | None = None) -> sess_mod._BrowserHandles:
    if page is None:
        page = MagicMock()
        page.url = "https://example.com"
        page.title = AsyncMock(return_value="Test")
        page.goto = AsyncMock(return_value=MagicMock(status=200))
        page.click = AsyncMock()
        page.fill = AsyncMock()
    context = MagicMock()
    context.close = AsyncMock()
    playwright = MagicMock()
    playwright.stop = AsyncMock()
    return sess_mod._BrowserHandles(
        playwright=playwright, browser=None, page=page, context=context, supervised=True
    )


def _patch_launch(handles: sess_mod._BrowserHandles):
    return patch.object(sess_mod, "_launch", new=AsyncMock(return_value=handles))


# ── set_supervised / is_session_supervised ───────────────────────────────


def test_set_supervised_sets_flag() -> None:
    assert sess_mod._supervised is False
    sess_mod.set_supervised(True)
    assert sess_mod._supervised is True
    sess_mod.set_supervised(False)
    assert sess_mod._supervised is False


async def test_is_session_supervised_false_when_no_session() -> None:
    assert not sess_mod.is_session_supervised()


async def test_is_session_supervised_false_for_headless_session() -> None:
    page = MagicMock()
    page.url = "about:blank"
    browser = MagicMock()
    browser.close = AsyncMock()
    playwright = MagicMock()
    playwright.stop = AsyncMock()
    sess_mod._session = sess_mod._BrowserHandles(
        playwright=playwright, browser=browser, page=page, supervised=False
    )
    assert not sess_mod.is_session_supervised()


async def test_is_session_supervised_true_for_supervised_session() -> None:
    handles = _make_supervised_handles()
    sess_mod._session = handles
    assert sess_mod.is_session_supervised()


# ── get_session with supervised flag ─────────────────────────────────────


async def test_get_session_launches_supervised_when_flag_set() -> None:
    handles = _make_supervised_handles()
    sess_mod.set_supervised(True)
    with _patch_launch(handles) as mock_launch:
        session = await sess_mod.get_session()
    assert session is handles
    mock_launch.assert_awaited_once()


# ── close_session with persistent context ────────────────────────────────


async def test_close_session_uses_context_close_when_browser_none() -> None:
    handles = _make_supervised_handles()
    sess_mod._session = handles
    result = await sess_mod.close_session()
    assert result is True
    assert not sess_mod.is_session_active()
    handles.context.close.assert_awaited_once()
    assert handles.browser is None
    handles.playwright.stop.assert_awaited_once()


# ── Narration callbacks ───────────────────────────────────────────────────


async def test_browser_open_calls_narrate_callback() -> None:
    handles = _make_supervised_handles()
    narrate_calls: list[str] = []
    ctx = ToolContext(extras={"narrate": narrate_calls.append})
    tool = BrowserOpenTool()

    with _patch_launch(handles):
        await tool.execute(tool.args_schema(url="https://example.com"), ctx)

    assert any("example.com" in msg for msg in narrate_calls)


async def test_browser_click_calls_narrate_callback() -> None:
    handles = _make_supervised_handles()
    sess_mod._session = handles
    narrate_calls: list[str] = []
    ctx = ToolContext(extras={"narrate": narrate_calls.append})
    tool = BrowserClickTool()

    await tool.execute(tool.args_schema(selector="#btn"), ctx)

    assert any("#btn" in msg for msg in narrate_calls)


async def test_browser_fill_calls_narrate_callback() -> None:
    handles = _make_supervised_handles()
    sess_mod._session = handles
    narrate_calls: list[str] = []
    ctx = ToolContext(extras={"narrate": narrate_calls.append})
    tool = BrowserFillTool()

    await tool.execute(tool.args_schema(selector="#email", value="test@example.com"), ctx)

    assert any("#email" in msg for msg in narrate_calls)


async def test_narrate_is_optional_no_crash_without_callback() -> None:
    handles = _make_supervised_handles()
    sess_mod._session = handles
    ctx = ToolContext()  # no narrate in extras
    tool = BrowserClickTool()
    # Should not raise
    await tool.execute(tool.args_schema(selector="#btn"), ctx)
