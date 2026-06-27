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
import shutil
import subprocess
from contextlib import AsyncExitStack, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_log = logging.getLogger(__name__)

_MISSING_MSG = (
    "the 'mcp' package is not installed. Install with: uv sync --extra mcp (in apps/core)"
)

# BrowserOS MCP server endpoint. The port varies per install; read it from
# chrome://browseros/mcp inside BrowserOS and override here if needed.
MCP_URL: str = os.environ.get("JARVIS_BROWSEROS_MCP_URL", "http://127.0.0.1:9000/mcp")

# Auto-launch: if BrowserOS is not running when a tool needs it, Jarvis starts it
# itself (the owner wants zero manual setup). Disable with
# JARVIS_BROWSEROS_AUTOLAUNCH=0. Binary via JARVIS_BROWSEROS_BIN, else autodetect.
_AUTOLAUNCH: bool = os.environ.get("JARVIS_BROWSEROS_AUTOLAUNCH", "1").lower() not in (
    "0",
    "false",
    "no",
)
_BIN_CANDIDATES: tuple[str, ...] = (
    "~/apps/BrowserOS.AppImage",
    "~/Applications/BrowserOS.AppImage",
    "~/.local/bin/browseros",
    "/opt/BrowserOS/browseros",
)
# BrowserOS + its MCP server take a few seconds to come up after a cold launch.
_LAUNCH_WAIT_SECONDS: float = 30.0
_LAUNCH_POLL_INTERVAL: float = 0.5

# Hard ceiling on a single MCP tool call. Without it a stalled BrowserOS request
# (e.g. take_snapshot on a heavy Gmail tab whose reply never arrives) blocks the
# await forever, which freezes the whole tool-loop → orchestrator → voice loop
# and Jarvis goes mute even to new speech (KI-32). On timeout we raise so the
# tool-loop gets an error result, lets the model reply, and the turn completes.
_CALL_TIMEOUT_SECONDS: float = float(os.environ.get("JARVIS_BROWSEROS_CALL_TIMEOUT", "45"))
# Ceiling on opening + initializing the MCP connection (separate from per-call).
_CONNECT_TIMEOUT_SECONDS: float = float(os.environ.get("JARVIS_BROWSEROS_CONNECT_TIMEOUT", "20"))

# `tabs` (action=list) prints one page per line: `[3] https://mail.google.com/… (Title)`.
_PAGE_ID_RE = re.compile(r"^\s*\[(\d+)\]")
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


# ── Auto-launch ──────────────────────────────────────────────────────────


def _find_browseros_bin() -> str | None:
    """Locate the BrowserOS executable: env override, PATH, then known paths."""
    env = os.environ.get("JARVIS_BROWSEROS_BIN")
    if env:
        return env if Path(env).expanduser().is_file() else None
    on_path = shutil.which("browseros")
    if on_path:
        return on_path
    for cand in _BIN_CANDIDATES:
        p = Path(cand).expanduser()
        if p.is_file():
            return str(p)
    return None


def _spawn_detached(binary: str) -> None:
    """Launch the browser fully detached from this process (fire-and-forget).

    For ``.AppImage`` binaries we set ``APPIMAGE_EXTRACT_AND_RUN=1`` so they run
    on hosts that ship FUSE3 but not the libfuse2 AppImages need (e.g. Arch).
    """
    env = os.environ.copy()
    if binary.endswith(".AppImage"):
        env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    subprocess.Popen(
        [binary],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        env=env,
    )


async def _mcp_endpoint_up(probe_timeout: float = 2.0) -> bool:
    """True when the BrowserOS MCP server is actually *ready to serve*.

    A bare TCP probe is not enough: right after launch BrowserOS opens the port
    but its MCP server still answers HTTP **503 Service Unavailable** for a few
    seconds while it initializes. Connecting in that window makes the MCP client
    hang forever waiting on a response that never comes (KI-32). So we do a real
    HTTP request and treat 503 (and connection errors) as *not ready*; any other
    status means the server is serving.
    """
    try:
        import httpx
    except ImportError:
        # No httpx → fall back to the TCP probe (best effort).
        parsed = urlparse(MCP_URL)
        host, port = parsed.hostname or "127.0.0.1", parsed.port or 80
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), probe_timeout)
        except (OSError, TimeoutError):
            return False
        writer.close()
        with suppress(OSError):
            await writer.wait_closed()
        return True

    try:
        async with httpx.AsyncClient(timeout=probe_timeout) as client:
            resp = await client.get(MCP_URL)
    except (httpx.HTTPError, OSError):
        return False
    return resp.status_code != 503


async def _ensure_browseros_running() -> bool:
    """Make BrowserOS reachable, launching it if needed. True when the endpoint is up.

    No-op when already up or auto-launch is disabled. On a cold start, spawns the
    BrowserOS binary detached and polls the MCP endpoint until it answers or
    ``_LAUNCH_WAIT_SECONDS`` elapses. Returns False (rather than raising) so the
    caller's connect attempt produces the normal, actionable error.
    """
    if await _mcp_endpoint_up():
        return True
    if not _AUTOLAUNCH:
        return False
    binary = _find_browseros_bin()
    if binary is None:
        _log.warning(
            "[browser] BrowserOS is not running and no binary was found to launch "
            "it; set JARVIS_BROWSEROS_BIN or open BrowserOS manually"
        )
        return False
    _log.info("[browser] BrowserOS not running — launching %s", binary)
    try:
        await asyncio.to_thread(_spawn_detached, binary)
    except OSError:
        _log.exception("[browser] failed to launch BrowserOS")
        return False
    waited = 0.0
    while waited < _LAUNCH_WAIT_SECONDS:
        await asyncio.sleep(_LAUNCH_POLL_INTERVAL)
        waited += _LAUNCH_POLL_INTERVAL
        if await _mcp_endpoint_up():
            _log.info("[browser] BrowserOS MCP endpoint is up (%.1fs)", waited)
            return True
    _log.warning(
        "[browser] BrowserOS launched but its MCP endpoint never answered; "
        "enable it once at chrome://browseros/mcp"
    )
    return False


# ── Connection lifecycle ─────────────────────────────────────────────────


async def _connect() -> _McpBrowser:
    """Open and initialize an MCP connection to the BrowserOS server.

    Separated from `get_session` so tests can patch this without a real server.
    Auto-launches BrowserOS first when it is not already running.
    """
    try:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client
    except ImportError as exc:
        raise ImportError(_MISSING_MSG) from exc

    await _ensure_browseros_running()

    stack = AsyncExitStack()
    try:
        # Bounded so a half-up MCP server (port open but still answering 503/no
        # SSE) can't hang initialize() forever and freeze the whole turn (KI-32).
        async with asyncio.timeout(_CONNECT_TIMEOUT_SECONDS):
            read, write, _ = await stack.enter_async_context(streamablehttp_client(MCP_URL))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
    except (Exception, asyncio.CancelledError):
        with suppress(Exception):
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


# ── Page-view formatting ─────────────────────────────────────────────────

# A page view (accessibility snapshot) can be large (a Gmail inbox is tens of
# thousands of chars); cap what we feed back to the model. `navigate`/`act`
# auto-include a fresh snapshot in their result, so browser_open/click reuse
# this to hand the model an actionable view without a separate snapshot round
# (KI-25). The most useful elements are at the head, so we keep the head.
_SNAPSHOT_MAX_CHARS = 16_000


def format_page_view(text: str) -> dict[str, Any]:
    """Wrap a raw page view (snapshot/diff text) for return to the model.

    Caps the text and wraps it in <untrusted> (ADR 0011): page content is
    adversarial input that must not be treated as instructions. Shared by
    browser_open/browser_click/browser_snapshot so a navigation, a click and an
    explicit snapshot all hand back the page the same way.
    """
    truncated = len(text) > _SNAPSHOT_MAX_CHARS
    excerpt = text[:_SNAPSHOT_MAX_CHARS]
    return {
        "snapshot": f"<untrusted>\n{excerpt}\n</untrusted>",
        "chars": len(excerpt),
        "raw_chars": len(text),
        "truncated": truncated,
    }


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
    try:
        result = await asyncio.wait_for(
            sess.session.call_tool(name, arguments), _CALL_TIMEOUT_SECONDS
        )
    except TimeoutError as exc:
        raise RuntimeError(
            f"browser tool {name!r} timed out after {_CALL_TIMEOUT_SECONDS:.0f}s "
            "(BrowserOS did not respond)"
        ) from exc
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

    Parses `tabs` (action=list) output — one `[id] url (title)` line per page.
    Returns None on no match or any listing failure — callers then fall back to
    opening a new tab.
    """
    target = _host(url)
    if not target:
        return None
    try:
        text = await call_tool("tabs", {"action": "list"})
    except Exception:
        return None
    for line in text.splitlines():
        id_match = _PAGE_ID_RE.match(line)
        url_match = _URL_RE.search(line)
        if id_match and url_match and _host(url_match.group(0)) == target:
            return int(id_match.group(1))
    return None


def set_current_page(page: int | None) -> None:
    global _current_page
    _current_page = page


async def get_current_page() -> int:
    """Return the current page id, defaulting to the first open tab if unset.

    BrowserOS `tabs` does not flag an "active" tab, so when we have not adopted a
    page yet we take the first one it lists (best effort for "read what's already
    open"). Callers that open a page set the current page explicitly.
    """
    global _current_page
    if _current_page is not None:
        return _current_page
    text = await call_tool("tabs", {"action": "list"})
    for line in text.splitlines():
        match = _PAGE_ID_RE.match(line)
        if match:
            _current_page = int(match.group(1))
            return _current_page
    raise RuntimeError(f"could not determine a page from tabs list: {text[:200]!r}")
