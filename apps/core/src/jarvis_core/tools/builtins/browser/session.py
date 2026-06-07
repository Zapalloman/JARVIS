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

Phase 3g.3 adds *CDP attach* (fixes KI-23): in supervised mode, first try to
connect over the Chrome DevTools Protocol to a real browser the owner already
started with `--remote-debugging-port=9222`. Attaching to the owner's own Chrome
reuses their live cookies/session and sheds the automation fingerprints
(`navigator.webdriver`, `window.cdc_*`) that Google and banks block. If no CDP
endpoint is reachable, fall back to launching our own persistent Chromium (3g.2
behaviour). A CDP-attached session is never closed on our side — we only
disconnect, leaving the owner's browser running.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_log = logging.getLogger(__name__)

_MISSING_MSG = (
    "playwright is not installed. "
    "Install with: uv add playwright && uv run playwright install chromium"
)

# Persistent profile for supervised sessions (fixes KI-07: no login each time).
_USER_DATA_DIR: Path = Path("data/browser-profile")

# CDP attach (fixes KI-23). The owner starts Chrome once with
# `google-chrome-stable --remote-debugging-port=9222`; Jarvis attaches to it.
_CDP_URL: str = os.environ.get("JARVIS_BROWSER_CDP_URL", "http://localhost:9222")
_CDP_ENABLED: bool = os.environ.get("JARVIS_BROWSER_CDP", "1").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)

# ── Internal state ──────────────────────────────────────────────────────


@dataclass
class _BrowserHandles:
    playwright: Any  # playwright.async_api.Playwright
    browser: Any | None  # Browser (None when using persistent context)
    page: Any  # playwright.async_api.Page
    context: Any = None  # BrowserContext (set only in supervised/persistent mode)
    supervised: bool = False
    cdp: bool = False  # True when attached to the owner's own Chrome over CDP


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


async def _connect_cdp(pw: Any) -> _BrowserHandles | None:
    """Attach to the owner's own Chrome over CDP, or return None if unreachable.

    Reuses the existing browser context (and its first open page) so the live
    cookies/session of the real Chrome are available. Returns None on any
    connection failure so the caller can fall back to launching its own browser.
    """
    try:
        browser = await pw.chromium.connect_over_cdp(_CDP_URL)
    except Exception as exc:  # connection refused, timeout, bad endpoint…
        _log.info(
            "[browser] CDP attach to %s failed (%s); launching own Chromium",
            _CDP_URL,
            exc,
        )
        return None

    context = browser.contexts[0] if browser.contexts else await browser.new_context()
    page = context.pages[0] if context.pages else await context.new_page()
    _log.info("[browser] attached to owner's Chrome over CDP at %s", _CDP_URL)
    return _BrowserHandles(
        playwright=pw,
        browser=browser,
        page=page,
        context=context,
        supervised=True,
        cdp=True,
    )


async def _launch_persistent(pw: Any) -> _BrowserHandles:
    """Launch our own headed Chromium with a persistent profile (3g.2 fallback)."""
    data_dir = _USER_DATA_DIR
    data_dir.mkdir(parents=True, exist_ok=True)
    context = await pw.chromium.launch_persistent_context(
        str(data_dir),
        headless=False,
        viewport=None,
    )
    page = context.pages[0] if context.pages else await context.new_page()
    _log.info("[browser] launched own persistent Chromium (headed)")
    return _BrowserHandles(playwright=pw, browser=None, page=page, context=context, supervised=True)


async def _launch_headless(pw: Any) -> _BrowserHandles:
    """Launch a fresh headless Chromium with an in-memory profile (default mode)."""
    browser = await pw.chromium.launch(headless=True)
    page = await browser.new_page()
    return _BrowserHandles(
        playwright=pw, browser=browser, page=page, context=None, supervised=False
    )


async def _launch() -> _BrowserHandles:
    """Start Chromium and open a page. Mode depends on the `_supervised` flag.

    - Headless (default): fresh browser, in-memory profile, no window.
    - Supervised: attach to the owner's own Chrome over CDP if reachable
      (3g.3, fixes KI-23); otherwise launch our own headed Chromium with a
      persistent user-data dir (3g.2).

    Separated from `get_session` so tests can patch this function directly
    without importing Playwright.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise ImportError(_MISSING_MSG) from exc

    pw = await async_playwright().start()

    if _supervised:
        if _CDP_ENABLED:
            handles = await _connect_cdp(pw)
            if handles is not None:
                return handles
        return await _launch_persistent(pw)

    return await _launch_headless(pw)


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
    was running. Handles headless (browser.close), supervised-persistent
    (context.close) and CDP-attached (disconnect only) modes.

    A CDP-attached session belongs to the owner's own Chrome — we never close
    it, only disconnect via `playwright.stop()`, leaving their browser running.
    """
    global _session
    async with _lock:
        if _session is None:
            return False
        try:
            if _session.cdp:
                # Owner's real Chrome: disconnect only, do not close it.
                _log.info("[browser] disconnecting from owner's Chrome (CDP)")
            elif _session.browser is not None:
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
