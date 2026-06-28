"""Tests for supervised-browser semantics on the BrowserOS MCP backend.

BrowserOS is always the owner's real, headed browser, so "supervised" simply
means "a session is open". `set_supervised` is a no-op kept for orchestrator
compatibility. These tests cover the shims plus narration callbacks.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

import jarvis_core.tools.builtins.browser.session as sess_mod
from jarvis_core.tools.base import ToolContext
from jarvis_core.tools.builtins.browser.click import BrowserClickTool
from jarvis_core.tools.builtins.browser.fill import BrowserFillTool

# ── Fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
async def _reset() -> AsyncGenerator[None, None]:
    sess_mod._session = None
    sess_mod._current_page = None
    sess_mod._dialect = "new"  # refs are "eN"; dispatch answers the "tabs" list
    sess_mod._lock = asyncio.Lock()
    yield
    sess_mod._session = None
    sess_mod._current_page = None
    sess_mod._dialect = None
    sess_mod._lock = asyncio.Lock()


def _seed_session() -> sess_mod._McpBrowser:
    def _dispatch(name: str, args: dict[str, Any]) -> MagicMock:
        block = MagicMock()
        block.text = "[1] https://mail.google.com/ (Gmail)" if name == "tabs" else "ok"
        result = MagicMock()
        result.content = [block]
        result.isError = False
        return result

    mcp_session = MagicMock()
    mcp_session.call_tool = AsyncMock(side_effect=_dispatch)
    stack = MagicMock()
    stack.aclose = AsyncMock()
    fake = sess_mod._McpBrowser(stack=stack, session=mcp_session)
    sess_mod._session = fake
    return fake


# ── set_supervised / is_session_supervised shims ─────────────────────────


def test_set_supervised_is_noop() -> None:
    sess_mod.set_supervised(True)
    assert not sess_mod.is_session_active()
    sess_mod.set_supervised(False)


async def test_is_session_supervised_false_when_no_session() -> None:
    assert not sess_mod.is_session_supervised()


async def test_is_session_supervised_true_when_session_open() -> None:
    _seed_session()
    assert sess_mod.is_session_supervised()


async def test_close_session_disconnects() -> None:
    fake = _seed_session()
    result = await sess_mod.close_session()
    assert result is True
    assert not sess_mod.is_session_active()
    fake.stack.aclose.assert_awaited_once()


# ── Narration callbacks ──────────────────────────────────────────────────


async def test_browser_click_calls_narrate_callback() -> None:
    _seed_session()
    narrate_calls: list[str] = []
    ctx = ToolContext(extras={"narrate": narrate_calls.append})
    tool = BrowserClickTool()
    await tool.execute(tool.args_schema(ref="e5"), ctx)
    assert any("e5" in msg for msg in narrate_calls)


async def test_browser_fill_calls_narrate_callback() -> None:
    _seed_session()
    narrate_calls: list[str] = []
    ctx = ToolContext(extras={"narrate": narrate_calls.append})
    tool = BrowserFillTool()
    await tool.execute(tool.args_schema(ref="e7", value="test@example.com"), ctx)
    assert any("e7" in msg for msg in narrate_calls)


async def test_narrate_is_optional_no_crash_without_callback() -> None:
    _seed_session()
    ctx = ToolContext()  # no narrate in extras
    tool = BrowserClickTool()
    await tool.execute(tool.args_schema(ref="e5"), ctx)
