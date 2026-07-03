"""ConversationPane — scrollable message history with streaming cursor."""

from __future__ import annotations

import asyncio
from typing import Any

from textual.app import ComposeResult
from textual.containers import VerticalScroll

# Untrusted text (LLM output, transcripts, exception strings) is wrapped in
# Content() so it is NEVER parsed as markup. Escaping is not enough: both
# rich.markup.escape and textual.markup.escape pass strings like
# "[url=https://x>\n" through unchanged, and Textual's parser then dies with
# MarkupError — the two live crashes of KI-38. Markup is reserved for our own
# literal labels via Content.from_markup.
from textual.content import Content
from textual.widgets import Static

# Blinking cursor shown after the latest streaming chunk so the user can
# tell tokens are still arriving. Half-block looks like a classic terminal
# cursor without stealing focus.
_CURSOR_GLYPH = "▌"
_CURSOR_BLINK_S = 0.45


# Speaker label colors — distinct so the eye can scan the conversation at a
# glance instead of decoding the word each time. Amber for the human turn,
# cyan for the assistant matches the rest of the persona's MCU palette.
_USER_LABEL = "[bold #ffb74d]tú[/bold #ffb74d]"
_ASSISTANT_LABEL = "[bold #4fc3f7]jarvis[/bold #4fc3f7]"


class MessageWidget(Static):
    """One rendered message bubble (user or assistant).

    *content* is untrusted (user input, transcripts, LLM output) and is
    wrapped in Content so it renders as literal text: a stray ``[`` — model
    artifacts, "[1]" citations — must never reach the markup parser (KI-38).
    """

    def __init__(self, role: str, content: str) -> None:
        label = _USER_LABEL if role == "user" else _ASSISTANT_LABEL
        css_class = f"msg-{role}"
        super().__init__(Content.from_markup(f"{label}   ") + Content(content), classes=css_class)


# The neural orb above is now the visual presence, so the empty-state hint
# here is intentionally compact — just a one-line nudge.
_SPLASH_TEXT = (
    "[dim #546e7a]esperando instrucciones, señor   ·   "
    '"¿qué hora es?"   ·   ctrl+v para voz[/dim #546e7a]'
)


class ConversationPane(VerticalScroll):
    """Scrollable container that accumulates message widgets.

    Wrapped in a rounded cyan border with the title "conversación" so the
    main panel is always visible at rest (without an active animation).
    When empty, shows an ASCII splash with suggestion prompts so the
    screen never looks dead.
    """

    DEFAULT_CSS = """
    ConversationPane {
        height: 1fr;
        background: #0a0e14;
        padding: 1 2;
        border: round #1c2833;
        scrollbar-color: #263238;
        scrollbar-color-hover: #37474f;
    }
    ConversationPane:focus {
        border: round #4fc3f7;
    }
    ConversationPane .msg-user {
        color: #cfd8dc;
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
    ConversationPane .splash {
        color: #546e7a;
        height: auto;
        content-align: center middle;
    }
    """

    BORDER_TITLE = "conversación"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._messages: list[MessageWidget] = []
        self._streaming_widget: MessageWidget | None = None
        self._streaming_text: str = ""
        self._cursor_visible: bool = True
        self._cursor_task: asyncio.Task[None] | None = None
        self._splash: Static | None = None

    def compose(self) -> ComposeResult:
        return iter([])

    def on_mount(self) -> None:
        # Splash is shown until the first real message arrives; it gives the
        # empty pane visible content so the panel doesn't look broken.
        self._splash = Static(_SPLASH_TEXT, classes="splash")
        self.mount(self._splash)

    def _hide_splash(self) -> None:
        if self._splash is not None:
            self._splash.remove()
            self._splash = None

    def add_user_message(self, text: str) -> None:
        self._hide_splash()
        widget = MessageWidget("user", text)
        self._messages.append(widget)
        self.mount(widget)
        self.scroll_end(animate=False)

    def begin_assistant_message(self) -> None:
        """Start a new (empty) assistant bubble; fill via append_chunk."""
        self._hide_splash()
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
            self._streaming_widget.update(
                Content.from_markup(f"{_ASSISTANT_LABEL}   ") + Content(self._streaming_text)
            )
        self._streaming_widget = None
        self._streaming_text = ""
        self._cursor_visible = True  # reset for next turn

    def add_error(self, text: str) -> None:
        self._hide_splash()
        content = Content.from_markup("[bold red]error:[/bold red]  ") + Content(text)
        widget = Static(content, classes="msg-error")
        self.mount(widget)
        self.scroll_end(animate=False)

    def add_system_message(self, text: str) -> None:
        self._hide_splash()
        content = Content.from_markup("[bold yellow]⚠[/bold yellow]  ") + Content(text)
        widget = Static(content, classes="msg-system")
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
        # Re-show the splash so the freshly-cleared pane is never empty-looking.
        self._splash = Static(_SPLASH_TEXT, classes="splash")
        self.mount(self._splash)

    # ── streaming render helpers ──────────────────────────────────────

    def _render_streaming(self) -> None:
        if self._streaming_widget is None:
            return
        self._streaming_widget.update(
            self._format_streaming_content(self._streaming_text, self._cursor_visible)
        )

    @staticmethod
    def _format_streaming_content(text: str, cursor_visible: bool) -> Content:
        """Return the rendered content for an in-flight assistant message.

        Pure function so the cursor logic can be unit-tested without driving
        an asyncio loop. The space-when-hidden trick keeps the rendered
        width stable so text doesn't reflow on every blink. *text* is model
        output — plain Content, never markup-parsed (KI-38).
        """
        cursor = f"[dim]{_CURSOR_GLYPH}[/dim]" if cursor_visible else " "
        return (
            Content.from_markup(f"{_ASSISTANT_LABEL}   ")
            + Content(text)
            + Content.from_markup(cursor)
        )

    async def _blink_cursor(self) -> None:
        try:
            while True:
                await asyncio.sleep(_CURSOR_BLINK_S)
                self._cursor_visible = not self._cursor_visible
                self._render_streaming()
        except asyncio.CancelledError:
            pass
