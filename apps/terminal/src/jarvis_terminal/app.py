"""Textual terminal application for Jarvis (TUI v2).

Every string coming from the server or the model is untrusted: it is rendered
through ``rich.text.Text`` on widgets configured with ``markup=False`` so Rich
or Textual markup is always shown literally.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import ClassVar, Protocol

from rich.text import Text
from textual.app import App, ComposeResult
from textual.await_complete import AwaitComplete
from textual.binding import Binding
from textual.containers import Container, Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.timer import Timer
from textual.widget import Widget
from textual.widgets import Button, Input, Static

from .client import AuthRejected
from .events import (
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

ACCENT = "#4fd1ff"
BACKGROUND = "#05070d"
MAX_ARGS_CHARS = 2000

STATE_LABELS: dict[str, str] = {
    "idle": "en espera",
    "thinking": "pensando",
    "working": "trabajando",
    "confirm": "esperando confirmación",
    "disconnected": "sin conexión",
}

AUTH_REJECTED_TEXT = "token rechazado: ejecuta `jarvis pair`"


class CoreClientLike(Protocol):
    async def connect(self) -> None: ...

    async def close(self) -> None: ...

    async def send_chat(
        self,
        text: str,
        *,
        session_id: str | None = None,
        language: str | None = None,
    ) -> None: ...

    async def confirm(self, request_id: str, approved: bool) -> None: ...

    def events(self) -> AsyncIterator[Event]: ...


class Core(Widget):
    """Placeholder orb: a small braille ring driven by state and mood."""

    FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

    def __init__(self, *, animate: bool = True, id: str | None = None) -> None:
        super().__init__(id=id)
        self._animate_enabled = animate
        self._state = "idle"
        self._emotion: str | None = None
        self._connected = True
        self._frame = 0
        self._timer: Timer | None = None

    def on_mount(self) -> None:
        self._restart_timer()

    def on_unmount(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def set_state(self, state: str) -> None:
        self._state = state
        self._restart_timer()
        self.refresh()

    def set_mood(self, emotion: str) -> None:
        self._emotion = emotion
        self._restart_timer()
        self.refresh()

    def set_connected(self, connected: bool) -> None:
        self._connected = connected
        self._restart_timer()
        self.refresh()

    def _color(self) -> str:
        if not self._connected:
            return "#334454"
        if self._emotion in ("alert", "concerned") or self._state == "confirm":
            return "#ffb347"
        if self._emotion == "apologetic":
            return "#5a6b7d"
        return ACCENT

    def _interval(self) -> float:
        if not self._connected:
            return 1.0
        if self._emotion == "alert" or self._state == "confirm":
            return 0.1
        if self._emotion == "apologetic":
            return 0.9
        if self._state in ("thinking", "working"):
            return 0.18
        return 0.45

    def _restart_timer(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        if self._animate_enabled and self.is_mounted:
            self._timer = self.set_interval(self._interval(), self._tick)

    def _tick(self) -> None:
        self._frame = (self._frame + 1) % len(self.FRAMES)
        self.refresh()

    def render(self) -> Text:
        frame = self.FRAMES[self._frame]
        return Text(frame, style=f"bold {self._color()}")


class ConfirmScreen(ModalScreen[bool]):
    """Human-in-the-loop confirmation dialog; defaults to denying."""

    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("s", "approve", "Aprobar", priority=True),
        Binding("n", "deny", "Denegar", priority=True),
        Binding("escape", "deny", "Denegar", show=False, priority=True),
    ]

    CSS = """
    ConfirmScreen {
        align: center middle;
    }
    #confirm-dialog {
        width: 70;
        max-width: 90%;
        height: auto;
        max-height: 85%;
        border: round #4fd1ff;
        background: #070b14;
        padding: 1 2;
    }
    #confirm-title {
        color: #4fd1ff;
        text-style: bold;
        margin-bottom: 1;
    }
    #confirm-tool, #confirm-sensitivity {
        color: #e6f1ff;
    }
    #confirm-args {
        color: #b9cbdc;
        margin-top: 1;
        height: auto;
        max-height: 10;
    }
    #confirm-buttons {
        height: auto;
        align-horizontal: right;
        margin-top: 1;
    }
    #confirm-buttons Button {
        margin-left: 1;
    }
    """

    def __init__(
        self,
        request: ConfirmRequest,
        *,
        on_closed: Callable[[bool], None] | None = None,
    ) -> None:
        super().__init__()
        self.request = request
        self._on_closed = on_closed
        self._reported = False
        raw_args = json.dumps(
            request.args, indent=2, ensure_ascii=False, sort_keys=True, default=str
        )
        self.args_text = raw_args[:MAX_ARGS_CHARS]

    def _report(self, approved: bool) -> None:
        if self._reported:
            return
        self._reported = True
        if self._on_closed is not None:
            self._on_closed(approved)

    def on_unmount(self) -> None:
        self._report(False)

    def dismiss(self, result: bool | None = None) -> AwaitComplete:
        self._report(result is True)
        return super().dismiss(result)

    def compose(self) -> ComposeResult:
        with Container(id="confirm-dialog"):
            yield Static(Text("Confirmación requerida"), id="confirm-title", markup=False)
            yield Static(
                Text.assemble(("Herramienta: ", "bold #4fd1ff"), self.request.tool),
                id="confirm-tool",
                markup=False,
            )
            yield Static(
                Text.assemble(("Sensibilidad: ", "bold #4fd1ff"), self.request.sensitivity),
                id="confirm-sensitivity",
                markup=False,
            )
            yield Static(Text(self.args_text), id="confirm-args", markup=False)
            with Horizontal(id="confirm-buttons"):
                yield Button("Denegar (n)", id="deny", variant="error")
                yield Button("Aprobar (s)", id="approve", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#deny", Button).focus()

    def action_approve(self) -> None:
        self.dismiss(True)

    def action_deny(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "approve":
            self.dismiss(True)
        elif event.button.id == "deny":
            self.dismiss(False)


class JarvisTerminal(App[int | None]):
    """Thin Textual client of the Jarvis core WebSocket."""

    TITLE = "Jarvis Terminal"

    CSS = f"""
    Screen {{
        background: {BACKGROUND};
        color: #d7e6f5;
    }}
    #topbar {{
        height: 1;
        background: #0b1220;
        padding: 0 1;
    }}
    #brand {{
        width: 1fr;
        color: {ACCENT};
        text-style: bold;
    }}
    #connection {{
        width: auto;
        color: #8fa3b8;
    }}
    #main {{
        height: 1fr;
    }}
    #core-panel {{
        width: 20;
        height: 1fr;
        border: round #1e3a52;
        background: #070b14;
        padding: 0 1;
    }}
    #core-label {{
        height: 1;
        color: {ACCENT};
        text-align: center;
        text-style: bold;
    }}
    Core {{
        height: 1fr;
        content-align: center middle;
    }}
    #transcript {{
        width: 1fr;
        height: 1fr;
        border: round #1e3a52;
        background: #070b14;
        padding: 0 1;
    }}
    .line {{
        height: auto;
    }}
    .user {{
        color: {ACCENT};
    }}
    .jarvis {{
        color: #e6f1ff;
    }}
    .tool {{
        color: #6b7f94;
        text-style: italic;
    }}
    .system {{
        color: #8fa3b8;
    }}
    #input {{
        margin: 0 1;
        background: #0b1220;
        border: tall #1e3a52;
        color: #e6f1ff;
    }}
    #input:focus {{
        border: tall {ACCENT};
    }}
    #statusbar {{
        height: 1;
        background: #0b1220;
        padding: 0 1;
    }}
    #state {{
        width: 1fr;
        color: {ACCENT};
    }}
    #provider {{
        width: auto;
        color: #8fa3b8;
    }}
    """

    BINDINGS: ClassVar[list[Binding | tuple[str, str] | tuple[str, str, str]]] = [
        Binding("ctrl+q", "quit", "Salir"),
        Binding("ctrl+l", "clear_transcript", "Limpiar"),
    ]

    def __init__(
        self,
        client_factory: Callable[[], CoreClientLike],
        on_auth_rejected: Callable[[], Awaitable[None]] | None = None,
        *,
        animate: bool = True,
    ) -> None:
        super().__init__()
        self._client_factory = client_factory
        self._on_auth_rejected = on_auth_rejected
        self._animate_enabled = animate
        self._client: CoreClientLike | None = None
        self._session_id: str | None = None
        self._state = "idle"
        self._busy = False
        self._connected = False
        self._auth_failed = False
        self._stopping = False
        self._current_reply: Static | None = None
        self._current_reply_text: Text | None = None
        self._confirm_queue: deque[ConfirmRequest] = deque()
        self._confirm_task: asyncio.Task[None] | None = None
        self._connection_task: asyncio.Task[None] | None = None

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static(Text("J.A.R.V.I.S"), id="brand", markup=False)
            yield Static(Text("conectando…"), id="connection", markup=False)
        with Horizontal(id="main"):
            with Container(id="core-panel"):
                yield Static(Text("CORE"), id="core-label", markup=False)
                yield Core(animate=self._animate_enabled, id="core")
            yield VerticalScroll(id="transcript")
        yield Input(placeholder="Escribe a Jarvis…", id="input")
        with Horizontal(id="statusbar"):
            yield Static(Text(STATE_LABELS["idle"]), id="state", markup=False)
            yield Static(Text(""), id="provider", markup=False)

    def on_mount(self) -> None:
        self._set_state("idle")
        self._connection_task = asyncio.create_task(self._connection_loop())
        self.query_one("#input", Input).focus()

    async def on_unmount(self) -> None:
        self._stopping = True
        tasks = [self._connection_task, self._confirm_task]
        for task in tasks:
            if task is not None:
                task.cancel()
        for task in tasks:
            if task is not None:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        client = self._client
        self._client = None
        if client is not None:
            with contextlib.suppress(Exception):
                await client.close()

    # ── layout helpers ──────────────────────────────────────────────────

    def _add_widget(self, renderable: Text, classes: str) -> Static:
        transcript = self.query_one("#transcript", VerticalScroll)
        widget = Static(renderable, markup=False, classes=f"line {classes}")
        transcript.mount(widget)
        transcript.scroll_end(animate=False)
        return widget

    def _add_system(self, message: str, style: str = "#8fa3b8") -> None:
        self._add_widget(Text(message, style=style), "system")

    def _set_connection(self, text: str) -> None:
        self.query_one("#connection", Static).update(Text(text))

    def _set_state(self, state: str) -> None:
        self._state = state
        label = STATE_LABELS.get(state, state)
        self.query_one("#state", Static).update(Text(label))
        core = self.query_one("#core", Core)
        if state != "disconnected":
            core.set_state(state)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._sync_input_enabled()

    def _sync_input_enabled(self) -> None:
        input_widget = self.query_one("#input", Input)
        input_widget.disabled = self._busy or not self._connected or self._auth_failed

    def _set_disconnected(self) -> None:
        self._connected = False
        self._sync_input_enabled()
        self.query_one("#core", Core).set_connected(False)
        self._set_connection("sin conexión")
        self._set_state("disconnected")

    def _show_auth_rejected(self) -> None:
        self._auth_failed = True
        self._connected = False
        self._busy = False
        self._sync_input_enabled()
        self.query_one("#core", Core).set_connected(False)
        self._set_connection("token rechazado")
        self._set_state("disconnected")
        self._add_system(AUTH_REJECTED_TEXT, style="#ff8a8a")

    # ── connection lifecycle ────────────────────────────────────────────

    async def _safe_close(self, client: CoreClientLike) -> None:
        with contextlib.suppress(Exception):
            await client.close()

    async def _connection_loop(self) -> None:
        delay = 1.0
        auth_callback_used = False
        while not self._stopping:
            client = self._client_factory()
            self._client = client
            try:
                await client.connect()
            except AuthRejected:
                await self._safe_close(client)
                if not auth_callback_used and self._on_auth_rejected is not None:
                    auth_callback_used = True
                    try:
                        await self._on_auth_rejected()
                    except Exception:
                        self._show_auth_rejected()
                        return
                    delay = 1.0
                    continue
                self._show_auth_rejected()
                return
            except Exception:
                await self._safe_close(client)
                if self._stopping:
                    return
                self._set_disconnected()
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30.0)
                continue

            if self._stopping:
                await self._safe_close(client)
                return
            self._connected = True
            self._set_connection("conectado")
            if self._state == "disconnected":
                self._set_state("idle")
            self.query_one("#core", Core).set_connected(True)
            self._sync_input_enabled()

            had_events = False
            auth_rejected = False
            try:
                async for event in client.events():
                    if self._stopping:
                        break
                    had_events = True
                    self._handle_event(event)
            except AuthRejected:
                auth_rejected = True
            except Exception:
                pass

            await self._safe_close(client)
            if self._client is client:
                self._client = None
            if self._stopping:
                return
            if auth_rejected:
                self._set_disconnected()
                if not auth_callback_used and self._on_auth_rejected is not None:
                    auth_callback_used = True
                    try:
                        await self._on_auth_rejected()
                    except Exception:
                        self._show_auth_rejected()
                        return
                    delay = 1.0
                    continue
                self._show_auth_rejected()
                return

            self._set_disconnected()
            if had_events:
                delay = 1.0
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)

    # ── events ──────────────────────────────────────────────────────────

    def _handle_event(self, event: Event) -> None:
        if isinstance(event, Session):
            self._session_id = event.session_id
        elif isinstance(event, Token):
            if self._current_reply is None or self._current_reply_text is None:
                self._current_reply_text = Text("Jarvis: ", style=f"bold {ACCENT}")
                self._current_reply = self._add_widget(self._current_reply_text, "jarvis")
            self._current_reply_text.append(event.text)
            self._current_reply.update(self._current_reply_text)
        elif isinstance(event, ToolCall):
            self._add_widget(Text(f"usando {event.tool}…", style="dim #6b7f94"), "tool")
        elif isinstance(event, Done):
            self._session_id = event.session_id
            self.query_one("#provider", Static).update(
                Text(f"{event.provider}/{event.model}" if event.model else event.provider)
            )
            self._current_reply = None
            self._current_reply_text = None
            self._set_busy(False)
            self._set_state("idle")
            if self._connected:
                self.query_one("#input", Input).focus()
        elif isinstance(event, Attachment):
            self._add_system(f"imagen disponible: {event.path}")
        elif isinstance(event, ConfirmRequest):
            self._set_state("confirm")
            self._confirm_queue.append(event)
            if self._confirm_task is None or self._confirm_task.done():
                self._confirm_task = asyncio.create_task(self._process_confirms())
        elif isinstance(event, ErrorEvent):
            self._add_system(f"error ({event.code}): {event.message}", style="#ff8a8a")
            self._current_reply = None
            self._current_reply_text = None
            self._set_busy(False)
            self._set_state("idle")
            if self._connected:
                self.query_one("#input", Input).focus()
        elif isinstance(event, StateEvent):
            self._set_state(event.state)
            if event.state == "idle" and self._busy:
                # The server only goes idle once the turn is over: never leave
                # the input locked if the matching done/error was unreadable.
                self._current_reply = None
                self._current_reply_text = None
                self._set_busy(False)
        elif isinstance(event, MoodEvent):
            self.query_one("#core", Core).set_mood(event.emotion)

    async def _process_confirms(self) -> None:
        try:
            while self._confirm_queue and not self._stopping:
                request = self._confirm_queue.popleft()
                approved = await self._ask_confirm(request)
                client = self._client
                if client is not None:
                    with contextlib.suppress(Exception):
                        await client.confirm(request.id, approved)
        finally:
            self._confirm_task = None

    async def _ask_confirm(self, request: ConfirmRequest) -> bool:
        loop = asyncio.get_running_loop()
        future: asyncio.Future[bool] = loop.create_future()

        def _on_dismiss(approved: bool) -> None:
            if not future.done():
                future.set_result(approved)

        screen = ConfirmScreen(request, on_closed=_on_dismiss)
        self.push_screen(screen)
        try:
            return await future
        except asyncio.CancelledError:
            return False

    # ── input and keys ──────────────────────────────────────────────────

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text or self._busy or not self._connected:
            return
        self.query_one("#input", Input).value = ""
        self._add_widget(Text(f"Tú: {text}", style=f"bold {ACCENT}"), "user")
        self._current_reply = None
        self._current_reply_text = None
        self._set_busy(True)
        self._set_state("thinking")
        client = self._client
        if client is None:
            self._add_system("sin conexión")
            self._set_busy(False)
            self._set_state("disconnected")
            return
        try:
            await client.send_chat(text, session_id=self._session_id, language=None)
        except Exception:
            self._add_system("no se pudo enviar el mensaje", style="#ff8a8a")
            self._current_reply = None
            self._current_reply_text = None
            self._set_busy(False)
            self._set_state("idle")

    async def action_clear_transcript(self) -> None:
        transcript = self.query_one("#transcript", VerticalScroll)
        await transcript.remove_children()
        self._current_reply = None
        self._current_reply_text = None
