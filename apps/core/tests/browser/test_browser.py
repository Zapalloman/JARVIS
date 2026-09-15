"""Tests for browser automation tools (BrowserOS MCP backend).

No real BrowserOS/MCP server is required: a fake MCP session is injected as the
module-level singleton, and its `call_tool` dispatches canned results per tool
name. The real `call_tool` / `get_current_page` logic in session.py runs against
that fake, so the tools are exercised end-to-end.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncGenerator
from pathlib import Path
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
from jarvis_core.tools.builtins.browser.snapshot import BrowserSnapshotTool
from jarvis_core.tools.dispatcher import ToolDispatcher, always_grant

# ── Fixtures ────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
async def _reset_session() -> AsyncGenerator[None, None]:
    """Clear the module-level browser singleton between tests.

    Default the dialect to "new" (tabs/navigate/snapshot/act/read) since the
    canned _RESPONSES model that API; old-dialect tests override _dialect.
    """
    sess_mod._session = None
    sess_mod._current_page = None
    sess_mod._dialect = "new"
    sess_mod._lock = asyncio.Lock()
    sess_mod._SHOT_SETTLE_SECONDS = 0.0  # don't sleep in tests
    yield
    sess_mod._session = None
    sess_mod._current_page = None
    sess_mod._dialect = None
    sess_mod._lock = asyncio.Lock()


def _fake_result(text: str, *, is_error: bool = False) -> MagicMock:
    """Build a fake MCP CallToolResult with one text content block."""
    block = MagicMock()
    block.text = text
    result = MagicMock()
    result.content = [block]
    result.isError = is_error
    return result


# Canned MCP responses keyed by BrowserOS tool name (current API: tabs/navigate/
# snapshot/act/read).
# navigate/act auto-include a fresh snapshot in their result (real BrowserOS
# behaviour), which browser_open/browser_click hand back to the model.
_RESPONSES: dict[str, str] = {
    "tabs": "[1] https://mail.google.com/#inbox (Gmail)",
    "navigate": 'navigated (url) -> https://example.com/\n- link "Open me" [ref=e5]',
    "snapshot": '- link "Open me" [ref=e5]\n- textbox "Search" [ref=e7]',
    "act": 'ok (click)\n- link "Next" [ref=e9]',
    "read": "# Title\n\nSome page body text.",
}


def _make_fake_session(overrides: dict[str, Any] | None = None) -> sess_mod._McpBrowser:
    """Build a fake _McpBrowser whose call_tool dispatches canned results.

    `overrides` maps a tool name to either a string (returned as text) or a
    callable(name, args) -> CallToolResult for custom behaviour.
    """
    table = dict(_RESPONSES)

    def _dispatch(name: str, args: dict[str, Any]) -> MagicMock:
        if overrides and name in overrides:
            ov = overrides[name]
            return ov(name, args) if callable(ov) else _fake_result(ov)
        return _fake_result(table.get(name, "{}"))

    mcp_session = MagicMock()
    mcp_session.call_tool = AsyncMock(side_effect=_dispatch)
    stack = MagicMock()
    stack.aclose = AsyncMock()
    return sess_mod._McpBrowser(stack=stack, session=mcp_session)


def _seed_session(overrides: dict[str, Any] | None = None) -> sess_mod._McpBrowser:
    fake = _make_fake_session(overrides)
    sess_mod._session = fake
    return fake


CTX = ToolContext()


# ── Session lifecycle ────────────────────────────────────────────────────


async def test_get_session_creates_on_first_call() -> None:
    fake = _make_fake_session()
    with patch.object(sess_mod, "_connect", new=AsyncMock(return_value=fake)):
        session = await sess_mod.get_session()
    assert session is fake
    assert sess_mod.is_session_active()


async def test_get_session_reuses_existing() -> None:
    fake = _make_fake_session()
    with patch.object(sess_mod, "_connect", new=AsyncMock(return_value=fake)) as mock_connect:
        await sess_mod.get_session()
        await sess_mod.get_session()
    mock_connect.assert_awaited_once()


async def test_close_session_disconnects_and_resets() -> None:
    fake = _seed_session()
    sess_mod._current_page = 1
    result = await sess_mod.close_session()
    assert result is True
    assert not sess_mod.is_session_active()
    assert sess_mod._current_page is None
    fake.stack.aclose.assert_awaited_once()


async def test_close_session_returns_false_when_none() -> None:
    assert await sess_mod.close_session() is False


async def test_connect_fails_fast_when_endpoint_never_comes_up() -> None:
    """A failed launch must raise a clear error, not hang on initialize()."""
    with (
        patch.object(sess_mod, "_ensure_browseros_running", new=AsyncMock(return_value=False)),
        pytest.raises(RuntimeError, match="not reachable"),
    ):
        await sess_mod._connect()


def test_graphical_env_noop_when_display_present(monkeypatch: pytest.MonkeyPatch) -> None:
    """Inside a graphical session we inherit as-is — discover nothing."""
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    assert sess_mod._graphical_env() == {}


def test_graphical_env_discovers_from_runtime_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With no display in env, discover the live session from XDG_RUNTIME_DIR."""
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    # Wayland socket + its lock sidecar (which must be ignored).
    (tmp_path / "wayland-1").touch()
    (tmp_path / "wayland-1.lock").touch()
    # Hyprland instance dir.
    (tmp_path / "hypr" / "SIG123").mkdir(parents=True)

    env = sess_mod._graphical_env()
    assert env["WAYLAND_DISPLAY"] == "wayland-1"
    assert env["HYPRLAND_INSTANCE_SIGNATURE"] == "SIG123"
    assert env["XDG_CURRENT_DESKTOP"] == "Hyprland"


async def test_is_session_supervised_tracks_active() -> None:
    assert not sess_mod.is_session_supervised()
    _seed_session()
    assert sess_mod.is_session_supervised()


async def test_set_supervised_is_noop() -> None:
    sess_mod.set_supervised(True)  # must not raise; no headless concept any more
    assert not sess_mod.is_session_active()


# ── call_tool / current-page ─────────────────────────────────────────────


async def test_call_tool_flattens_text() -> None:
    _seed_session()
    assert await sess_mod.call_tool("snapshot", {"page": 1}) == _RESPONSES["snapshot"]


async def test_call_tool_raises_on_mcp_error() -> None:
    _seed_session(overrides={"click": lambda n, a: _fake_result("bad element", is_error=True)})
    with pytest.raises(RuntimeError, match="bad element"):
        await sess_mod.call_tool("click", {"page": 1, "element": 99})


async def test_call_tool_times_out_instead_of_hanging(monkeypatch: pytest.MonkeyPatch) -> None:
    """A stalled MCP reply must raise, not block forever (KI-32).

    A frozen BrowserOS request used to hang the await → tool-loop → orchestrator
    → voice loop, leaving Jarvis mute. The bounded timeout turns it into a normal
    tool error the model can recover from.
    """
    fake = _seed_session()

    async def _never_returns(name: str, args: dict[str, Any]) -> MagicMock:
        await asyncio.Event().wait()  # blocks until cancelled
        raise AssertionError("unreachable")

    fake.session.call_tool = AsyncMock(side_effect=_never_returns)
    monkeypatch.setattr(sess_mod, "_CALL_TIMEOUT_SECONDS", 0.05)
    with pytest.raises(RuntimeError, match="timed out"):
        await sess_mod.call_tool("take_snapshot", {"page": 1})


async def test_call_tool_reconnects_when_transport_dead() -> None:
    """A dead cached session must be dropped and the call retried once (KI-45).

    BrowserOS dying under us (crash, owner closes the window) used to wedge the
    whole browser layer: every call hit anyio.ClosedResourceError until the
    gateway restarted.
    """
    import anyio

    dead = _seed_session()
    dead.session.call_tool = AsyncMock(side_effect=anyio.ClosedResourceError())
    fresh = _make_fake_session()
    with patch.object(sess_mod, "_connect", new=AsyncMock(return_value=fresh)):
        result = await sess_mod.call_tool("snapshot", {"page": 1})
    assert result == _RESPONSES["snapshot"]
    assert sess_mod._session is fresh
    dead.stack.aclose.assert_awaited_once()


async def test_call_tool_raises_clean_error_when_retry_also_dead() -> None:
    """If the reconnected session is dead too, surface a RuntimeError, not a raw
    transport traceback."""
    import anyio

    dead = _seed_session()
    dead.session.call_tool = AsyncMock(side_effect=anyio.ClosedResourceError())
    also_dead = _make_fake_session()
    also_dead.session.call_tool = AsyncMock(side_effect=anyio.BrokenResourceError())
    with (
        patch.object(sess_mod, "_connect", new=AsyncMock(return_value=also_dead)),
        pytest.raises(RuntimeError, match="connection lost"),
    ):
        await sess_mod.call_tool("snapshot", {"page": 1})


async def test_get_current_page_defaults_to_first_tab() -> None:
    _seed_session()
    assert await sess_mod.get_current_page() == 1
    # Cached afterwards.
    assert sess_mod._current_page == 1


async def test_get_current_page_uses_cached_value() -> None:
    fake = _seed_session()
    sess_mod._current_page = 7
    assert await sess_mod.get_current_page() == 7
    fake.session.call_tool.assert_not_awaited()


# ── BrowserOpenTool ──────────────────────────────────────────────────────


# HttpUrl normalizes "https://example.com" → "https://example.com/" (trailing slash).
_URL = "https://example.com/"


async def test_browser_open_new_tab_when_no_session() -> None:
    # `tabs` lists only a Gmail tab, so example.com has no existing tab → open new.
    fake = _make_fake_session()
    tool = BrowserOpenTool()
    with patch.object(sess_mod, "_connect", new=AsyncMock(return_value=fake)):
        result = await tool.execute(tool.args_schema(url=_URL), CTX)
    assert result["url"] == _URL
    assert result["page"] == 1
    fake.session.call_tool.assert_any_await(
        "tabs", {"action": "new", "url": _URL, "background": False}
    )


async def test_browser_open_returns_inline_snapshot() -> None:
    """browser_open hands back the snapshot navigate auto-includes, so the model
    can click without a separate browser_snapshot round-trip (KI-25)."""
    _seed_session()
    sess_mod._current_page = 1
    tool = BrowserOpenTool()
    result = await tool.execute(tool.args_schema(url=_URL), CTX)
    assert result["snapshot"].startswith("<untrusted>")
    assert "[ref=e5]" in result["snapshot"]


async def test_browser_open_reuses_open_tab_on_same_host() -> None:
    """No session + a tab already open on the target site → navigate it, no new tab."""
    fake = _make_fake_session()
    tool = BrowserOpenTool()
    url = "https://mail.google.com/mail/u/0/"
    with patch.object(sess_mod, "_connect", new=AsyncMock(return_value=fake)):
        result = await tool.execute(tool.args_schema(url=url), CTX)
    assert result["page"] == 1
    fake.session.call_tool.assert_any_await("navigate", {"page": 1, "action": "url", "url": url})
    # action=new must not have been used (we reused the open Gmail tab).
    new_calls = [
        c
        for c in fake.session.call_tool.await_args_list
        if c.args[0] == "tabs" and c.args[1].get("action") == "new"
    ]
    assert not new_calls


async def test_find_page_for_url_matches_www_and_inline_url() -> None:
    _seed_session(overrides={"tabs": "[2] https://www.example.com/x (Example)"})
    assert await sess_mod.find_page_for_url("https://example.com/") == 2


async def test_find_page_for_url_none_when_no_match() -> None:
    _seed_session()
    assert await sess_mod.find_page_for_url("https://news.ycombinator.com/") is None


async def test_find_page_for_url_none_on_listing_failure() -> None:
    _seed_session(overrides={"tabs": lambda n, a: _fake_result("boom", is_error=True)})
    assert await sess_mod.find_page_for_url("https://example.com/") is None


async def test_browser_open_navigates_existing_tab() -> None:
    fake = _seed_session()
    sess_mod._current_page = 3
    tool = BrowserOpenTool()
    await tool.execute(tool.args_schema(url=_URL), CTX)
    fake.session.call_tool.assert_any_await("navigate", {"page": 3, "action": "url", "url": _URL})


async def test_browser_open_sensitivity_is_safe() -> None:
    assert BrowserOpenTool.sensitivity == "safe"


async def test_browser_open_raises_tool_error_on_failure() -> None:
    fake = _make_fake_session(overrides={"tabs": lambda n, a: _fake_result("boom", is_error=True)})
    tool = BrowserOpenTool()
    with (
        patch.object(sess_mod, "_connect", new=AsyncMock(return_value=fake)),
        pytest.raises(ToolError, match="Failed to open"),
    ):
        await tool.execute(tool.args_schema(url=_URL), CTX)


# ── BrowserSnapshotTool ──────────────────────────────────────────────────


async def test_browser_snapshot_returns_indexed_elements_untrusted() -> None:
    _seed_session()
    tool = BrowserSnapshotTool()
    result = await tool.execute(tool.args_schema(), CTX)
    assert result["snapshot"].startswith("<untrusted>")
    assert result["snapshot"].endswith("</untrusted>")
    assert "[ref=e5]" in result["snapshot"]
    assert result["page"] == 1


async def test_browser_snapshot_truncates() -> None:
    from jarvis_core.tools.builtins.browser.session import _SNAPSHOT_MAX_CHARS as _MAX_CHARS

    big = "- link [ref=e1] " * 5000
    _seed_session(overrides={"snapshot": big})
    tool = BrowserSnapshotTool()
    result = await tool.execute(tool.args_schema(), CTX)
    assert result["truncated"] is True
    assert result["chars"] == _MAX_CHARS


async def test_browser_snapshot_sensitivity_is_safe() -> None:
    assert BrowserSnapshotTool.sensitivity == "safe"


# ── BrowserClickTool ─────────────────────────────────────────────────────


async def test_browser_click_clicks_by_ref() -> None:
    fake = _seed_session()
    sess_mod._current_page = 1
    tool = BrowserClickTool()
    result = await tool.execute(tool.args_schema(ref="e5"), CTX)
    assert result["clicked"] == "e5"
    fake.session.call_tool.assert_any_await("act", {"page": 1, "kind": "click", "ref": "e5"})


async def test_browser_click_returns_inline_snapshot() -> None:
    """browser_click hands back the snapshot act auto-includes, so the model can
    keep acting on the new page without a separate browser_snapshot (KI-25)."""
    _seed_session()
    sess_mod._current_page = 1
    tool = BrowserClickTool()
    result = await tool.execute(tool.args_schema(ref="e5"), CTX)
    assert result["snapshot"].startswith("<untrusted>")
    assert "[ref=e9]" in result["snapshot"]


async def test_browser_click_adopts_tab_opened_by_click() -> None:
    """Gmail opens messages in a NEW tab: click_ref must adopt it as the current
    page and return ITS snapshot, so the model reads the mail not the stale inbox
    (observed 2026-08-28 — the model kept extracting the inbox and re-opened
    ``#inbox`` instead)."""
    tabs_state = {"calls": 0}

    def _stateful_tabs(name: str, args: dict[str, Any]) -> MagicMock:
        del name, args
        tabs_state["calls"] += 1
        if tabs_state["calls"] == 1:  # pre-click listing: only the inbox tab
            return _fake_result("[1] https://mail.google.com/#inbox (Gmail)")
        # after the click: a new tab [2] appeared with the opened message.
        return _fake_result(
            "[1] https://mail.google.com/#inbox (Gmail)\n"
            "[2] https://mail.google.com/mail/u/0/#inbox/THREAD (Mensaje)"
        )

    _seed_session(overrides={"tabs": _stateful_tabs})
    sess_mod._current_page = 1
    tool = BrowserClickTool()
    result = await tool.execute(tool.args_schema(ref="e5"), CTX)
    # The click adopted tab 2 (the opened message), not the inbox.
    assert sess_mod._current_page == 2
    assert result["page"] == 2
    assert result["snapshot"].startswith("<untrusted>")
    assert "[ref=e5]" in result["snapshot"]


async def test_browser_click_no_tab_adoption_when_none_opened() -> None:
    """A click that does not open a new tab keeps the current page unchanged."""
    _seed_session()  # `tabs` always returns just [1]
    sess_mod._current_page = 1
    tool = BrowserClickTool()
    result = await tool.execute(tool.args_schema(ref="e5"), CTX)
    assert sess_mod._current_page == 1
    assert result["page"] == 1


async def test_browser_click_raises_when_no_session() -> None:
    tool = BrowserClickTool()
    with pytest.raises(ToolError, match="No browser session"):
        await tool.execute(tool.args_schema(ref="e5"), CTX)


async def test_browser_click_raises_tool_error_on_failure() -> None:
    _seed_session(overrides={"act": lambda n, a: _fake_result("not found", is_error=True)})
    tool = BrowserClickTool()
    with pytest.raises(ToolError, match="Failed to click"):
        await tool.execute(tool.args_schema(ref="e99"), CTX)


async def test_browser_click_sensitivity_is_safe() -> None:
    assert BrowserClickTool.sensitivity == "safe"


# ── BrowserFillTool ──────────────────────────────────────────────────────


async def test_browser_fill_fills_by_ref() -> None:
    fake = _seed_session()
    sess_mod._current_page = 1
    tool = BrowserFillTool()
    result = await tool.execute(tool.args_schema(ref="e7", value="hola@x.com"), CTX)
    assert result["filled"] == "e7"
    fake.session.call_tool.assert_any_await(
        "act", {"page": 1, "kind": "fill", "ref": "e7", "value": "hola@x.com"}
    )


async def test_browser_fill_returns_new_refs_without_an_extra_snapshot() -> None:
    fresh = 'ok (fill)\n- button "Submit" [ref=e91]'
    fake = _seed_session(overrides={"act": fresh})
    sess_mod._current_page = 1
    tool = BrowserFillTool()
    result = await tool.execute(tool.args_schema(ref="e7", value="synthetic"), CTX)
    assert result["snapshot"] == f"<untrusted>\n{fresh}\n</untrusted>"
    assert result["chars"] == len(fresh)
    names = [call.args[0] for call in fake.session.call_tool.await_args_list]
    assert names.count("act") == 1
    assert "snapshot" not in names


async def test_browser_fill_raises_when_no_session() -> None:
    tool = BrowserFillTool()
    with pytest.raises(ToolError, match="No browser session"):
        await tool.execute(tool.args_schema(ref="e7", value="x"), CTX)


async def test_browser_fill_sensitivity_is_safe() -> None:
    assert BrowserFillTool.sensitivity == "safe"


# ── BrowserExtractTool ───────────────────────────────────────────────────


async def test_browser_extract_wraps_in_untrusted() -> None:
    _seed_session()
    tool = BrowserExtractTool()
    result = await tool.execute(tool.args_schema(), CTX)
    assert result["content"].startswith("<untrusted>")
    assert "Some page body text." in result["content"]


async def test_browser_extract_passes_selector() -> None:
    fake = _seed_session()
    sess_mod._current_page = 1
    tool = BrowserExtractTool()
    await tool.execute(tool.args_schema(selector="main"), CTX)
    fake.session.call_tool.assert_any_await(
        "read", {"page": 1, "format": "markdown", "selector": "main"}
    )


async def test_browser_extract_raises_when_no_session() -> None:
    tool = BrowserExtractTool()
    with pytest.raises(ToolError, match="No browser session"):
        await tool.execute(tool.args_schema(), CTX)


async def test_browser_extract_sensitivity_is_safe() -> None:
    assert BrowserExtractTool.sensitivity == "safe"


# ── BrowserCloseTool ─────────────────────────────────────────────────────


async def test_browser_close_returns_closed_when_session_exists() -> None:
    fake = _seed_session()
    tool = BrowserCloseTool()
    result = await tool.execute(tool.args_schema(), CTX)
    assert result["status"] == "closed"
    fake.stack.aclose.assert_awaited_once()


async def test_browser_close_returns_already_closed_when_no_session() -> None:
    tool = BrowserCloseTool()
    result = await tool.execute(tool.args_schema(), CTX)
    assert result["status"] == "already_closed"


async def test_browser_close_sensitivity_is_safe() -> None:
    assert BrowserCloseTool.sensitivity == "safe"


# ── Dispatcher registration ──────────────────────────────────────────────


async def test_all_browser_tools_register_in_dispatcher() -> None:
    d = ToolDispatcher(confirmation_provider=always_grant)
    for tool in (
        BrowserOpenTool(),
        BrowserSnapshotTool(),
        BrowserClickTool(),
        BrowserExtractTool(),
        BrowserFillTool(),
        BrowserCloseTool(),
    ):
        d.register(tool)
    names = {t.name for t in d.list_tools()}
    assert names >= {
        "browser_open",
        "browser_snapshot",
        "browser_click",
        "browser_extract",
        "browser_fill",
        "browser_close",
    }


async def test_browser_dispatch_requires_owned_context() -> None:
    d = ToolDispatcher()
    d.register(BrowserOpenTool())
    with pytest.raises(ToolError, match="session_id"):
        await d.dispatch("browser_open", {"url": "https://example.com"}, CTX)
    assert sess_mod._session is None


# ── Auto-launch (KI: zero-setup BrowserOS) ───────────────────────────────


@pytest.mark.asyncio
async def test_ensure_running_noop_when_endpoint_up() -> None:
    with (
        patch.object(sess_mod, "_mcp_endpoint_up", new=AsyncMock(return_value=True)),
        patch.object(sess_mod.subprocess, "Popen") as popen,
    ):
        assert await sess_mod._ensure_browseros_running() is True
        popen.assert_not_called()


@pytest.mark.asyncio
async def test_ensure_running_launches_then_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    # Endpoint down on first probe, up after launch.
    probe = AsyncMock(side_effect=[False, True])
    monkeypatch.setattr(sess_mod, "_AUTOLAUNCH", True)
    monkeypatch.setattr(sess_mod, "_LAUNCH_POLL_INTERVAL", 0.0)
    with (
        patch.object(sess_mod, "_mcp_endpoint_up", new=probe),
        patch.object(sess_mod, "_find_browseros_bin", return_value="/fake/BrowserOS"),
        patch.object(sess_mod.subprocess, "Popen") as popen,
    ):
        assert await sess_mod._ensure_browseros_running() is True
        popen.assert_called_once()


@pytest.mark.asyncio
async def test_mcp_endpoint_up_treats_503_as_not_ready() -> None:
    """A 503 means BrowserOS opened the port but its MCP server is still starting;
    connecting then hangs forever (KI-32). The probe must report not-ready."""
    import httpx
    import respx

    with respx.mock:
        respx.get(sess_mod.MCP_URL).mock(return_value=httpx.Response(503))
        assert await sess_mod._mcp_endpoint_up() is False


@pytest.mark.asyncio
async def test_mcp_endpoint_up_ready_on_non_503() -> None:
    """Any non-503 response (even a 4xx) means the server is serving → ready."""
    import httpx
    import respx

    with respx.mock:
        respx.get(sess_mod.MCP_URL).mock(return_value=httpx.Response(405))
        assert await sess_mod._mcp_endpoint_up() is True


@pytest.mark.asyncio
async def test_ensure_running_no_binary_returns_false() -> None:
    with (
        patch.object(sess_mod, "_mcp_endpoint_up", new=AsyncMock(return_value=False)),
        patch.object(sess_mod, "_find_browseros_bin", return_value=None),
        patch.object(sess_mod.subprocess, "Popen") as popen,
    ):
        assert await sess_mod._ensure_browseros_running() is False
        popen.assert_not_called()


@pytest.mark.asyncio
async def test_ensure_running_disabled_skips_launch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sess_mod, "_AUTOLAUNCH", False)
    with (
        patch.object(sess_mod, "_mcp_endpoint_up", new=AsyncMock(return_value=False)),
        patch.object(sess_mod.subprocess, "Popen") as popen,
    ):
        assert await sess_mod._ensure_browseros_running() is False
        popen.assert_not_called()


# ── screenshot_page (4.2.3 supervision shots) ──────────────────────────────


def _image_result(data_b64: str, mime: str = "image/jpeg") -> MagicMock:
    block = MagicMock()
    block.text = None
    block.data = data_b64
    block.mimeType = mime
    result = MagicMock()
    result.content = [block]
    result.isError = False
    return result


async def test_screenshot_page_decodes_image_block() -> None:
    import base64

    payload = base64.b64encode(b"jpeg-bytes").decode()
    fake = _seed_session(overrides={"screenshot": lambda n, a: _image_result(payload)})
    data, mime = await sess_mod.screenshot_page(2)
    assert (data, mime) == (b"jpeg-bytes", "image/jpeg")
    fake.session.call_tool.assert_awaited_once_with(
        "screenshot", {"page": 2, "format": "jpeg", "quality": 60}
    )


async def test_screenshot_page_old_dialect_uses_take_screenshot() -> None:
    import base64

    payload = base64.b64encode(b"png-bytes").decode()
    fake = _seed_session(
        overrides={"take_screenshot": lambda n, a: _image_result(payload, "image/png")}
    )
    sess_mod._dialect = "old"
    data, mime = await sess_mod.screenshot_page(1)
    assert (data, mime) == (b"png-bytes", "image/png")
    assert fake.session.call_tool.await_args.args[0] == "take_screenshot"


async def test_screenshot_page_raises_without_image_block() -> None:
    def _text_only(name: str, args: dict[str, Any]) -> MagicMock:
        result = _fake_result("just text, no image")
        result.content[0].data = None
        return result

    _seed_session(overrides={"screenshot": _text_only})
    with pytest.raises(RuntimeError, match="no image block"):
        await sess_mod.screenshot_page(1)


# ── BrowserScreenshotTool (on-demand "send me a photo") ─────────────────────


async def test_browser_screenshot_delivers_via_attachment_sink() -> None:
    import base64

    from jarvis_core.tools import attachment as attach_mod
    from jarvis_core.tools.builtins.browser.screenshot import BrowserScreenshotTool

    payload = base64.b64encode(b"jpeg-bytes").decode()
    _seed_session(overrides={"screenshot": lambda n, a: _image_result(payload)})
    received: list[tuple[bytes, str]] = []

    async def _sink(data: bytes, mime: str) -> bool:
        received.append((data, mime))
        return True

    tool = BrowserScreenshotTool()
    token = attach_mod.set_attachment_sink(_sink)
    try:
        result = await tool.execute(tool.args_schema(), CTX)
    finally:
        attach_mod.reset_attachment_sink(token)
    assert result["delivered"] is True
    assert received == [(b"jpeg-bytes", "image/jpeg")]


async def test_browser_screenshot_reports_when_no_channel() -> None:
    import base64

    from jarvis_core.tools.builtins.browser.screenshot import BrowserScreenshotTool

    payload = base64.b64encode(b"jpeg-bytes").decode()
    _seed_session(overrides={"screenshot": lambda n, a: _image_result(payload)})
    # No sink attached (CLI/TUI): the tool reports non-delivery, doesn't raise.
    tool = BrowserScreenshotTool()
    result = await tool.execute(tool.args_schema(), CTX)
    assert result["delivered"] is False


async def test_browser_screenshot_sensitivity_is_safe() -> None:
    from jarvis_core.tools.builtins.browser.screenshot import BrowserScreenshotTool

    assert BrowserScreenshotTool.sensitivity == "safe"


# ── Pre-extracted AppImage preference (skip per-launch extraction) ─────────


def _make_appimage(tmp_path: Path) -> Path:
    appimage = tmp_path / "BrowserOS.AppImage"
    appimage.write_bytes(b"fake")
    return appimage


def test_resolve_appimage_prefers_fresh_extraction(tmp_path: Path) -> None:
    appimage = _make_appimage(tmp_path)
    apprun = tmp_path / "BrowserOS.extracted" / "squashfs-root" / "AppRun"
    apprun.parent.mkdir(parents=True)
    apprun.write_bytes(b"run")
    os.utime(apprun, (appimage.stat().st_mtime + 10,) * 2)
    assert sess_mod._resolve_appimage(appimage) == str(apprun)


def test_resolve_appimage_ignores_stale_extraction(tmp_path: Path) -> None:
    """An extraction older than the AppImage would run an outdated browser."""
    appimage = _make_appimage(tmp_path)
    apprun = tmp_path / "BrowserOS.extracted" / "squashfs-root" / "AppRun"
    apprun.parent.mkdir(parents=True)
    apprun.write_bytes(b"run")
    os.utime(apprun, (appimage.stat().st_mtime - 10,) * 2)
    assert sess_mod._resolve_appimage(appimage) == str(appimage)


def test_resolve_appimage_no_extraction_falls_back(tmp_path: Path) -> None:
    appimage = _make_appimage(tmp_path)
    assert sess_mod._resolve_appimage(appimage) == str(appimage)


def test_find_bin_env_override_resolves_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    appimage = _make_appimage(tmp_path)
    apprun = tmp_path / "BrowserOS.extracted" / "squashfs-root" / "AppRun"
    apprun.parent.mkdir(parents=True)
    apprun.write_bytes(b"run")
    os.utime(apprun, (appimage.stat().st_mtime + 10,) * 2)
    monkeypatch.setenv("JARVIS_BROWSEROS_BIN", str(appimage))
    assert sess_mod._find_browseros_bin() == str(apprun)


# ── macOS .app bundle resolution (D1 — macOS hub) ─────────────────────────


def _make_bundle(tmp_path: Path) -> Path:
    bundle = tmp_path / "BrowserOS.app"
    executable = bundle / "Contents" / "MacOS" / "BrowserOS"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"fake")
    return bundle


def test_resolve_bundle_returns_inner_executable(tmp_path: Path) -> None:
    bundle = _make_bundle(tmp_path)
    resolved = sess_mod._resolve_bundle(bundle)
    assert resolved == str(bundle / "Contents" / "MacOS" / "BrowserOS")


def test_resolve_bundle_passthrough_for_plain_dir(tmp_path: Path) -> None:
    plain = tmp_path / "BrowserOS"
    plain.mkdir()
    assert sess_mod._resolve_bundle(plain) == str(plain)


def test_find_bin_macos_bundle_in_candidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = _make_bundle(tmp_path)
    monkeypatch.setattr(
        sess_mod, "_BIN_CANDIDATES", (str(bundle),)
    )
    assert sess_mod._find_browseros_bin() == str(
        bundle / "Contents" / "MacOS" / "BrowserOS"
    )


def test_find_bin_env_override_resolves_macos_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = _make_bundle(tmp_path)
    monkeypatch.setenv("JARVIS_BROWSEROS_BIN", str(bundle))
    assert sess_mod._find_browseros_bin() == str(
        bundle / "Contents" / "MacOS" / "BrowserOS"
    )


# ── Dialect detection + old-dialect mapping (BrowserOS API flip-flops) ─────

_OLD_RESPONSES: dict[str, str] = {
    "list_pages": "1. Gmail (tab 999)\n   https://mail.google.com/#inbox",
    "navigate_page": 'Navigated to https://mail.google.com/#inbox\n[321] link "Open me"',
    "take_snapshot": '[321] link "Open me"\n[29] combobox "Search"',
    "click": "clicked element",
    "fill": "filled element",
    "get_page_content": "# Title\n\nBody text.",
}


def _seed_old_session() -> sess_mod._McpBrowser:
    """Seed a fake session that speaks the OLD BrowserOS dialect."""
    fake = _make_fake_session(overrides=dict(_OLD_RESPONSES))
    sess_mod._session = fake
    sess_mod._dialect = "old"
    return fake


def test_detect_dialect_new() -> None:
    names = {"tabs", "navigate", "snapshot", "act", "read"}
    assert sess_mod._detect_dialect(names) == "new"


def test_detect_dialect_old() -> None:
    names = {"list_pages", "navigate_page", "take_snapshot", "click", "fill"}
    assert sess_mod._detect_dialect(names) == "old"


async def test_browser_open_old_dialect_uses_old_tool_names() -> None:
    """Old dialect → browser_open lists/navigates via list_pages/navigate_page."""
    fake = _seed_old_session()
    url = "https://mail.google.com/#inbox"
    out = await BrowserOpenTool().execute(BrowserOpenTool().args_schema(url=url), CTX)
    called = {c.args[0] for c in fake.session.call_tool.await_args_list}
    assert "list_pages" in called
    assert "navigate_page" in called
    assert "navigate" not in called  # new-dialect name must NOT be used
    assert "[321]" in out["snapshot"]  # the inline snapshot came back


async def test_browser_click_old_dialect_converts_ref_and_resnapshots() -> None:
    """Old dialect clicks by integer element id and re-snapshots for KI-25."""
    fake = _seed_old_session()
    sess_mod._current_page = 1
    out = await BrowserClickTool().execute(BrowserClickTool().args_schema(ref="321"), CTX)
    fake.session.call_tool.assert_any_await("click", {"page": 1, "element": 321})
    # old `click` returns no snapshot, so click_ref takes take_snapshot itself.
    called = {c.args[0] for c in fake.session.call_tool.await_args_list}
    assert "take_snapshot" in called
    assert "[29]" in out["snapshot"]


async def test_browser_extract_old_dialect_uses_get_page_content() -> None:
    fake = _seed_old_session()
    sess_mod._current_page = 1
    out = await BrowserExtractTool().execute(BrowserExtractTool().args_schema(), CTX)
    called = {c.args[0] for c in fake.session.call_tool.await_args_list}
    assert "get_page_content" in called
    assert "Body text." in out["content"]


async def test_dead_transport_does_not_replay_action() -> None:
    import anyio

    dead = _seed_session()
    dead.session.call_tool = AsyncMock(side_effect=anyio.ClosedResourceError())
    with patch.object(sess_mod, "_connect", new=AsyncMock()) as connect:
        with pytest.raises(RuntimeError, match="outcome unknown"):
            await sess_mod.call_tool("act", {"page": 1, "kind": "click", "ref": "e1"})
        connect.assert_not_awaited()
    dead.session.call_tool.assert_awaited_once()
    assert sess_mod._session is None
