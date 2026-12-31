from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from rich.text import Text
from textual.pilot import Pilot
from textual.widgets import Input

from jarvis_terminal.app import ConfirmScreen, JarvisTerminal
from jarvis_terminal.events import (
    ConfirmRequest,
    Done,
    Event,
    MoodEvent,
    Session,
    StateEvent,
    Token,
)


class SnapshotClient:
    def __init__(self) -> None:
        self.connected = False
        self.sent: list[str] = []
        self.inbox: asyncio.Queue[Event | None] = asyncio.Queue()

    async def connect(self) -> None:
        self.connected = True

    async def close(self) -> None:
        pass

    async def send_chat(
        self,
        text: str,
        *,
        session_id: str | None = None,
        language: str | None = None,
    ) -> None:
        self.sent.append(text)

    async def confirm(self, request_id: str, approved: bool) -> None:
        pass

    async def events(self) -> AsyncIterator[Event]:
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


def _app() -> tuple[JarvisTerminal, SnapshotClient]:
    client = SnapshotClient()
    app = JarvisTerminal(lambda: client, animate=False)
    return app, client


def _transcript_text(app: JarvisTerminal) -> str:
    parts: list[str] = []
    for widget in app.query("#transcript .line"):
        content = getattr(widget, "content", None)
        if isinstance(content, Text):
            parts.append(content.plain)
        else:
            parts.append(str(content))
    return "\n".join(parts)


def test_idle_screen(snap_compare: Any) -> None:
    app, client = _app()

    async def before(pilot: Pilot[Any]) -> None:
        await wait_until(pilot, lambda: client.connected and app._connected)
        await pilot.pause()

    assert snap_compare(app, terminal_size=(100, 30), run_before=before)


def test_finished_exchange(snap_compare: Any) -> None:
    app, client = _app()

    async def before(pilot: Pilot[Any]) -> None:
        await wait_until(pilot, lambda: client.connected and app._connected)
        app.query_one("#input", Input).value = "Hola Jarvis"
        await pilot.press("enter")
        await wait_until(pilot, lambda: len(client.sent) == 1)
        client.inbox.put_nowait(Session("s-1"))
        client.inbox.put_nowait(StateEvent("thinking"))
        client.inbox.put_nowait(MoodEvent("calm", 0.3, 0.1, 0.4, "rules"))
        client.inbox.put_nowait(Token("Buenos días, señor."))
        client.inbox.put_nowait(Done("s-1", "openai", "gpt-4o"))
        await wait_until(
            pilot,
            lambda: (
                not app.query_one("#input", Input).disabled
                and "Buenos días, señor." in _transcript_text(app)
            ),
        )
        await pilot.pause()

    assert snap_compare(app, terminal_size=(100, 30), run_before=before)


def test_confirm_modal(snap_compare: Any) -> None:
    app, client = _app()

    async def before(pilot: Pilot[Any]) -> None:
        await wait_until(pilot, lambda: client.connected and app._connected)
        client.inbox.put_nowait(
            ConfirmRequest(
                "c-1",
                "run_shell",
                "dangerous",
                {"command": "ls -la", "cwd": "/tmp"},
            )
        )
        await wait_until(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.pause()

    assert snap_compare(app, terminal_size=(100, 30), run_before=before)


def test_alert_working(snap_compare: Any) -> None:
    app, client = _app()

    async def before(pilot: Pilot[Any]) -> None:
        await wait_until(pilot, lambda: client.connected and app._connected)
        client.inbox.put_nowait(MoodEvent("alert", -0.5, 0.8, 0.9, "model"))
        client.inbox.put_nowait(StateEvent("working"))
        await wait_until(pilot, lambda: app._state == "working")
        await pilot.pause()

    assert snap_compare(app, terminal_size=(100, 30), run_before=before)
