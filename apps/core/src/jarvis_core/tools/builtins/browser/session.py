"""Playwright browser session — process-level singleton.

One Playwright Chromium instance is shared across all browser tools for the
lifetime of the Jarvis process (or until BrowserCloseTool is called).

The singleton approach works for single-user, single-process Jarvis. The
`get_session` / `close_session` pair is the sole seam if we ever need a keyed
multi-session registry.

`_launch` is intentionally a free function so tests can patch it at the module
level without instantiating a real Playwright browser.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

_MISSING_MSG = (
    "playwright is not installed. "
    "Install with: uv add playwright && uv run playwright install chromium"
)

# ── Internal state ──────────────────────────────────────────────────────


@dataclass
class _BrowserHandles:
    playwright: Any  # playwright.async_api.Playwright
    browser: Any  # playwright.async_api.Browser
    page: Any  # playwright.async_api.Page


_session: _BrowserHandles | None = None
_lock: asyncio.Lock = asyncio.Lock()


# ── Public helpers ──────────────────────────────────────────────────────


async def _launch() -> _BrowserHandles:
    """Start a headless Chromium browser and open a blank page.

    Separated from `get_session` so tests can patch this function directly
    without importing Playwright.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise ImportError(_MISSING_MSG) from exc

    pw = await async_playwright().start()
    browser = await pw.chromium.launch(headless=True)
    page = await browser.new_page()
    return _BrowserHandles(playwright=pw, browser=browser, page=page)


async def get_session() -> _BrowserHandles:
    """Return the active browser session, creating one if none exists."""
    global _session
    async with _lock:
        if _session is None:
            _session = await _launch()
        return _session


async def close_session() -> bool:
    """Shut down the active session.

    Returns True if a session was open and has been closed, False if nothing
    was running.
    """
    global _session
    async with _lock:
        if _session is None:
            return False
        try:
            await _session.browser.close()
        finally:
            try:
                await _session.playwright.stop()
            finally:
                _session = None
    return True


def is_session_active() -> bool:
    """Return True if a browser session is currently open."""
    return _session is not None
