"""ConversationPane — scrollable message history."""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static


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
        self.mount(widget)
        self.scroll_end(animate=False)

    def append_chunk(self, chunk: str) -> None:
        if self._streaming_widget is None:
            return
        self._streaming_text += chunk
        markup = f"[bold]jarvis:[/bold]  {self._streaming_text}"
        self._streaming_widget.update(markup)
        self.scroll_end(animate=False)

    def finish_assistant_message(self) -> None:
        self._streaming_widget = None
        self._streaming_text = ""

    def add_error(self, text: str) -> None:
        widget = Static(f"[bold red]error:[/bold red]  {text}", classes="msg-error")
        self.mount(widget)
        self.scroll_end(animate=False)

    def add_system_message(self, text: str) -> None:
        widget = Static(f"[bold yellow]⚠[/bold yellow]  {text}", classes="msg-system")
        self.mount(widget)
        self.scroll_end(animate=False)

    def clear(self) -> None:
        self._messages.clear()
        self._streaming_widget = None
        self._streaming_text = ""
        self.remove_children()
