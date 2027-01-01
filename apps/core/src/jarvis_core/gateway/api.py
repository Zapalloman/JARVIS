"""Gateway HTTP/WS endpoints: POST /v1/pair and WS /v1/chat (Phase 4.1).

WS /v1/chat protocol (JSON messages):

  client → server
    {"type": "chat", "text": "...", "session_id": "..."|null,
     "language": "es"|"en"|null,   # owner-pinned reply language (4.2.2)
     "mood": true|false}           # opt in to the mood/state events below
    {"type": "confirm_response", "id": "...", "approved": true|false}

  server → client
    {"type": "session", "session_id": "..."}        # turn accepted, routed
    {"type": "token", "text": "..."}                # streaming response chunk
    {"type": "tool_call", "tool": "..."}            # a tool started executing
    {"type": "done", "session_id", "provider", "model"}
    {"type": "attachment", "kind": "image", "path": "/v1/media/..."}
        # post-turn browser screenshot (4.2.3); client appends its own ?token=
    {"type": "confirm_request", "id", "tool", "sensitivity", "args"}
    {"type": "error", "code": "...", "message": "..."}

  server → client, only when the chat message set "mood": true
    {"type": "state", "state": "thinking"|"working"|"confirm"|"idle"}
        # what Jarvis is doing; decided by the server, never by the model
    {"type": "mood", "emotion", "valence", "arousal", "intensity",
     "source": "model"|"rules"}
        # hidden emotional profile of the reply (jarvis_core.mood): sent before
        # the first token, again if it changes (tool turns learn the model's
        # mood only after the ack). Drives UI animation only; never shown.

Turns are sequential per connection: a new "chat" is read only after the
previous turn finished. Confirmations fail closed on timeout or disconnect.

Consent memory (3a follow-up): the first approved confirm_request for a
`confirm` tool is remembered for the rest of the connection — no further
prompts for that tool on this socket. `dangerous` tools re-prompt every call.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect

from jarvis_core.config import get_settings
from jarvis_core.mood import Mood, fallback_mood
from jarvis_core.orchestrator import Orchestrator
from jarvis_core.router.router import ConsentRequiredError, RouterError
from jarvis_core.tools.activity import reset_activity_notifier, set_activity_notifier
from jarvis_core.tools.attachment import reset_attachment_sink, set_attachment_sink
from jarvis_core.tools.base import Tool, ToolContext
from jarvis_core.tools.session_consent import SessionConsentCache

from .auth import require_device
from .confirm import reset_confirmer, set_confirmer
from .devices import Device, DeviceStore, PairingCodes

log = logging.getLogger(__name__)

router = APIRouter(tags=["gateway"])


# ── pairing ────────────────────────────────────────────────────────────


class PairRequest(BaseModel):
    code: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=64)
    capabilities: list[str] = Field(default_factory=list)


class PairResponse(BaseModel):
    device_id: str
    token: str


@router.post("/v1/pair", response_model=PairResponse, status_code=201)
async def pair(req: PairRequest, request: Request) -> PairResponse:
    """Exchange a live pairing code (from `jarvis pair` on the Hub) for a token."""
    codes: PairingCodes = request.app.state.pairing_codes
    store: DeviceStore = request.app.state.device_store
    if not codes.redeem(req.code):
        raise HTTPException(
            status_code=403,
            detail="Invalid or expired pairing code. Run `jarvis pair` on the Hub.",
        )
    device, token = store.create(req.name, req.capabilities)
    return PairResponse(device_id=device.device_id, token=token)


# ── chat over WebSocket ────────────────────────────────────────────────


@router.websocket("/v1/chat")
async def chat_ws(
    websocket: WebSocket,
    device: Annotated[Device, Depends(require_device)],
) -> None:
    """Authenticated conversation stream with the Hub orchestrator.

    ``require_device`` rejects unauthenticated sockets with close 1008
    *before* accept, so nothing leaks.
    """
    await websocket.accept()
    orch: Orchestrator | None = getattr(websocket.app.state, "orchestrator", None)
    if orch is None:
        await websocket.send_json(
            {
                "type": "error",
                "code": "orchestrator_unavailable",
                "message": "Server mode has no orchestrator (missing key/config?).",
            }
        )
        await websocket.close(code=1011)
        return

    settings = get_settings()
    # Same remembered one-time cloud-routing consent the CLI honours.
    from jarvis_core.consent import is_personal_cloud_consented

    consent_granted = settings.consent_personal_cloud or is_personal_cloud_consented(
        settings.consent_state_path
    )

    log.info("chat WS open: device %s (%s)", device.name, device.device_id)
    session_id: str | None = None
    # One consent cache per connection: the first "yes" for a `confirm` tool
    # holds until this socket closes (dangerous tools still re-prompt).
    consent_cache = SessionConsentCache()
    try:
        while True:
            msg = await _receive_json(websocket)
            if msg is None:
                continue
            if msg.get("type") != "chat":
                await _send_error(websocket, "bad_message", "Expected {'type': 'chat', ...}.")
                continue
            text = str(msg.get("text") or "").strip()
            if not text:
                await _send_error(websocket, "bad_message", "Empty 'text'.")
                continue
            language = msg.get("language")
            session_id = await _handle_turn(
                websocket,
                orch,
                text=text,
                session_id=msg.get("session_id") or session_id,
                consent_granted=consent_granted,
                confirm_timeout=settings.gateway_confirm_timeout,
                reply_language=language if language in ("es", "en") else None,
                consent_cache=consent_cache,
                mood_events=msg.get("mood") is True,
            )
    except WebSocketDisconnect:
        log.info("chat WS closed: device %s", device.device_id)
    except Exception:
        log.exception("chat WS error (device %s)", device.device_id)
        with contextlib.suppress(Exception):
            await websocket.close(code=1011)


# Strong refs so fire-and-forget tasks aren't garbage-collected mid-flight.
_background_tasks: set[asyncio.Task[None]] = set()


def _spawn_background(coro: Any) -> None:
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def _push_image_attachment(websocket: WebSocket, data: bytes, mime: str) -> None:
    """Cache an image and tell the client where to fetch it (4.2.3).

    Shared by the automatic post-turn shot and the on-demand browser_screenshot
    tool so both deliver images the same way.
    """
    media_id = websocket.app.state.media_cache.put(data, mime)
    await websocket.send_json(
        {"type": "attachment", "kind": "image", "path": f"/v1/media/{media_id}"}
    )


async def _send_browser_screenshot(websocket: WebSocket) -> None:
    """Capture what Jarvis saw in the browser and push it as an attachment.

    Best-effort supervision (4.2.3): any failure is logged and dropped — a
    missing screenshot must never break the conversation. Only runs against
    an already-open BrowserOS session; it will not (re)launch the browser.
    """
    from jarvis_core.tools.builtins.browser import session as browser_session

    if not browser_session.is_session_active():
        return
    try:
        page = await browser_session.get_current_page()
        # screenshot_page waits its own settle so async SPA content has painted.
        data, mime = await browser_session.screenshot_page(page)
        await _push_image_attachment(websocket, data, mime)
    except Exception:
        log.warning("post-turn browser screenshot failed (ignored)", exc_info=True)


async def _receive_json(websocket: WebSocket) -> dict[str, Any] | None:
    raw = await websocket.receive_text()
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError:
        await _send_error(websocket, "bad_message", "Invalid JSON.")
        return None
    if not isinstance(msg, dict):
        await _send_error(websocket, "bad_message", "Expected a JSON object.")
        return None
    return msg


async def _send_error(websocket: WebSocket, code: str, message: str) -> None:
    await websocket.send_json({"type": "error", "code": code, "message": message})


async def _handle_turn(
    websocket: WebSocket,
    orch: Orchestrator,
    *,
    text: str,
    session_id: str | None,
    consent_granted: bool,
    confirm_timeout: float,
    reply_language: str | None = None,
    consent_cache: SessionConsentCache | None = None,
    mood_events: bool = False,
) -> str | None:
    """Run one turn, streaming tokens (and confirm requests) to the client.

    Returns the session id so the connection keeps conversation continuity
    when the client doesn't track it. Never raises for turn-level errors —
    they become "error" events; only transport failures propagate.
    """

    tool_used = False
    confirm_seen = False
    last_state: str | None = None
    last_mood: Mood | None = None

    async def _send_state(state: str) -> None:
        nonlocal last_state
        if mood_events and state != last_state:
            last_state = state
            await websocket.send_json({"type": "state", "state": state})

    async def _send_mood(mood: Mood | None = None, *, error: bool = False) -> None:
        nonlocal last_mood
        if not mood_events:
            return
        current = mood or fallback_mood(error=error, confirm=confirm_seen, tool=tool_used)
        if current != last_mood:
            last_mood = current
            await websocket.send_json(current.to_event())

    async def _ws_confirm(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
        nonlocal confirm_seen
        extras: dict[str, Any] = getattr(ctx, "extras", None) or {}
        confirm_seen = True
        await _send_state("confirm")
        request_id = secrets.token_hex(4)
        await websocket.send_json(
            {
                "type": "confirm_request",
                "id": request_id,
                "tool": tool.name,
                "sensitivity": str(extras.get("confirm_sensitivity", tool.sensitivity)),
                "args": json.loads(args.model_dump_json()),
                "summary": extras.get("confirm_summary"),
            }
        )
        # The turn is the only reader while it runs (turns are sequential per
        # connection), so receiving here is safe. Anything that isn't the
        # matching confirm_response is dropped — the turn owns the socket.
        try:
            while True:
                raw = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=confirm_timeout,
                )
                with contextlib.suppress(json.JSONDecodeError):
                    reply = json.loads(raw)
                    if (
                        isinstance(reply, dict)
                        and reply.get("type") == "confirm_response"
                        and reply.get("id") == request_id
                    ):
                        await _send_state("working")
                        return bool(reply.get("approved"))
        except TimeoutError:
            log.warning("confirmation for tool %r timed out — denied", tool.name)
            await _send_state("working")
            return False

    browser_used = False
    attachment_sent = False

    async def _ws_tool_activity(tool_name: str) -> None:
        # The tool loop runs inside the handle iteration below (same task),
        # so this send never races a token send. Failures are swallowed by
        # notify_tool_activity — activity is observability only.
        nonlocal browser_used, tool_used
        tool_used = True
        if tool_name.startswith("browser_"):
            browser_used = True
        await _send_state("working")
        await websocket.send_json({"type": "tool_call", "tool": tool_name})

    async def _ws_attachment_sink(data: bytes, mime: str) -> bool:
        # On-demand path: browser_screenshot captured an image and wants it in
        # the chat. Same media cache + event as the automatic post-turn shot.
        nonlocal attachment_sent
        await _push_image_attachment(websocket, data, mime)
        attachment_sent = True
        return True

    confirm_token = set_confirmer(
        consent_cache.wrap(_ws_confirm) if consent_cache is not None else _ws_confirm
    )
    activity_token = set_activity_notifier(_ws_tool_activity)
    attachment_token = set_attachment_sink(_ws_attachment_sink)
    try:
        handle = await orch.begin_stream(
            text,
            session_id=session_id,
            consent_granted=consent_granted,
            reply_language=reply_language,
        )
        await websocket.send_json({"type": "session", "session_id": handle.session_id})
        await _send_state("thinking")
        async for chunk in handle:
            # The handle only releases text once the leading mood tag is
            # parsed or ruled out, so handle.mood is final for native streams.
            if mood_events:
                await _send_mood(handle.mood)
            await websocket.send_json({"type": "token", "text": chunk})
        if mood_events:
            await _send_mood(handle.mood)
        await orch.persist_stream(handle)
        await websocket.send_json(
            {
                "type": "done",
                "session_id": handle.session_id,
                "provider": handle.decision.primary.provider_name,
                "model": handle.decision.primary.model,
            }
        )
        await _send_state("idle")
        if browser_used and not attachment_sent:
            # After `done` so the screenshot round-trip never adds turn
            # latency (4.2.3); a WS message is one frame, so this send can't
            # corrupt a later turn's stream even if it lands mid-turn. Skip when
            # browser_screenshot already delivered one on demand this turn.
            _spawn_background(_send_browser_screenshot(websocket))
        return handle.session_id
    except ConsentRequiredError as exc:
        await _send_error(
            websocket,
            "consent_required",
            f"Routing to {exc.decision.primary.provider_name} requires cloud consent "
            "(grant it once from the TUI or set JARVIS_CONSENT_PERSONAL_CLOUD=1).",
        )
        await _send_mood(error=True)
        await _send_state("idle")
        return session_id
    except RouterError as exc:
        await _send_error(websocket, "router_error", str(exc))
        await _send_mood(error=True)
        await _send_state("idle")
        return session_id
    except WebSocketDisconnect:
        raise
    except Exception:
        log.exception("turn failed (gateway)")
        await _send_error(websocket, "internal_error", "Turn failed — see Hub logs.")
        await _send_mood(error=True)
        await _send_state("idle")
        return session_id
    finally:
        reset_attachment_sink(attachment_token)
        reset_activity_notifier(activity_token)
        reset_confirmer(confirm_token)
