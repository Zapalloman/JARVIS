"""Integration tests: gateway auth, pairing endpoint, and chat WebSocket."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.websockets import WebSocketDisconnect

from jarvis_core.app import create_app
from jarvis_core.config import get_settings
from jarvis_core.gateway.confirm import contextual_confirmation_provider
from jarvis_core.gateway.devices import PairingCodes

# ── auth: everything except /healthz and /v1/pair requires a token ────


def test_healthz_open_without_token(anon_client: TestClient) -> None:
    assert anon_client.get("/healthz").status_code == 200


def test_tts_requires_token(anon_client: TestClient) -> None:
    resp = anon_client.post("/v1/tts/synthesize", json={"text": "hola"})
    assert resp.status_code == 401


def test_stt_requires_token(anon_client: TestClient) -> None:
    resp = anon_client.post("/v1/stt/transcribe", files={"audio": ("a.wav", b"x")})
    assert resp.status_code == 401


def test_stt_ws_rejected_without_token(anon_client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as exc_info,
        anon_client.websocket_connect("/v1/stt/stream"),
    ):
        pass
    assert exc_info.value.code == 1008


def test_chat_ws_rejected_without_token(anon_client: TestClient) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as exc_info,
        anon_client.websocket_connect("/v1/chat"),
    ):
        pass
    assert exc_info.value.code == 1008


def test_bad_bearer_scheme_rejected(anon_client: TestClient) -> None:
    resp = anon_client.post(
        "/v1/tts/synthesize",
        json={"text": "hola"},
        headers={"Authorization": "Basic abc"},
    )
    assert resp.status_code == 401


# ── pairing ────────────────────────────────────────────────────────────


def _issue_code(data_dir: Path) -> str:
    settings = get_settings()
    codes = PairingCodes(
        settings.data_dir / "pairing_code.json",
        ttl_seconds=settings.pairing_ttl_seconds,
    )
    code, _ = codes.issue()
    return code


def test_pair_exchanges_code_for_working_token(anon_client: TestClient, gateway_env: Path) -> None:
    code = _issue_code(gateway_env)
    resp = anon_client.post("/v1/pair", json={"code": code, "name": "iphone"})
    assert resp.status_code == 201
    payload = resp.json()
    assert payload["token"].startswith("jrv_")

    # The token authenticates (past the 401 gate; 400 = handler reached).
    authed = anon_client.post(
        "/v1/stt/transcribe",
        files={"audio": ("a.wav", b"")},
        headers={"Authorization": f"Bearer {payload['token']}"},
    )
    assert authed.status_code == 400


def test_pair_code_single_use(anon_client: TestClient, gateway_env: Path) -> None:
    code = _issue_code(gateway_env)
    assert anon_client.post("/v1/pair", json={"code": code, "name": "a"}).status_code == 201
    assert anon_client.post("/v1/pair", json={"code": code, "name": "b"}).status_code == 403


def test_pair_invalid_code_rejected(anon_client: TestClient) -> None:
    resp = anon_client.post("/v1/pair", json={"code": "NOPE1234", "name": "x"})
    assert resp.status_code == 403


def test_revoked_device_loses_access(client: TestClient) -> None:
    store = client.app.state.device_store
    device, token = store.create("temp")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/v1/tts/synthesize", json={"text": ""}, headers=headers).status_code != 401
    store.revoke(device.device_id)
    assert client.post("/v1/tts/synthesize", json={"text": ""}, headers=headers).status_code == 401


# ── chat WebSocket ─────────────────────────────────────────────────────


class _FakeHandle:
    """Minimal StreamHandle stand-in."""

    def __init__(self, chunks: list[str], session_id: str = "sess-1") -> None:
        self.session_id = session_id
        self.decision = SimpleNamespace(
            primary=SimpleNamespace(provider_name="fake", model="fake-model")
        )
        self._iter = self._gen(chunks)

    def _gen(self, chunks: list[str]) -> AsyncGenerator[str, None]:
        async def _g() -> AsyncGenerator[str, None]:
            for c in chunks:
                yield c

        return _g()

    def __aiter__(self) -> AsyncGenerator[str, None]:
        return self._iter


class _FakeOrchestrator:
    def __init__(self, chunks: list[str] | None = None) -> None:
        self.chunks = chunks or ["Hola ", "señor."]
        self.persisted = False
        self.begin_kwargs: dict[str, Any] = {}

    async def begin_stream(self, text: str, **kwargs: Any) -> _FakeHandle:
        self.begin_kwargs = kwargs
        return _FakeHandle(self.chunks)

    async def persist_stream(self, handle: _FakeHandle) -> None:
        self.persisted = True


class _ArgsModel(BaseModel):
    target: str = "x"


class _ConfirmingOrchestrator(_FakeOrchestrator):
    """Streams one chunk whose production requires a tool confirmation."""

    def __init__(self, sensitivity: str = "dangerous") -> None:
        super().__init__()
        self.approved: bool | None = None
        self._sensitivity = sensitivity

    async def begin_stream(self, text: str, **kwargs: Any) -> _FakeHandle:
        outer = self

        async def _gen() -> AsyncGenerator[str, None]:
            tool = SimpleNamespace(name="gmail_send", sensitivity=outer._sensitivity)
            outer.approved = await contextual_confirmation_provider(
                tool,  # type: ignore[arg-type]
                _ArgsModel(),
                SimpleNamespace(),  # type: ignore[arg-type]
            )
            yield "enviado" if outer.approved else "denegado"

        handle = _FakeHandle([])
        handle._iter = _gen()
        return handle


@pytest.fixture
def chat_client(gateway_env: Path) -> Iterator[tuple[TestClient, str, _FakeOrchestrator]]:
    """Client + token against an app with a fake orchestrator pre-injected."""
    app = create_app()
    fake = _FakeOrchestrator()
    app.state.orchestrator = fake
    with TestClient(app) as c:
        _, token = app.state.device_store.create("test-node")
        yield c, token, fake


def test_chat_ws_streams_turn(chat_client: tuple[TestClient, str, _FakeOrchestrator]) -> None:
    client, token, fake = chat_client
    with client.websocket_connect("/v1/chat", headers={"Authorization": f"Bearer {token}"}) as ws:
        ws.send_json({"type": "chat", "text": "hola"})
        assert ws.receive_json() == {"type": "session", "session_id": "sess-1"}
        assert ws.receive_json() == {"type": "token", "text": "Hola "}
        assert ws.receive_json() == {"type": "token", "text": "señor."}
        done = ws.receive_json()
        assert done["type"] == "done"
        assert done["provider"] == "fake"
    assert fake.persisted is True


def test_chat_ws_token_via_query_param(
    chat_client: tuple[TestClient, str, _FakeOrchestrator],
) -> None:
    client, token, _ = chat_client
    with client.websocket_connect(f"/v1/chat?token={token}") as ws:
        ws.send_json({"type": "chat", "text": "hola"})
        assert ws.receive_json()["type"] == "session"


def test_chat_ws_rejects_bad_message(
    chat_client: tuple[TestClient, str, _FakeOrchestrator],
) -> None:
    client, token, _ = chat_client
    with client.websocket_connect(f"/v1/chat?token={token}") as ws:
        ws.send_json({"type": "chat", "text": "   "})
        assert ws.receive_json()["code"] == "bad_message"
        ws.send_text("{not json")
        assert ws.receive_json()["code"] == "bad_message"


def test_chat_ws_without_orchestrator_errors(client: TestClient) -> None:
    # `client` fixture app has JARVIS_GATEWAY_ORCHESTRATOR=0 → no orchestrator.
    token = client.headers["Authorization"].removeprefix("Bearer ")
    with client.websocket_connect(f"/v1/chat?token={token.strip()}") as ws:
        msg = ws.receive_json()
        assert msg["code"] == "orchestrator_unavailable"


def test_chat_ws_confirm_approved(gateway_env: Path) -> None:
    app = create_app()
    fake = _ConfirmingOrchestrator()
    app.state.orchestrator = fake
    with TestClient(app) as client:
        _, token = app.state.device_store.create("test-node")
        with client.websocket_connect(f"/v1/chat?token={token}") as ws:
            ws.send_json({"type": "chat", "text": "envía el correo"})
            assert ws.receive_json()["type"] == "session"
            req = ws.receive_json()
            assert req["type"] == "confirm_request"
            assert req["tool"] == "gmail_send"
            ws.send_json({"type": "confirm_response", "id": req["id"], "approved": True})
            assert ws.receive_json() == {"type": "token", "text": "enviado"}
    assert fake.approved is True


def test_chat_ws_confirm_denied(gateway_env: Path) -> None:
    app = create_app()
    fake = _ConfirmingOrchestrator()
    app.state.orchestrator = fake
    with TestClient(app) as client:
        _, token = app.state.device_store.create("test-node")
        with client.websocket_connect(f"/v1/chat?token={token}") as ws:
            ws.send_json({"type": "chat", "text": "envía el correo"})
            assert ws.receive_json()["type"] == "session"
            req = ws.receive_json()
            ws.send_json({"type": "confirm_response", "id": req["id"], "approved": False})
            assert ws.receive_json() == {"type": "token", "text": "denegado"}
    assert fake.approved is False


def test_chat_ws_confirm_remembered_within_connection(gateway_env: Path) -> None:
    """A `confirm` tool approved once is not re-asked on the same socket."""
    app = create_app()
    fake = _ConfirmingOrchestrator(sensitivity="confirm")
    app.state.orchestrator = fake
    with TestClient(app) as client:
        _, token = app.state.device_store.create("test-node")
        with client.websocket_connect(f"/v1/chat?token={token}") as ws:
            ws.send_json({"type": "chat", "text": "ejecuta el comando"})
            assert ws.receive_json()["type"] == "session"
            req = ws.receive_json()
            assert req["type"] == "confirm_request"
            ws.send_json({"type": "confirm_response", "id": req["id"], "approved": True})
            assert ws.receive_json() == {"type": "token", "text": "enviado"}
            assert ws.receive_json()["type"] == "done"
            # Second turn, same tool: no confirm_request — grant remembered.
            ws.send_json({"type": "chat", "text": "ejecútalo otra vez"})
            assert ws.receive_json()["type"] == "session"
            assert ws.receive_json() == {"type": "token", "text": "enviado"}
    assert fake.approved is True


def test_chat_ws_dangerous_reprompts_within_connection(gateway_env: Path) -> None:
    """A `dangerous` tool re-asks on every turn even after an approval."""
    app = create_app()
    fake = _ConfirmingOrchestrator(sensitivity="dangerous")
    app.state.orchestrator = fake
    with TestClient(app) as client:
        _, token = app.state.device_store.create("test-node")
        with client.websocket_connect(f"/v1/chat?token={token}") as ws:
            for _ in range(2):
                ws.send_json({"type": "chat", "text": "envía el correo"})
                assert ws.receive_json()["type"] == "session"
                req = ws.receive_json()
                assert req["type"] == "confirm_request"
                ws.send_json({"type": "confirm_response", "id": req["id"], "approved": True})
                assert ws.receive_json() == {"type": "token", "text": "enviado"}
                assert ws.receive_json()["type"] == "done"


def test_chat_ws_forwards_pinned_language(
    chat_client: tuple[TestClient, str, _FakeOrchestrator],
) -> None:
    client, token, fake = chat_client
    with client.websocket_connect(f"/v1/chat?token={token}") as ws:
        ws.send_json({"type": "chat", "text": "hello", "language": "en"})
        assert ws.receive_json()["type"] == "session"
        while ws.receive_json()["type"] != "done":
            pass
    assert fake.begin_kwargs["reply_language"] == "en"


def test_chat_ws_rejects_unknown_language_value(
    chat_client: tuple[TestClient, str, _FakeOrchestrator],
) -> None:
    client, token, fake = chat_client
    with client.websocket_connect(f"/v1/chat?token={token}") as ws:
        ws.send_json({"type": "chat", "text": "bonjour", "language": "fr"})
        assert ws.receive_json()["type"] == "session"
        while ws.receive_json()["type"] != "done":
            pass
    assert fake.begin_kwargs["reply_language"] is None


class _ToolCallingOrchestrator(_FakeOrchestrator):
    """Streams a turn that reports tool activity mid-stream (4.2.1)."""

    async def begin_stream(self, text: str, **kwargs: Any) -> _FakeHandle:
        from jarvis_core.tools.activity import notify_tool_activity

        async def _gen() -> AsyncGenerator[str, None]:
            yield "Un momento. "
            await notify_tool_activity("web_search")
            yield "Listo, señor."

        handle = _FakeHandle([])
        handle._iter = _gen()
        return handle


def test_chat_ws_emits_tool_call_events(gateway_env: Path) -> None:
    app = create_app()
    app.state.orchestrator = _ToolCallingOrchestrator()
    with TestClient(app) as client:
        _, token = app.state.device_store.create("test-node")
        with client.websocket_connect(f"/v1/chat?token={token}") as ws:
            ws.send_json({"type": "chat", "text": "busca algo"})
            assert ws.receive_json()["type"] == "session"
            assert ws.receive_json() == {"type": "token", "text": "Un momento. "}
            assert ws.receive_json() == {"type": "tool_call", "tool": "web_search"}
            assert ws.receive_json() == {"type": "token", "text": "Listo, señor."}
            assert ws.receive_json()["type"] == "done"


class _BrowserTurnOrchestrator(_FakeOrchestrator):
    """Streams a turn that drives a browser tool (4.2.3 screenshot trigger)."""

    async def begin_stream(self, text: str, **kwargs: Any) -> _FakeHandle:
        from jarvis_core.tools.activity import notify_tool_activity

        async def _gen() -> AsyncGenerator[str, None]:
            await notify_tool_activity("browser_open")
            yield "Abierto, señor."

        handle = _FakeHandle([])
        handle._iter = _gen()
        return handle


def test_chat_ws_browser_turn_attaches_screenshot(gateway_env: Path) -> None:
    """A turn that used browser_* tools pushes an attachment after done, and
    the media id it references serves the screenshot bytes."""
    import jarvis_core.tools.builtins.browser.session as browser_session

    app = create_app()
    app.state.orchestrator = _BrowserTurnOrchestrator()
    with (
        patch.object(browser_session, "is_session_active", return_value=True),
        patch.object(browser_session, "get_current_page", new=AsyncMock(return_value=3)),
        patch.object(
            browser_session,
            "screenshot_page",
            new=AsyncMock(return_value=(b"fake-jpeg", "image/jpeg")),
        ) as shot,
        TestClient(app) as client,
    ):
        _, token = app.state.device_store.create("test-node")
        with client.websocket_connect(f"/v1/chat?token={token}") as ws:
            ws.send_json({"type": "chat", "text": "abre gmail"})
            assert ws.receive_json()["type"] == "session"
            assert ws.receive_json() == {"type": "tool_call", "tool": "browser_open"}
            assert ws.receive_json()["type"] == "token"
            assert ws.receive_json()["type"] == "done"
            attachment = ws.receive_json()
            assert attachment["type"] == "attachment"
            assert attachment["kind"] == "image"
            assert attachment["path"].startswith("/v1/media/")
        shot.assert_awaited_once_with(3)
        resp = client.get(attachment["path"], headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.content == b"fake-jpeg"


def test_chat_ws_no_screenshot_without_browser_session(gateway_env: Path) -> None:
    """No open BrowserOS session → no attachment (and no browser launch)."""
    import jarvis_core.tools.builtins.browser.session as browser_session

    app = create_app()
    app.state.orchestrator = _BrowserTurnOrchestrator()
    with (
        patch.object(browser_session, "is_session_active", return_value=False),
        patch.object(browser_session, "get_session") as get_session,
        TestClient(app) as client,
    ):
        _, token = app.state.device_store.create("test-node")
        with client.websocket_connect(f"/v1/chat?token={token}") as ws:
            ws.send_json({"type": "chat", "text": "abre gmail"})
            while ws.receive_json()["type"] != "done":
                pass
            # A second turn proves nothing was queued between turns.
            ws.send_json({"type": "chat", "text": "abre gmail"})
            assert ws.receive_json()["type"] == "session"
        get_session.assert_not_called()


class _OnDemandScreenshotOrchestrator(_FakeOrchestrator):
    """Streams a turn that invokes browser_screenshot (on-demand image)."""

    async def begin_stream(self, text: str, **kwargs: Any) -> _FakeHandle:
        from jarvis_core.tools.activity import notify_tool_activity
        from jarvis_core.tools.attachment import send_attachment

        async def _gen() -> AsyncGenerator[str, None]:
            await notify_tool_activity("browser_screenshot")
            delivered = await send_attachment(b"ondemand-jpeg", "image/jpeg")
            yield "Aquí tiene, señor." if delivered else "No pude mostrarla."

        handle = _FakeHandle([])
        handle._iter = _gen()
        return handle


def test_chat_ws_on_demand_screenshot_attaches_and_skips_auto(gateway_env: Path) -> None:
    """browser_screenshot delivers an image mid-turn via the attachment sink,
    and the automatic post-done shot is skipped (no duplicate)."""
    import jarvis_core.tools.builtins.browser.session as browser_session

    app = create_app()
    app.state.orchestrator = _OnDemandScreenshotOrchestrator()
    with (
        # If the auto path ran it would call these — assert it did not.
        patch.object(browser_session, "is_session_active", return_value=True) as active,
        patch.object(browser_session, "screenshot_page", new=AsyncMock()) as auto_shot,
        TestClient(app) as client,
    ):
        _, token = app.state.device_store.create("test-node")
        with client.websocket_connect(f"/v1/chat?token={token}") as ws:
            ws.send_json({"type": "chat", "text": "mándame una foto"})
            assert ws.receive_json()["type"] == "session"
            assert ws.receive_json() == {"type": "tool_call", "tool": "browser_screenshot"}
            attachment = ws.receive_json()
            assert attachment["type"] == "attachment"
            assert attachment["path"].startswith("/v1/media/")
            assert ws.receive_json()["type"] == "token"
            assert ws.receive_json()["type"] == "done"
            # Second turn to drain any stray background attachment.
            ws.send_json({"type": "chat", "text": "hola"})
            assert ws.receive_json()["type"] == "session"
        # Auto post-done shot must not have fired (on-demand already delivered).
        active.assert_not_called()
        auto_shot.assert_not_awaited()
        resp = client.get(attachment["path"], headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.content == b"ondemand-jpeg"


def test_chat_ws_non_browser_turn_sends_no_attachment(gateway_env: Path) -> None:
    import jarvis_core.tools.builtins.browser.session as browser_session

    app = create_app()
    app.state.orchestrator = _ToolCallingOrchestrator()  # web_search, not browser_*
    with (
        patch.object(browser_session, "is_session_active", return_value=True) as active,
        TestClient(app) as client,
    ):
        _, token = app.state.device_store.create("test-node")
        with client.websocket_connect(f"/v1/chat?token={token}") as ws:
            ws.send_json({"type": "chat", "text": "busca algo"})
            while ws.receive_json()["type"] != "done":
                pass
        active.assert_not_called()


@pytest.mark.asyncio
async def test_confirm_provider_denies_without_channel() -> None:
    tool = SimpleNamespace(name="gmail_send", sensitivity="dangerous")
    approved = await contextual_confirmation_provider(
        tool,  # type: ignore[arg-type]
        _ArgsModel(),
        SimpleNamespace(),  # type: ignore[arg-type]
    )
    assert approved is False


# ── mood / state events (UI/UX redesign phase 1) ──────────────────────


class _MoodHandle(_FakeHandle):
    def __init__(self, chunks: list[str], mood: Any) -> None:
        super().__init__(chunks)
        self.mood = mood


class _MoodOrchestrator(_FakeOrchestrator):
    def __init__(self, mood: Any) -> None:
        super().__init__()
        self._mood = mood

    async def begin_stream(self, text: str, **kwargs: Any) -> _FakeHandle:
        return _MoodHandle(self.chunks, self._mood)


def _mood_client(gateway_env: Path, mood: Any) -> Iterator[tuple[TestClient, str]]:
    app = create_app()
    app.state.orchestrator = _MoodOrchestrator(mood)
    with TestClient(app) as c:
        _, token = app.state.device_store.create("test-node")
        yield c, token


def test_chat_ws_mood_events_opt_in(gateway_env: Path) -> None:
    from jarvis_core.mood import Mood

    mood = Mood("amused", 0.4, 0.3, 0.5, "model")
    for client, token in _mood_client(gateway_env, mood):
        with client.websocket_connect(
            "/v1/chat", headers={"Authorization": f"Bearer {token}"}
        ) as ws:
            ws.send_json({"type": "chat", "text": "hola", "mood": True})
            types = []
            while True:
                event = ws.receive_json()
                types.append(event["type"])
                if event["type"] == "mood":
                    assert event == {
                        "type": "mood",
                        "emotion": "amused",
                        "valence": 0.4,
                        "arousal": 0.3,
                        "intensity": 0.5,
                        "source": "model",
                    }
                if event == {"type": "state", "state": "idle"}:
                    break
    # Mood comes before the first token and is not repeated when unchanged.
    assert types == ["session", "state", "mood", "token", "token", "done", "state"]


def test_chat_ws_mood_falls_back_to_rules(gateway_env: Path) -> None:
    for client, token in _mood_client(gateway_env, None):
        with client.websocket_connect(
            "/v1/chat", headers={"Authorization": f"Bearer {token}"}
        ) as ws:
            ws.send_json({"type": "chat", "text": "hola", "mood": True})
            events = []
            while not events or events[-1] != {"type": "state", "state": "idle"}:
                events.append(ws.receive_json())
    moods = [e for e in events if e["type"] == "mood"]
    assert len(moods) == 1
    assert moods[0]["emotion"] == "calm"
    assert moods[0]["source"] == "rules"


def test_chat_ws_no_mood_events_without_opt_in(gateway_env: Path) -> None:
    from jarvis_core.mood import Mood

    for client, token in _mood_client(gateway_env, Mood("calm", 0.2, 0.15, 0.3, "model")):
        with client.websocket_connect(
            "/v1/chat", headers={"Authorization": f"Bearer {token}"}
        ) as ws:
            ws.send_json({"type": "chat", "text": "hola"})
            assert ws.receive_json()["type"] == "session"
            assert ws.receive_json()["type"] == "token"
            assert ws.receive_json()["type"] == "token"
            assert ws.receive_json()["type"] == "done"
