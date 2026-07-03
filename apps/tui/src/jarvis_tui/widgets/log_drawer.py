"""LogDrawer — collapsible audit/meta pane at the bottom."""

from __future__ import annotations

from typing import Any

from rich.markup import escape
from textual.app import ComposeResult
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
        self._lines: list[str] = []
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
        # `line` often carries exception text or model output — escape it so a
        # stray `[` renders as text instead of raising MarkupError (KI-38).
        prefix = "[bold cyan]>[/bold cyan] " if highlight else "  "
        self._lines.append(f"{prefix}{escape(line)}")
        # Keep last 50 lines to avoid unbounded growth.
        if len(self._lines) > 50:
            self._lines = self._lines[-50:]
        self.update("\n".join(self._lines))
