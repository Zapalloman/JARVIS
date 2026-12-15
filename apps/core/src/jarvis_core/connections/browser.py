"""Check and guide sign-ins through the BrowserOS browser.

Only URLs and the accessibility snapshot are read, to decide whether the page
is a sign-in screen. Nothing is clicked or typed: the owner signs in.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from urllib.parse import urlparse

from jarvis_core.connections.catalog import get_template
from jarvis_core.connections.store import Connection, Status
from jarvis_core.tools.builtins.browser import session

SETTLE_SECONDS = 3.0
POLL_SECONDS = 3.0
# Text-detected services (WhatsApp's QR, Spotify's button) need a rendered page.
MIN_LOADED_CHARS = 200


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


_open_lock: asyncio.Lock | None = None


async def _open_tab(url: str, *, background: bool) -> int:
    # The new tab is found by diffing the tab list, so two concurrent opens
    # (a check while a sign-in waits) must not interleave.
    global _open_lock
    if _open_lock is None:
        _open_lock = asyncio.Lock()
    async with _open_lock:
        before = {page for page, _ in await session._list_pages_pairs()}
        if await session._ensure_dialect() == "new":
            await session.call_tool("tabs", {"action": "new", "url": url, "background": background})
        else:
            await session.call_tool("new_page", {"url": url, "background": background})
        for _ in range(10):
            created = [p for p, _ in await session._list_pages_pairs() if p not in before]
            if created:
                return created[-1]
            await asyncio.sleep(0.3)
    raise RuntimeError("BrowserOS did not open the tab")


async def _close_tab(page: int) -> None:
    try:
        if await session._ensure_dialect() == "new":
            await session.call_tool("tabs", {"action": "close", "page": page})
        else:
            await session.call_tool("close_page", {"page": page})
    except Exception:  # a tab the owner already closed is fine
        pass


async def _observe(page: int, *, with_text: bool = False) -> tuple[str, str]:
    """URL and accessibility snapshot of a tab, plus its visible text when asked.

    The snapshot lists headings and controls but not paragraph text, so a
    sign-in screen recognised by its wording (WhatsApp's "Escanea el código")
    also needs the page's text.
    """
    url = dict(await session._list_pages_pairs()).get(page, "")
    try:
        text = await session.snapshot_page(page)
    except Exception:
        text = ""
    if with_text and url:
        with contextlib.suppress(Exception):
            text += "\n" + await session.read_page(page)
    return url, text


def _reads_text(connection: Connection) -> bool:
    return bool(get_template(connection.service).signed_out_text)


def classify(connection: Connection, url: str, text: str) -> Status:
    """signed_in only when the page is on the service's own host and not a sign-in screen."""
    template = get_template(connection.service)
    if not url:
        return "unknown"
    if template.is_signed_out(url, text):
        return "signed_out"
    if template.signed_out_text and len(text) < MIN_LOADED_CHARS:
        return "unknown"  # still loading: its sign-in text may not be rendered yet
    home, _ = connection.template_urls
    return "signed_in" if _host(url) == _host(home) else "unknown"


async def check(connection: Connection) -> Status:
    """Open the service's home in a background tab and report the session status."""
    home, _ = connection.template_urls
    page = await _open_tab(home, background=True)
    try:
        status: Status = "unknown"
        for _ in range(2):
            await asyncio.sleep(SETTLE_SECONDS)
            url, text = await _observe(page, with_text=_reads_text(connection))
            status = classify(connection, url, text)
            if status != "unknown":
                break
        return status
    finally:
        await _close_tab(page)


async def guide_sign_in(
    connection: Connection,
    *,
    wait_seconds: float = 300.0,
) -> Status:
    """Open the sign-in page in front and wait until the owner is signed in."""
    _, login = connection.template_urls
    page = await _open_tab(login, background=False)
    deadline = time.monotonic() + wait_seconds
    status: Status = "unknown"
    try:
        while time.monotonic() < deadline:
            await asyncio.sleep(POLL_SECONDS)
            url, text = await _observe(page, with_text=_reads_text(connection))
            if not url:
                return "unknown"  # the owner closed the tab
            status = classify(connection, url, text)
            if status == "signed_in":
                return status
        return "signed_out" if status == "signed_out" else "unknown"
    finally:
        await _close_tab(page)
