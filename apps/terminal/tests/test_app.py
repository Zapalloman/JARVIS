from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest
from rich.text import Text
from textual.pilot import Pilot
from textual.widgets import Button, Input, Static

import jarvis_terminal.app as app_module
from jarvis_terminal.app import AUTH_REJECTED_TEXT, ConfirmScreen, JarvisTerminal
from jarvis_terminal.client import AuthRejected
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

EMOTION_NAMES = (
    "calm",
    "pleased",
    "amused",
    "focused",
    "curious",
    "concerned",
    "alert",
    "apologetic",
)


class FakeClient:
    def __init__(
        self,
        *,
        connect_error: Exception | None = None,
        end_immediately: bool = False,
    ) -> None:
        self.connect_error = connect_error
        self.end_immediately = end_immediately
        self.connected = False
        self.closed = False
        self.sent: list[dict[str, Any]] = []
        self.confirms: list[tuple[str, bool]] = []
        self.inbox: asyncio.Queue[Event | None] = asyncio.Queue()

    async def connect(self) -> None:
        if self.connect_error is not None:
            raise self.connect_error
        self.connected = True

    async def close(self) -> None:
        self.closed = True

    async def send_chat(
        self,
        text: str,
        *,
        session_id: str | None = None,
        language: str | None = None,
    ) -> None:
        self.sent.append({"text": text, "session_id": session_id, "language": language})

    async def confirm(self, request_id: str, approved: bool) -> None:
        self.confirms.append((request_id, approved))

    async def events(self) -> AsyncIterator[Event]:
        if self.end_immediately:
            return
        while True:
            event = await self.inbox.get()
            if event is None:
                return
            yield event


async def wait_until(pilot: Pilot[Any], predicate: Any, *, limit_seconds: float = 3.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + limit_seconds
    while not predicate():
        if loop.time() > deadline:
            raise AssertionError("condition not met before timeout")
        await asyncio.sleep(0.01)
        await pilot.pause()


def widget_text(widget: Any) -> str:
    content = getattr(widget, "content", None)
    if isinstance(content, Text):
        return content.plain
    if content is not None:
        return str(content)
    rendered = widget.render()
    if isinstance(rendered, Text):
        return rendered.plain
    return str(rendered)


def transcript_text(app: JarvisTerminal) -> str:
    return "\n".join(widget_text(widget) for widget in app.query("#transcript .line"))


def screen_text(app: JarvisTerminal) -> str:
    parts = [widget_text(widget) for widget in app.screen.query(Static)]
    core = app.query_one("#core", app_module.Orb)
    parts.append(widget_text(core))
    return "\n".join(parts)


async def _started(pilot: Pilot[Any], app: JarvisTerminal, fake: FakeClient) -> None:
    await wait_until(pilot, lambda: fake.connected and app._connected)


async def test_send_streams_text_and_reenables_input() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        input_widget = app.query_one("#input", Input)
        assert not input_widget.disabled

        await pilot.press(*"hola")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.sent) == 1)
        assert fake.sent[0] == {
            "text": "hola",
            "session_id": None,
            "language": None,
        }
        assert input_widget.disabled is True

        fake.inbox.put_nowait(Session("s1"))
        fake.inbox.put_nowait(StateEvent("thinking"))
        fake.inbox.put_nowait(Token("Hola "))
        fake.inbox.put_nowait(Token("mundo"))
        fake.inbox.put_nowait(ToolCall("buscar"))
        fake.inbox.put_nowait(Attachment("image", "/v1/media/1"))
        await wait_until(pilot, lambda: "Hola mundo" in transcript_text(app))
        assert input_widget.disabled is True

        fake.inbox.put_nowait(Done("s1", "openai", "gpt-4o"))
        await wait_until(pilot, lambda: not input_widget.disabled)
        text = transcript_text(app)
        assert "Hola mundo" in text
        assert "usando buscar…" in text
        assert "imagen disponible: /v1/media/1" in text
        assert "openai/gpt-4o" in screen_text(app)

        await pilot.press(*"otra")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.sent) == 2)
        assert fake.sent[1] == {
            "text": "otra",
            "session_id": "s1",
            "language": None,
        }


async def test_server_markup_is_rendered_literally() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await pilot.press(*"x")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.sent) == 1)
        fake.inbox.put_nowait(Token("[bold red]x[/]"))
        fake.inbox.put_nowait(Done("s1", "p", "m"))
        await wait_until(pilot, lambda: not app.query_one("#input", Input).disabled)
        assert "[bold red]x[/]" in transcript_text(app)


async def test_mood_and_state_never_shown_as_text() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await pilot.press(*"hola")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.sent) == 1)
        fake.inbox.put_nowait(MoodEvent("alert", -0.77, 0.88, 0.66, "model"))
        fake.inbox.put_nowait(StateEvent("working"))
        fake.inbox.put_nowait(Token("respuesta"))
        fake.inbox.put_nowait(Done("s1", "p", "m"))
        await wait_until(pilot, lambda: not app.query_one("#input", Input).disabled)
        await pilot.pause()
        visible = screen_text(app)
        lowered = visible.lower()
        for name in EMOTION_NAMES:
            assert name not in lowered
        for name in (
            "Sereno",
            "Satisfecho",
            "Divertido",
            "Concentrado",
            "Curioso",
            "Preocupado",
            "Alerta",
            "Apenado",
        ):
            assert name.lower() not in lowered
        for number in ("-0.77", "0.77", "0.88", "0.66"):
            assert number not in visible
        assert "trabajando" in visible or "en espera" in visible


async def test_layout_labels_footer_and_narrow_core_panel() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await pilot.press(*"hola")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.sent) == 1)
        fake.inbox.put_nowait(Token("respuesta"))
        fake.inbox.put_nowait(Done("s1", "p", "m"))
        await wait_until(pilot, lambda: not app.query_one("#input", Input).disabled)
        await pilot.pause()
        assert app.query_one("#core-panel").display is True
        orb = app.query_one("#core", app_module.Orb)
        assert orb._active is True
        visible = screen_text(app)
        assert "J.A.R.V.I.S." in visible
        assert "● conectado al Hub · en espera" in visible
        assert "^L limpiar   ^Q salir" in visible
        transcript = transcript_text(app)
        assert "señor > hola" in transcript
        assert "jarvis > respuesta" in transcript

    narrow = JarvisTerminal(lambda: FakeClient(), animate=False)
    async with narrow.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert narrow.query_one("#core-panel").display is False
        assert narrow.query_one("#core", app_module.Orb)._active is False


async def test_orb_timer_pauses_when_panel_hidden_and_resumes() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=True)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        orb = app.query_one("#core", app_module.Orb)
        assert orb._timer is not None
        assert orb._timer._active.is_set()
        await pilot.resize_terminal(80, 30)
        await pilot.pause()
        assert app.query_one("#core-panel").display is False
        assert not orb._timer._active.is_set()
        await pilot.resize_terminal(100, 30)
        await pilot.pause()
        assert app.query_one("#core-panel").display is True
        assert orb._timer._active.is_set()


async def test_error_event_shows_system_line_and_reenables_input() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await pilot.press(*"x")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.sent) == 1)
        input_widget = app.query_one("#input", Input)
        assert input_widget.disabled is True
        fake.inbox.put_nowait(ErrorEvent("bad", "[red]fallo[/]"))
        await wait_until(pilot, lambda: not input_widget.disabled)
        assert "[red]fallo[/]" in transcript_text(app)


async def _open_confirm(pilot: Pilot[Any], app: JarvisTerminal, fake: FakeClient) -> None:
    fake.inbox.put_nowait(ConfirmRequest("c1", "run_shell", "dangerous", {"command": "ls"}))
    await wait_until(pilot, lambda: isinstance(app.screen, ConfirmScreen))


async def test_confirm_modal_focuses_deny_and_approves_with_s() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await _open_confirm(pilot, app, fake)
        screen = app.screen
        assert isinstance(screen, ConfirmScreen)
        assert screen.focused is screen.query_one("#deny", Button)
        await pilot.press("s")
        await wait_until(pilot, lambda: fake.confirms == [("c1", True)])


@pytest.mark.parametrize("key", ["n", "escape"])
async def test_confirm_modal_denies_with_n_or_escape(key: str) -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await _open_confirm(pilot, app, fake)
        await pilot.press(key)
        await wait_until(pilot, lambda: fake.confirms == [("c1", False)])


async def test_confirm_modal_dismissed_otherwise_fails_closed() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await _open_confirm(pilot, app, fake)
        screen = app.screen
        assert isinstance(screen, ConfirmScreen)
        screen.dismiss(None)
        await wait_until(pilot, lambda: fake.confirms == [("c1", False)])


async def test_confirm_modal_popped_directly_fails_closed() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await _open_confirm(pilot, app, fake)
        app.pop_screen()
        await wait_until(pilot, lambda: fake.confirms == [("c1", False)])


async def test_confirm_modal_truncates_args_and_renders_literally() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        fake.inbox.put_nowait(
            ConfirmRequest(
                "c1",
                "[bold]tool[/]",
                "dangerous",
                {"blob": "x" * 5000, "markup": "[red]no[/]"},
            )
        )
        await wait_until(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        screen = app.screen
        assert isinstance(screen, ConfirmScreen)
        assert len(screen.args_text) <= 2000
        title = widget_text(screen.query_one("#confirm-title", Static))
        assert title.startswith("CONFIRMACIÓN REQUERIDA · ")
        assert "[bold]tool[/]" in title
        assert len(screen.query("#confirm-tool")) == 0
        assert "Sensibilidad:" in widget_text(screen.query_one("#confirm-sensitivity", Static))
        await pilot.press("n")
        await wait_until(pilot, lambda: fake.confirms == [("c1", False)])


async def test_second_confirm_request_queues_after_first() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await _open_confirm(pilot, app, fake)
        fake.inbox.put_nowait(ConfirmRequest("c2", "send_email", "confirm", {"to": "x"}))
        await pilot.pause()
        first = app.screen
        assert isinstance(first, ConfirmScreen)
        assert first.request.id == "c1"
        assert fake.confirms == []

        await pilot.press("s")
        await wait_until(pilot, lambda: fake.confirms == [("c1", True)])
        await wait_until(
            pilot,
            lambda: isinstance(app.screen, ConfirmScreen) and app.screen.request.id == "c2",
        )
        await pilot.press("n")
        await wait_until(
            pilot,
            lambda: fake.confirms == [("c1", True), ("c2", False)],
        )


def _instant_backoff(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    original_sleep = asyncio.sleep
    delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        if delay >= 0.5:
            delays.append(delay)
            await original_sleep(0)
        else:
            await original_sleep(delay)

    monkeypatch.setattr(app_module.asyncio, "sleep", fake_sleep)
    return delays


async def test_reconnect_after_events_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    delays = _instant_backoff(monkeypatch)
    first = FakeClient(end_immediately=True)
    second = FakeClient()
    clients = [first, second]
    created: list[FakeClient] = []

    def factory() -> FakeClient:
        index = min(len(created), len(clients) - 1)
        client = clients[index]
        created.append(client)
        return client

    app = JarvisTerminal(factory, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await wait_until(pilot, lambda: len(created) >= 2 and second.connected and app._connected)
        assert delays[0] == 1.0
        assert "conectado" in screen_text(app)


async def test_connect_failures_backoff_capped_at_30(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delays = _instant_backoff(monkeypatch)
    attempts: list[FakeClient] = []

    def factory() -> FakeClient:
        client = FakeClient(connect_error=OSError("core down"))
        attempts.append(client)
        return client

    app = JarvisTerminal(factory, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await wait_until(pilot, lambda: len(delays) >= 7)
        assert delays[:7] == [1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0]
        assert len(attempts) >= 7


async def test_auth_rejected_calls_callback_once_and_reconnects() -> None:
    auth_calls = 0

    async def on_auth_rejected() -> None:
        nonlocal auth_calls
        auth_calls += 1

    rejected = FakeClient(connect_error=AuthRejected("nope"))
    accepted = FakeClient()
    created: list[FakeClient] = []

    def factory() -> FakeClient:
        client = rejected if not created else accepted
        created.append(client)
        return client

    app = JarvisTerminal(factory, on_auth_rejected=on_auth_rejected, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await wait_until(pilot, lambda: accepted.connected and app._connected)
        assert auth_calls == 1
        assert len(created) == 2
        assert AUTH_REJECTED_TEXT not in screen_text(app)


async def test_auth_rejected_twice_stops_with_message() -> None:
    auth_calls = 0

    async def on_auth_rejected() -> None:
        nonlocal auth_calls
        auth_calls += 1

    created: list[FakeClient] = []

    def factory() -> FakeClient:
        client = FakeClient(connect_error=AuthRejected("nope"))
        created.append(client)
        return client

    app = JarvisTerminal(factory, on_auth_rejected=on_auth_rejected, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await wait_until(pilot, lambda: AUTH_REJECTED_TEXT in screen_text(app))
        await pilot.pause(0.05)
        assert auth_calls == 1
        assert len(created) == 2


async def test_auth_rejected_without_callback_stops_with_message() -> None:
    created: list[FakeClient] = []

    def factory() -> FakeClient:
        client = FakeClient(connect_error=AuthRejected("nope"))
        created.append(client)
        return client

    app = JarvisTerminal(factory, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await wait_until(pilot, lambda: AUTH_REJECTED_TEXT in screen_text(app))
        await pilot.pause(0.05)
        assert len(created) == 1


async def test_ctrl_l_clears_transcript() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await pilot.press(*"hola")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.sent) == 1)
        fake.inbox.put_nowait(Token("respuesta"))
        fake.inbox.put_nowait(Done("s1", "p", "m"))
        await wait_until(pilot, lambda: not app.query_one("#input", Input).disabled)
        assert transcript_text(app) != ""
        await pilot.press("ctrl+l")
        await wait_until(pilot, lambda: transcript_text(app) == "")


async def test_done_with_null_model_reenables_input_and_hides_none() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await pilot.press(*"hola")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.sent) == 1)
        fake.inbox.put_nowait(Token("ok"))
        fake.inbox.put_nowait(Done("s1", "opencode-fast", None))
        await wait_until(pilot, lambda: not app.query_one("#input", Input).disabled)
        assert "opencode-fast" in screen_text(app)
        assert "None" not in screen_text(app)


async def test_idle_state_unlocks_input_even_without_done() -> None:
    fake = FakeClient()
    app = JarvisTerminal(lambda: fake, animate=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await _started(pilot, app, fake)
        await pilot.press(*"hola")
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(fake.sent) == 1)
        fake.inbox.put_nowait(Token("ok"))
        fake.inbox.put_nowait(StateEvent("idle"))
        await wait_until(pilot, lambda: not app.query_one("#input", Input).disabled)
