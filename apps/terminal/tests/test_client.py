from __future__ import annotations

import asyncio
import json
import socket
from typing import Any

import pytest
from websockets.asyncio.server import ServerConnection, serve
from websockets.datastructures import Headers
from websockets.http11 import Response

from jarvis_terminal.client import AuthRejected, CoreClient
from jarvis_terminal.events import (
    Attachment,
    ConfirmRequest,
    Done,
    ErrorEvent,
    Event,
    MoodEvent,
    Session,
    StateEvent,
    Token,
    ToolCall,
)


def _forbidden(status: int) -> Response:
    return Response(status, "Forbidden", Headers(), b"forbidden")


async def test_url_never_contains_token_and_maps_scheme() -> None:
    client = CoreClient("https://hub.example:8765/", "jrv_secret")
    assert client.url == "wss://hub.example:8765/v1/chat"
    assert "jrv_secret" not in client.url
    client = CoreClient("http://127.0.0.1:8765", "jrv_secret")
    assert client.url == "ws://127.0.0.1:8765/v1/chat"
    assert "jrv_secret" not in client.url


@pytest.mark.parametrize("status", [401, 403])
async def test_handshake_rejection_raises_auth_rejected(status: int) -> None:
    def process_request(connection: ServerConnection, request: Any) -> Response | None:
        return _forbidden(status)

    async with serve(
        process_request=process_request,
        handler=_noop_handler,
        host="127.0.0.1",
        port=0,
    ) as server:
        port = server.sockets[0].getsockname()[1]
        client = CoreClient(f"http://127.0.0.1:{port}", "bad-token")
        with pytest.raises(AuthRejected):
            await client.connect()
        assert "bad-token" not in client.url
        await client.close()


async def _noop_handler(websocket: ServerConnection) -> None:
    await websocket.close()


async def test_protocol_stream_confirm_and_exact_payloads() -> None:
    received: list[dict[str, Any]] = []
    seen_auth: list[str | None] = []
    seen_path: list[str] = []

    async def handler(websocket: ServerConnection) -> None:
        seen_auth.append(websocket.request.headers.get("Authorization"))
        seen_path.append(websocket.request.path)
        chat = json.loads(await websocket.recv())
        received.append(chat)
        frames: list[dict[str, Any]] = [
            {"type": "session", "session_id": "s-1"},
            {"type": "state", "state": "thinking"},
            {
                "type": "mood",
                "emotion": "calm",
                "valence": 0.4,
                "arousal": 0.1,
                "intensity": 0.5,
                "source": "model",
            },
            {"type": "token", "text": "Hola "},
            {"type": "tool_call", "tool": "search"},
            {"type": "token", "text": "mundo"},
            {
                "type": "confirm_request",
                "id": "c-1",
                "tool": "run_shell",
                "sensitivity": "dangerous",
                "args": {"cmd": "ls"},
            },
        ]
        for frame in frames:
            await websocket.send(json.dumps(frame))
        confirm = json.loads(await websocket.recv())
        received.append(confirm)
        for frame in (
            {"type": "attachment", "kind": "image", "path": "/v1/media/1"},
            {"type": "error", "code": "warn", "message": "cuidado"},
            {"type": "done", "session_id": "s-1", "provider": "p", "model": "m"},
            {"type": "state", "state": "idle"},
        ):
            await websocket.send(json.dumps(frame))
        await websocket.close()

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = CoreClient(f"http://127.0.0.1:{port}", "jrv_secret")
        await client.connect()
        await client.send_chat("hola", session_id="s-1", language="es")
        events: list[Event] = []
        async for event in client.events():
            events.append(event)
            if isinstance(event, ConfirmRequest):
                await client.confirm(event.id, True)
        await client.close()

    assert seen_auth == ["Bearer jrv_secret"]
    assert seen_path == ["/v1/chat"]
    assert received[0] == {
        "type": "chat",
        "text": "hola",
        "session_id": "s-1",
        "language": "es",
        "mood": True,
    }
    assert received[1] == {
        "type": "confirm_response",
        "id": "c-1",
        "approved": True,
    }
    assert events == [
        Session("s-1"),
        StateEvent("thinking"),
        MoodEvent("calm", 0.4, 0.1, 0.5, "model"),
        Token("Hola "),
        ToolCall("search"),
        Token("mundo"),
        ConfirmRequest("c-1", "run_shell", "dangerous", {"cmd": "ls"}),
        Attachment("image", "/v1/media/1"),
        ErrorEvent("warn", "cuidado"),
        Done("s-1", "p", "m"),
        StateEvent("idle"),
    ]


async def test_close_code_1008_raises_auth_rejected() -> None:
    async def handler(websocket: ServerConnection) -> None:
        await websocket.close(1008, "policy violation")

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = CoreClient(f"http://127.0.0.1:{port}", "jrv_bad")
        await client.connect()
        with pytest.raises(AuthRejected):
            async for _ in client.events():
                pass
        await client.close()


async def test_connection_failure_is_os_error() -> None:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    client = CoreClient(f"http://127.0.0.1:{port}", "jrv_secret")
    with pytest.raises(OSError, match=r"."):
        await client.connect()


async def test_connect_disables_proxy_and_keeps_token_in_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import jarvis_terminal.client as client_module

    captured: dict[str, Any] = {}

    class FakeWS:
        async def close(self) -> None:
            pass

    async def fake_connect(url: str, **kwargs: Any) -> FakeWS:
        captured["url"] = url
        captured.update(kwargs)
        return FakeWS()

    monkeypatch.setattr(client_module, "connect", fake_connect)
    client = CoreClient("http://127.0.0.1:8765", "jrv_secret")
    await client.connect()
    assert captured["url"] == "ws://127.0.0.1:8765/v1/chat"
    assert "jrv_secret" not in captured["url"]
    assert captured["additional_headers"] == {"Authorization": "Bearer jrv_secret"}
    assert captured["proxy"] is None
    await client.close()


async def test_close_ends_events() -> None:
    async def handler(websocket: ServerConnection) -> None:
        try:
            async for _ in websocket:
                pass
        except Exception:
            pass

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = CoreClient(f"http://127.0.0.1:{port}", "jrv_secret")
        await client.connect()

        async def consume() -> list[Event]:
            return [event async for event in client.events()]

        task = asyncio.create_task(consume())
        await asyncio.sleep(0.05)
        await client.close()
        assert await asyncio.wait_for(task, timeout=2) == []
