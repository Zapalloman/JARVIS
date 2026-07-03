"""LogDrawer — collapsible audit/meta pane at the bottom."""

from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.content import Content
from textual.widgets import Static


class LogDrawer(Static):
    """Collapsible pane showing router metadata and audit entries."""

    DEFAULT_CSS = """
    LogDrawer {
        height: 8;
        background: #0d1117;
        border-top: solid #1c2833;
        padding: 0 2;
        color: #546e7a;
        overflow-y: auto;
        display: none;
    }
    LogDrawer.visible {
        display: block;
    }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._lines: list[Content] = []
        self._visible = False

    def compose(self) -> ComposeResult:
        return iter([])

    def toggle(self) -> None:
        self._visible = not self._visible
        if self._visible:
            self.add_class("visible")
        else:
            self.remove_class("visible")

    @property
    def is_open(self) -> bool:
        return self._visible

    def push(self, line: str, *, highlight: bool = False) -> None:
        # `line` often carries exception text or model output — wrap it in
        # Content so it is never markup-parsed (escaping is insufficient,
        # see conversation.py / KI-38). Only our prefix uses markup.
        prefix = "[bold cyan]>[/bold cyan] " if highlight else "  "
        self._lines.append(Content.from_markup(prefix) + Content(line))
        # Keep last 50 lines to avoid unbounded growth.
        if len(self._lines) > 50:
            self._lines = self._lines[-50:]
        self.update(Content("\n").join(self._lines))
