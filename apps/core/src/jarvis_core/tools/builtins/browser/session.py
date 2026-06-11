"""Browser session — BrowserOS MCP client (process-level singleton).

Phase "Browser sólido" Paso 3: the browser backend is BrowserOS, an open-source
Chromium fork that exposes a local MCP server with low-level primitives
(`navigate_page`, `take_snapshot`, `click`, `fill`, `get_page_content`, …). Jarvis
talks to it as an MCP client over HTTP. This replaces the previous Playwright +
CDP backend (handoffs 2026-06-02/06): BrowserOS gives an *indexed structured
snapshot* of clickable elements out of the box, so the model clicks an element by
its `[id]` instead of guessing CSS selectors (which cost 10s timeouts per miss).

One MCP connection is shared across all browser tools for the lifetime of the
Jarvis process (or until BrowserCloseTool disconnects). BrowserOS is always the
owner's real, headed browser, so there is no headless/supervised distinction any
more; the `set_supervised` / `is_session_supervised` API is kept as thin shims so
the orchestrator's sticky-modality wiring (KI-27) keeps working unchanged.

Page identity lives in the browser, not the MCP connection: every MCP tool takes
a `page` number (from list_pages). Jarvis hides this from the model by tracking a
single *current page* here; tools default to it, and it is auto-detected from the
active tab when unset (so "read what's already open" works without browser_open).

PREREQUISITE: BrowserOS running with its MCP server enabled
(chrome://browseros/mcp). URL via JARVIS_BROWSEROS_MCP_URL
(default http://127.0.0.1:9000/mcp).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

_log = logging.getLogger(__name__)

_MISSING_MSG = (
    "the 'mcp' package is not installed. Install with: uv sync --extra mcp (in apps/core)"
)

# BrowserOS MCP server endpoint. The port varies per install; read it from
# chrome://browseros/mcp inside BrowserOS and override here if needed.
MCP_URL: str = os.environ.get("JARVIS_BROWSEROS_MCP_URL", "http://127.0.0.1:9000/mcp")

_ACTIVE_PAGE_RE = re.compile(r"Active page:\s*(\d+)")
_PAGE_ID_RE = re.compile(r"^\s*(\d+)\.")
_URL_RE = re.compile(r"https?://\S+")


# ── Internal state ──────────────────────────────────────────────────────


@dataclass
class _McpBrowser:
    """Holds the live MCP connection. `stack` owns the async contexts."""

    stack: AsyncExitStack
    session: Any  # mcp.ClientSession


_session: _McpBrowser | None = None
_lock: asyncio.Lock = asyncio.Lock()
_current_page: int | None = None


# ── Supervised-mode shims (BrowserOS is always the owner's real browser) ──


def set_supervised(enabled: bool) -> None:
    """No-op kept for orchestrator compatibility. BrowserOS is always headed."""
    del enabled


def is_session_supervised() -> bool:
    """True when a session is open — BrowserOS sessions are always supervised."""
    return _session is not None


# ── Connection lifecycle ─────────────────────────────────────────────────


async def _connect() -> _McpBrowser:
    """Open and initialize an MCP connection to the BrowserOS server.

    Separated from `get_session` so tests can patch this without a real server.
    """
    try:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client
    except ImportError as exc:
        raise ImportError(_MISSING_MSG) from exc

    stack = AsyncExitStack()
    try:
        read, write, _ = await stack.enter_async_context(streamablehttp_client(MCP_URL))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
    except Exception:
        await stack.aclose()
        raise
    _log.info("[browser] connected to BrowserOS MCP at %s", MCP_URL)
    return _McpBrowser(stack=stack, session=session)


async def get_session() -> _McpBrowser:
    """Return the active MCP session, connecting if none exists."""
    global _session
    async with _lock:
        if _session is None:
            _session = await _connect()
        return _session


async def close_session() -> bool:
    """Disconnect from BrowserOS. Returns True if a session was open.

    Never closes the owner's browser — only drops our MCP connection.
    """
    global _session, _current_page
    async with _lock:
        if _session is None:
            return False
        try:
            await _session.stack.aclose()
        finally:
            _session = None
            _current_page = None
        _log.info("[browser] disconnected from BrowserOS MCP")
    return True


def is_session_active() -> bool:
    """Return True if an MCP session is currently open."""
    return _session is not None


# ── Tool-call helper ─────────────────────────────────────────────────────


def _flatten(result: Any) -> str:
    """Flatten an MCP CallToolResult's content blocks into one text string."""
    parts: list[str] = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        parts.append(text if text is not None else str(block))
    return "\n".join(parts) if parts else ""


async def call_tool(name: str, arguments: dict[str, Any]) -> str:
    """Call a BrowserOS MCP tool and return its flattened text content.

    Raises RuntimeError if the MCP server reports a tool error (`isError`), so
    callers can surface it as a ToolError. Connects the session if needed.
    """
    sess = await get_session()
    result = await sess.session.call_tool(name, arguments)
    text = _flatten(result)
    if getattr(result, "isError", False):
        raise RuntimeError(text or f"{name} failed")
    return text


# ── Current-page tracking (hides MCP `page` arg from the model) ───────────


def _host(url: str) -> str:
    """Normalized host of a URL for tab matching ('www.' stripped, lowercase)."""
    return urlparse(url).netloc.lower().removeprefix("www.")


async def find_page_for_url(url: str) -> int | None:
    """Return the id of an already-open page on the same host as `url`, if any.

    Parses `list_pages` output ("N. Title (tab X)" lines, URL on the same or the
    following indented line). Returns None on no match or any listing failure —
    callers then fall back to opening a new tab.
    """
    target = _host(url)
    if not target:
        return None
    try:
        text = await call_tool("list_pages", {})
    except Exception:
        return None
    page: int | None = None
    for line in text.splitlines():
        id_match = _PAGE_ID_RE.match(line)
        if id_match:
            page = int(id_match.group(1))
        url_match = _URL_RE.search(line)
        if page is not None and url_match and _host(url_match.group(0)) == target:
            return page
    return None


def set_current_page(page: int | None) -> None:
    global _current_page
    _current_page = page


async def get_current_page() -> int:
    """Return the current page id, auto-detecting the active tab if unset."""
    global _current_page
    if _current_page is not None:
        return _current_page
    text = await call_tool("get_active_page", {})
    match = _ACTIVE_PAGE_RE.search(text)
    if not match:
        raise RuntimeError(f"could not determine active page from: {text[:200]!r}")
    _current_page = int(match.group(1))
    return _current_page
