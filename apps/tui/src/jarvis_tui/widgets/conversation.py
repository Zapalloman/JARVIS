"""ConversationPane — scrollable message history with streaming cursor."""

from __future__ import annotations

import asyncio
from typing import Any

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static

# Blinking cursor shown after the latest streaming chunk so the user can
# tell tokens are still arriving. Half-block looks like a classic terminal
# cursor without stealing focus.
_CURSOR_GLYPH = "▌"
_CURSOR_BLINK_S = 0.45


class MessageWidget(Static):
    """One rendered message bubble (user or assistant)."""

    def __init__(self, role: str, content: str) -> None:
        label = "tú" if role == "user" else "jarvis"
        css_class = f"msg-{role}"
        markup = f"[bold]{label}:[/bold]  {content}"
        super().__init__(markup, classes=css_class)


class ConversationPane(VerticalScroll):
    """Scrollable container that accumulates message widgets."""

    DEFAULT_CSS = """
    ConversationPane {
        height: 1fr;
        background: #0a0e14;
        padding: 1 2;
        scrollbar-color: #263238;
        scrollbar-color-hover: #37474f;
    }
    ConversationPane .msg-user {
        color: #b0bec5;
        margin-bottom: 1;
    }
    ConversationPane .msg-assistant {
        color: #eceff1;
        margin-bottom: 1;
    }
    ConversationPane .msg-error {
        color: #ef9a9a;
        margin-bottom: 1;
    }
    ConversationPane .msg-system {
        color: #ffe082;
        margin-bottom: 1;
    }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._messages: list[MessageWidget] = []
        self._streaming_widget: MessageWidget | None = None
        self._streaming_text: str = ""
        self._cursor_visible: bool = True
        self._cursor_task: asyncio.Task[None] | None = None

    def compose(self) -> ComposeResult:
        return iter([])

    def add_user_message(self, text: str) -> None:
        widget = MessageWidget("user", text)
        self._messages.append(widget)
        self.mount(widget)
        self.scroll_end(animate=False)

    def begin_assistant_message(self) -> None:
        """Start a new (empty) assistant bubble; fill via append_chunk."""
        widget = MessageWidget("assistant", "")
        self._messages.append(widget)
        self._streaming_widget = widget
        self._streaming_text = ""
        self._cursor_visible = True
        self.mount(widget)
        self._render_streaming()
        self.scroll_end(animate=False)
        # Start the blink loop only if there's an event loop running — keeps
        # unit tests that drive the widget without an App from blowing up.
        try:
            self._cursor_task = asyncio.ensure_future(self._blink_cursor())
        except RuntimeError:
            self._cursor_task = None

    def append_chunk(self, chunk: str) -> None:
        if self._streaming_widget is None:
            return
        self._streaming_text += chunk
        self._render_streaming()
        self.scroll_end(animate=False)

    def finish_assistant_message(self) -> None:
        if self._cursor_task is not None:
            self._cursor_task.cancel()
            self._cursor_task = None
        # Final render without the cursor so the bubble looks settled.
        if self._streaming_widget is not None:
            self._streaming_widget.update(f"[bold]jarvis:[/bold]  {self._streaming_text}")
        self._streaming_widget = None
        self._streaming_text = ""
        self._cursor_visible = True  # reset for next turn

    def add_error(self, text: str) -> None:
        widget = Static(f"[bold red]error:[/bold red]  {text}", classes="msg-error")
        self.mount(widget)
        self.scroll_end(animate=False)

    def add_system_message(self, text: str) -> None:
        widget = Static(f"[bold yellow]⚠[/bold yellow]  {text}", classes="msg-system")
        self.mount(widget)
        self.scroll_end(animate=False)

    def clear(self) -> None:
        if self._cursor_task is not None:
            self._cursor_task.cancel()
            self._cursor_task = None
        self._messages.clear()
        self._streaming_widget = None
        self._streaming_text = ""
        self.remove_children()

    # ── streaming render helpers ──────────────────────────────────────

    def _render_streaming(self) -> None:
        if self._streaming_widget is None:
            return
        self._streaming_widget.update(
            self._format_streaming_markup(self._streaming_text, self._cursor_visible)
        )

    @staticmethod
    def _format_streaming_markup(text: str, cursor_visible: bool) -> str:
        """Return the rendered markup for an in-flight assistant message.

        Pure function so the cursor logic can be unit-tested without driving
        an asyncio loop. The space-when-hidden trick keeps the rendered
        width stable so text doesn't reflow on every blink.
        """
        cursor = f"[dim]{_CURSOR_GLYPH}[/dim]" if cursor_visible else " "
        return f"[bold]jarvis:[/bold]  {text}{cursor}"

    async def _blink_cursor(self) -> None:
        try:
            while True:
                await asyncio.sleep(_CURSOR_BLINK_S)
                self._cursor_visible = not self._cursor_visible
                self._render_streaming()
        except asyncio.CancelledError:
            pass
