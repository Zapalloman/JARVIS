"""Playwright browser session — process-level singleton.

One Playwright Chromium instance is shared across all browser tools for the
lifetime of the Jarvis process (or until BrowserCloseTool is called).

The singleton approach works for single-user, single-process Jarvis. The
`get_session` / `close_session` pair is the sole seam if we ever need a keyed
multi-session registry.

`_launch` is intentionally a free function so tests can patch it at the module
level without instantiating a real Playwright browser.

Phase 3g.2 adds *supervised* mode: headed Chromium with a persistent user-data
directory so the owner's logins survive between Jarvis restarts (fixes KI-07).
Call `set_supervised(True)` before the first `get_session()` in a supervised
turn. If a headless session is already active, close it first so the next
`get_session()` launches supervised.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_MISSING_MSG = (
    "playwright is not installed. "
    "Install with: uv add playwright && uv run playwright install chromium"
)

# Persistent profile for supervised sessions (fixes KI-07: no login each time).
_USER_DATA_DIR: Path = Path("data/browser-profile")

# ── Internal state ──────────────────────────────────────────────────────


@dataclass
class _BrowserHandles:
    playwright: Any  # playwright.async_api.Playwright
    browser: Any | None  # Browser (None when using persistent context)
    page: Any  # playwright.async_api.Page
    context: Any = None  # BrowserContext (set only in supervised/persistent mode)
    supervised: bool = False


_session: _BrowserHandles | None = None
_lock: asyncio.Lock = asyncio.Lock()
_supervised: bool = False  # set via set_supervised() before get_session()


# ── Supervised-mode API ─────────────────────────────────────────────────


def set_supervised(enabled: bool) -> None:
    """Configure the next browser launch as headed with a persistent profile.

    Has no effect on an already-running session — close it first if a mode
    switch is needed.
    """
    global _supervised
    _supervised = enabled


def is_session_supervised() -> bool:
    """Return True if the active session is running in supervised (headed) mode."""
    return _session is not None and _session.supervised


# ── Public helpers ──────────────────────────────────────────────────────


async def _launch() -> _BrowserHandles:
    """Start Chromium and open a page. Mode depends on the `_supervised` flag.

    - Headless (default): fresh browser, in-memory profile, no window.
    - Supervised: headed browser, persistent user-data dir, visible to owner.

    Separated from `get_session` so tests can patch this function directly
    without importing Playwright.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise ImportError(_MISSING_MSG) from exc

    pw = await async_playwright().start()

    if _supervised:
        data_dir = _USER_DATA_DIR
        data_dir.mkdir(parents=True, exist_ok=True)
        context = await pw.chromium.launch_persistent_context(
            str(data_dir),
            headless=False,
            viewport=None,
        )
        page = context.pages[0] if context.pages else await context.new_page()
        return _BrowserHandles(
            playwright=pw, browser=None, page=page, context=context, supervised=True
        )

    browser = await pw.chromium.launch(headless=True)
    page = await browser.new_page()
    return _BrowserHandles(
        playwright=pw, browser=browser, page=page, context=None, supervised=False
    )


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
    was running. Handles both headless (browser.close) and supervised
    (context.close) modes.
    """
    global _session
    async with _lock:
        if _session is None:
            return False
        try:
            if _session.browser is not None:
                await _session.browser.close()
            elif _session.context is not None:
                await _session.context.close()
        finally:
            try:
                await _session.playwright.stop()
            finally:
                _session = None
    return True


def is_session_active() -> bool:
    """Return True if a browser session is currently open."""
    return _session is not None
