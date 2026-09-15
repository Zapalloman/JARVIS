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
from contextvars import ContextVar
from dataclasses import dataclass, field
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
    # Linux — AppImage installs (legacy `~/apps`, and the extraction the repo
    # used before the owner moved to /Applications).
    "~/apps/BrowserOS.AppImage",
    "~/Applications/BrowserOS.AppImage",
    "~/.local/bin/browseros",
    "/opt/BrowserOS/browseros",
    # macOS — .app bundles from the official .dmg.
    "/Applications/BrowserOS.app",
    "~/Applications/BrowserOS.app",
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
# Beat to wait before a screenshot so async SPA content (Gmail's inbox, an
# opened message) has painted — a shot taken the instant a page "loads" catches
# only the static chrome (top bar). BrowserOS exposes no load/idle signal and
# its fullPage capture returns no image, so a fixed settle is the lever we have.
_SHOT_SETTLE_SECONDS: float = float(os.environ.get("JARVIS_BROWSER_SHOT_SETTLE", "1.5"))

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


@dataclass
class PageScope:
    page: int | None = None
    known_pages: dict[int, str] = field(default_factory=dict)
    observation_urls: dict[int, str] | None = None
    expected_popup_url: str = ""


page_scope: ContextVar[PageScope | None] = ContextVar("browser_page_scope", default=None)


def has_current_page() -> bool:
    scope = page_scope.get()
    return scope.page is not None if scope is not None else _current_page is not None


# BrowserOS's MCP tool surface flip-flops between releases — observed THREE times
# (2026-06-08, 06-27, 06-28). Two known dialects:
#   "new": tabs / navigate / snapshot / act / read, element refs are strings "eN".
#   "old": list_pages / navigate_page / take_snapshot / click / fill /
#          get_page_content, element ids are integers N.
# Rather than re-migrate the whole layer each flip, we detect the live dialect
# from the advertised tool list at connect time and map our operations onto it.
# Default to "old" (the dialect live on 2026-06-28) when detection hasn't run.
_dialect: str | None = None
_available_tools: set[str] = set()


def _detect_dialect(tool_names: set[str]) -> str:
    """Pick the BrowserOS MCP dialect from the advertised tool names."""
    if {"navigate", "snapshot", "act"} <= tool_names:
        return "new"
    return "old"


def _active_dialect() -> str:
    return _dialect or "old"


async def _ensure_dialect() -> str:
    """Ensure MCP dialect is detected; connects if needed.

    The first browser operation in a fresh process has _dialect=None and
    _active_dialect() defaults to "old", but the server may speak "new"
    (observed with BrowserOS 0.47.18). Choosing the tool name before
    connecting would then send the wrong name (e.g. list_pages vs tabs).
    This helper forces a connection so _dialect is populated before the
    caller picks a tool name.
    """
    if _dialect is None:
        await get_session()
    return _dialect or "old"


# ── Supervised-mode shims (BrowserOS is always the owner's real browser) ──


def set_supervised(enabled: bool) -> None:
    """No-op kept for orchestrator compatibility. BrowserOS is always headed."""
    del enabled


def is_session_supervised() -> bool:
    """True when a session is open — BrowserOS sessions are always supervised."""
    return _session is not None


# ── Auto-launch ──────────────────────────────────────────────────────────


def _resolve_appimage(path: Path) -> str:
    """Prefer a pre-extracted AppImage over the AppImage itself.

    ``APPIMAGE_EXTRACT_AND_RUN=1`` re-extracts the whole image to /tmp on every
    launch (several seconds of cold-start). ``scripts/extract-browseros.sh``
    extracts it once to ``<name>.extracted/squashfs-root/`` next to the file;
    when that extraction exists and is at least as new as the AppImage (a
    stale one would run an outdated browser after an update), launch its
    ``AppRun`` directly and skip the per-launch extraction entirely.
    """
    if path.suffix != ".AppImage":
        return str(path)
    apprun = path.with_suffix(".extracted") / "squashfs-root" / "AppRun"
    try:
        if apprun.is_file() and apprun.stat().st_mtime >= path.stat().st_mtime:
            return str(apprun)
    except OSError:
        pass
    return str(path)


def _resolve_bundle(path: Path) -> str:
    """Resolve a macOS ``.app`` bundle to its inner executable.

    The official BrowserOS .dmg installs to ``/Applications/BrowserOS.app``;
    the launchable binary lives at ``Contents/MacOS/<Name>``. We exec that
    binary directly (the same way ``open -a`` would) so the MCP server comes
    up on the same process tree and env we control.
    """
    if path.suffix != ".app" or not path.is_dir():
        return str(path)
    candidates = sorted(path.glob("Contents/MacOS/*"))
    if candidates:
        return str(candidates[0])
    return str(path)


def _find_browseros_bin() -> str | None:
    """Locate the BrowserOS executable: env override, PATH, then known paths."""
    env = os.environ.get("JARVIS_BROWSEROS_BIN")
    if env:
        p = Path(env).expanduser()
        if p.is_file():
            return _resolve_appimage(p)
        if p.is_dir() and p.suffix == ".app":
            return _resolve_bundle(p)
        return None
    on_path = shutil.which("browseros")
    if on_path:
        return on_path
    for cand in _BIN_CANDIDATES:
        p = Path(cand).expanduser()
        if p.is_file():
            return _resolve_appimage(p)
        if p.is_dir() and p.suffix == ".app":
            return _resolve_bundle(p)
    return None


def _graphical_env() -> dict[str, str]:
    """Discover the live graphical session's display vars, best-effort.

    Jarvis runs as a ``systemd --user`` service (ADR 0008) that starts at boot,
    before the graphical login, so its environment has **no** ``WAYLAND_DISPLAY``
    / ``DISPLAY`` — and Hyprland does not import them into the systemd manager.
    A child Chromium spawned with that bare env can't open a window, so its MCP
    server (bound to the live browser via CDP) never comes up and the launch
    looks like "MCP never answered". We fix it here rather than coupling the
    whole service's lifecycle to the graphical session: only the GUI child needs
    a display, and it needs the display that exists *right now* at spawn time.

    Returns the subset of display vars that are missing from ``os.environ`` and
    discoverable from ``$XDG_RUNTIME_DIR`` (empty when the process already has a
    display, or when the host is genuinely headless — in which case the launch
    is expected to fail and the caller reports it).
    """
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
        return {}  # already inside a graphical session — inherit as-is
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    found: dict[str, str] = {}
    # Wayland socket: $XDG_RUNTIME_DIR/wayland-N (skip the .lock sidecar).
    with suppress(OSError):
        sockets = sorted(p.name for p in runtime.glob("wayland-*") if not p.name.endswith(".lock"))
        if sockets:
            found["WAYLAND_DISPLAY"] = sockets[0]
    # X / Xwayland socket: /tmp/.X11-unix/XN → DISPLAY=:N (Chromium uses Xwayland
    # unless told --ozone-platform=wayland, so this is usually the critical one).
    with suppress(OSError):
        x_sockets = sorted(Path("/tmp/.X11-unix").glob("X*"))
        if x_sockets:
            found["DISPLAY"] = ":" + x_sockets[0].name[1:]
    # Hyprland instance signature: newest dir under $XDG_RUNTIME_DIR/hypr.
    with suppress(OSError):
        instances = sorted(
            (runtime / "hypr").iterdir(), key=lambda p: p.stat().st_mtime, reverse=True
        )
        if instances:
            found["HYPRLAND_INSTANCE_SIGNATURE"] = instances[0].name
            found.setdefault("XDG_CURRENT_DESKTOP", "Hyprland")
    return found


def _spawn_detached(binary: str) -> None:
    """Launch the browser fully detached from this process (fire-and-forget).

    For ``.AppImage`` binaries we set ``APPIMAGE_EXTRACT_AND_RUN=1`` so they run
    on hosts that ship FUSE3 but not the libfuse2 AppImages need (e.g. Arch).
    Pre-extracted installs (see ``_resolve_appimage``) skip that cost.

    A display is injected via ``_graphical_env`` when this process lacks one (the
    normal case under systemd) so the headed Chromium can actually paint a window
    and bring up its MCP server.

    ``--password-store=basic`` keeps BrowserOS off the system keyring (gnome-
    keyring / KWallet). Jarvis drives the browser headlessly on behalf of a
    remote PWA client, so a "unlock keyring" GUI dialog on the Hub is a hard
    stop no one can answer from a phone — and while it's locked Chromium can't
    decrypt saved cookies, so the Gmail session is lost every launch and the
    user is asked to log in again. With ``basic`` the profile stores its own
    key (this is a dedicated automation profile living under the user's local
    data dir, so file-permission protection is acceptable): no dialog, and the
    session persists across restarts.
    """
    env = os.environ.copy()
    if binary.endswith(".AppImage"):
        env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    display = _graphical_env()
    if display:
        _log.info("[browser] injecting graphical env for launch: %s", sorted(display))
        env.update(display)
    subprocess.Popen(
        [binary, "--password-store=basic"],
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

    if not await _ensure_browseros_running():
        # BrowserOS is down and either auto-launch is off or the freshly-spawned
        # process never brought up its MCP endpoint (e.g. no graphical session to
        # paint into). Fail fast with an actionable message instead of hanging
        # _CONNECT_TIMEOUT_SECONDS on an initialize() that can't complete.
        raise RuntimeError(
            "BrowserOS MCP endpoint is not reachable at "
            f"{MCP_URL}. It may have failed to launch (is a graphical session "
            "active on the Hub?) or its MCP server is disabled "
            "(enable it once at chrome://browseros/mcp)."
        )

    stack = AsyncExitStack()
    try:
        # Bounded so a half-up MCP server (port open but still answering 503/no
        # SSE) can't hang initialize() forever and freeze the whole turn (KI-32).
        async with asyncio.timeout(_CONNECT_TIMEOUT_SECONDS):
            read, write, _ = await stack.enter_async_context(streamablehttp_client(MCP_URL))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            # Detect which tool dialect this BrowserOS build speaks (it changes
            # between releases) so our operations target the right tool names.
            global _dialect, _available_tools
            listed = await session.list_tools()
            _available_tools = {t.name for t in listed.tools}
            _dialect = _detect_dialect(_available_tools)
    except (Exception, asyncio.CancelledError):
        with suppress(Exception):
            await stack.aclose()
        raise
    _log.info("[browser] connected to BrowserOS MCP at %s (dialect=%s)", MCP_URL, _dialect)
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


def _dead_transport_errors() -> tuple[type[BaseException], ...]:
    """Exception types that mean the MCP transport under us is gone."""
    try:
        import anyio
    except ImportError:  # pragma: no cover - anyio ships with mcp
        return (ConnectionError,)
    return (anyio.ClosedResourceError, anyio.BrokenResourceError, ConnectionError)


async def _drop_session(dead: _McpBrowser) -> None:
    """Forget a session whose transport died so the next call reconnects.

    Identity-guarded: a concurrent caller may have already dropped it and
    reconnected, and we must not clobber the fresh session.
    """
    global _session, _current_page
    async with _lock:
        if _session is not dead:
            return
        with suppress(Exception):
            # Bounded: closing a transport whose server vanished can hang.
            async with asyncio.timeout(2):
                await dead.stack.aclose()
        _session = None
        _current_page = None
        _log.info("[browser] dropped dead BrowserOS MCP session")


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
    import html

    excerpt = html.escape(text[:_SNAPSHOT_MAX_CHARS], quote=False)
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


async def _call_raw(name: str, arguments: dict[str, Any]) -> Any:
    """Reconnect reads once; never replay actions with an unknown outcome."""
    read_only = name in {
        "snapshot",
        "take_snapshot",
        "read",
        "get_page_content",
        "list_pages",
        "screenshot",
        "take_screenshot",
    } or (name == "tabs" and arguments.get("action") == "list")
    sess = await get_session()
    try:
        return await asyncio.wait_for(
            sess.session.call_tool(name, arguments), _CALL_TIMEOUT_SECONDS
        )
    except TimeoutError as exc:
        if not read_only:
            raise RuntimeError(
                "Browser action outcome unknown after timeout; refresh and verify before retrying"
            ) from exc
        raise RuntimeError(
            f"browser tool {name!r} timed out after {_CALL_TIMEOUT_SECONDS:.0f}s "
            "(BrowserOS did not respond)"
        ) from exc
    except _dead_transport_errors() as exc:
        _log.warning(
            "[browser] MCP transport dead (%s); dropping connection for %r",
            type(exc).__name__,
            name,
        )
        await _drop_session(sess)
        # A lost response does not prove the action was never applied. Replaying
        # a click/send/fill can duplicate an external effect. Only reads retry.
        if not read_only:
            raise RuntimeError(
                "Browser action outcome unknown after connection loss; "
                "refresh and verify before retrying"
            ) from exc
        sess = await get_session()
        try:
            return await asyncio.wait_for(
                sess.session.call_tool(name, arguments), _CALL_TIMEOUT_SECONDS
            )
        except TimeoutError as retry_exc:
            raise RuntimeError(
                f"browser tool {name!r} timed out after {_CALL_TIMEOUT_SECONDS:.0f}s "
                "(BrowserOS did not respond)"
            ) from retry_exc
        except _dead_transport_errors() as retry_exc:
            raise RuntimeError(
                "browser connection lost: BrowserOS died and the reconnected session failed too"
            ) from retry_exc


async def call_tool(name: str, arguments: dict[str, Any]) -> str:
    """Call a BrowserOS MCP tool and return its flattened text content.

    Raises RuntimeError if the MCP server reports a tool error (`isError`), so
    callers can surface it as a ToolError. Connects the session if needed.
    """
    result = await _call_raw(name, arguments)
    text = _flatten(result)
    if getattr(result, "isError", False):
        raise RuntimeError(text or f"{name} failed")
    return text


# ── Dialect-aware operations (the rest of the layer calls these, not call_tool) ──

# Old-dialect `list_pages` prints `N. Title (tab X)` then the URL on the next
# (indented) line; the new dialect prints `[N] URL (Title)` on one line.
_OLD_PAGE_ID_RE = re.compile(r"^\s*(\d+)\.\s")


def _ref_to_int(ref: str) -> int:
    """Old dialect clicks/fills by integer element id; new uses 'eN' strings.

    The snapshot the model sees shows `[132]` (old) or `[ref=e132]` (new); either
    way we extract the digits so browser_click(ref="132"|"e132") both work.
    """
    digits = ref.removeprefix("e")
    if not digits.isdigit():
        raise ValueError("invalid element ref")
    if not digits:
        raise ValueError(f"no numeric element id in ref {ref!r}")
    return int(digits)


async def _list_pages_text() -> str:
    dialect = await _ensure_dialect()
    if dialect == "new":
        return await call_tool("tabs", {"action": "list"})
    return await call_tool("list_pages", {})


async def _list_pages_pairs() -> list[tuple[int, str]]:
    """Return (page_id, url) for every open tab, normalizing both dialects."""
    text = await _list_pages_text()
    pairs: list[tuple[int, str]] = []
    if _active_dialect() == "new":
        for line in text.splitlines():
            id_match = _PAGE_ID_RE.match(line)
            url_match = _URL_RE.search(line)
            if id_match and url_match:
                pairs.append((int(id_match.group(1)), url_match.group(0)))
    else:
        current: int | None = None
        for line in text.splitlines():
            id_match = _OLD_PAGE_ID_RE.match(line)
            if id_match:
                current = int(id_match.group(1))
            url_match = _URL_RE.search(line)
            if current is not None and url_match:
                pairs.append((current, url_match.group(0)))
                current = None
    return pairs


async def nav_page(page: int, url: str) -> str:
    """Navigate a page to a URL. The result auto-includes a fresh snapshot."""
    dialect = await _ensure_dialect()
    tool = "navigate" if dialect == "new" else "navigate_page"
    return await call_tool(tool, {"page": page, "action": "url", "url": url})


async def open_new_tab(url: str) -> None:
    """Open a new tab at `url`, brought to the front so the owner sees it."""
    dialect = await _ensure_dialect()
    if dialect == "new":
        await call_tool("tabs", {"action": "new", "url": url, "background": False})
    else:
        await call_tool("new_page", {"url": url, "background": False})


async def snapshot_page(page: int) -> str:
    """Take an accessibility snapshot of a page (elements tagged with refs)."""
    dialect = await _ensure_dialect()
    tool = "snapshot" if dialect == "new" else "take_snapshot"
    return await call_tool(tool, {"page": page})


async def click_ref(page: int, ref: str) -> str:
    """Click an element by its snapshot ref; return a fresh page snapshot.

    New dialect's `act` auto-includes the resulting snapshot; old dialect's
    `click` does not, so we re-snapshot to keep browser_click's inline-snapshot
    behaviour (KI-25) uniform across dialects.

    A click can open a NEW tab (Gmail opens message rows in a new tab in some
    configurations). If a previously-unseen page appears, adopt it as the current
    page and return ITS snapshot — otherwise the model keeps operating the stale
    page it clicked from (observed 2026-08-28: it extracted the inbox, then
    re-opened ``#inbox`` explicitly instead of reading the opened mail).
    """
    dialect = await _ensure_dialect()
    try:
        scope = page_scope.get()
        before = (
            set(scope.known_pages)
            if scope is not None and scope.known_pages
            else {pid for pid, _ in await _list_pages_pairs()}
        )
    except Exception:
        before = set()
    if dialect == "new":
        result = await call_tool("act", {"page": page, "kind": "click", "ref": ref})
    else:
        await call_tool("click", {"page": page, "element": _ref_to_int(ref)})
        result = await snapshot_page(page)

    try:
        after_pairs = await _list_pages_pairs()
        after = {pid for pid, _ in after_pairs}
        scope = page_scope.get()
        if scope is not None:
            scope.observation_urls = dict(after_pairs)
    except Exception:
        return result
    # Guard on a non-empty `before`: if the pre-listing failed, "after - before"
    # would be every page and we'd falsely adopt an existing tab.
    newcomers = after - before if before else set()
    scope = page_scope.get()
    if scope is not None:
        newcomers = {
            pid
            for pid in newcomers
            if scope.expected_popup_url
            and dict(after_pairs)[pid].rstrip("/") == scope.expected_popup_url.rstrip("/")
        }
    if len(newcomers) == 1 or (newcomers and scope is None):
        new_page = max(newcomers)
        _log.info("[browser] click opened new tab %d — adopting as current page", new_page)
        set_current_page(new_page)
        return await snapshot_page(new_page)
    return result


async def fill_ref(page: int, ref: str, value: str) -> str:
    """Type `value` into an element by its snapshot ref; return a fresh snapshot."""
    dialect = await _ensure_dialect()
    if dialect == "new":
        return await call_tool("act", {"page": page, "kind": "fill", "ref": ref, "value": value})
    await call_tool("fill", {"page": page, "element": _ref_to_int(ref), "text": value})
    return await snapshot_page(page)


async def screenshot_page(page: int, *, settle: bool = True) -> tuple[bytes, str]:
    """Capture a screenshot of a page; returns ``(image_bytes, mime_type)``.

    JPEG at moderate quality — these shots travel to the owner's phone over
    the tailnet (4.2.3 supervision), so size beats fidelity. Unlike the other
    operations this needs the raw MCP image block (base64 ``data``), which
    ``call_tool``'s text flattening would drop.

    Waits ``_SHOT_SETTLE_SECONDS`` first so async page content has painted; set
    ``settle=False`` to capture immediately (the caller already waited).
    """
    import base64

    if settle and _SHOT_SETTLE_SECONDS > 0:
        await asyncio.sleep(_SHOT_SETTLE_SECONDS)
    dialect = await _ensure_dialect()
    tool = "screenshot" if dialect == "new" else "take_screenshot"
    args = {"page": page, "format": "jpeg", "quality": 60}
    result = await _call_raw(tool, args)
    if getattr(result, "isError", False):
        raise RuntimeError(_flatten(result) or f"{tool} failed")
    for block in getattr(result, "content", []) or []:
        data = getattr(block, "data", None)
        if data:
            return base64.b64decode(data), getattr(block, "mimeType", None) or "image/jpeg"
    raise RuntimeError(f"{tool} returned no image block")


async def read_page(page: int, selector: str | None = None) -> str:
    """Read a page's content as text/markdown."""
    dialect = await _ensure_dialect()
    if dialect == "new":
        args: dict[str, Any] = {"page": page, "format": "markdown"}
        if selector:
            args["selector"] = selector
        return await call_tool("read", args)
    args = {"page": page}
    if selector:
        args["selector"] = selector
    return await call_tool("get_page_content", args)


# ── Current-page tracking (hides MCP `page` arg from the model) ───────────


def _host(url: str) -> str:
    """Normalized host of a URL for tab matching ('www.' stripped, lowercase)."""
    return urlparse(url).netloc.lower().removeprefix("www.")


async def find_page_for_url(url: str) -> int | None:
    """Return the id of an already-open page on the same host as `url`, if any.

    Returns None on no match or any listing failure — callers then fall back to
    opening a new tab.
    """
    scope = page_scope.get()
    if scope is not None:
        return scope.page  # never adopt another conversation's or the owner's tab
    target = _host(url)
    if not target:
        return None
    try:
        pairs = await _list_pages_pairs()
    except Exception:
        return None
    for page_id, page_url in pairs:
        if _host(page_url) == target:
            return page_id
    return None


def set_current_page(page: int | None) -> None:
    scope = page_scope.get()
    if scope is not None:
        scope.page = page
        return
    global _current_page
    _current_page = page


async def get_current_page() -> int:
    """Return the current page id, defaulting to the first open tab if unset.

    BrowserOS does not flag an "active" tab in its list, so when we have not
    adopted a page yet we take the first one it lists (best effort for "read
    what's already open"). Callers that open a page set the current page.
    """
    scope = page_scope.get()
    if scope is not None:
        if scope.page is None:
            raise RuntimeError("No tab belongs to this conversation; call browser_open first")
        return scope.page
    global _current_page
    if _current_page is not None:
        return _current_page
    pairs = await _list_pages_pairs()
    if pairs:
        _current_page = pairs[0][0]
        return _current_page
    raise RuntimeError("could not determine a page from the open tab list")
