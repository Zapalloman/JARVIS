"""Tests for ConversationPane streaming-cursor logic.

We only exercise the pure helpers (`_format_streaming_markup`). The mount /
asyncio.task lifecycle is integration-tested via the smoke test — driving a
Textual widget without an App is awkward and would test framework plumbing
rather than our logic.
"""

from __future__ import annotations

import pytest

from jarvis_tui.widgets.conversation import ConversationPane


@pytest.mark.parametrize(
    ("text", "cursor_visible", "expected_contains", "expected_excludes"),
    [
        # Cursor visible: half-block glyph rendered dimmed at the end.
        ("hola", True, ["jarvis", "hola", "▌", "[dim]"], []),
        # Cursor hidden: replaced with a single space (keeps render width stable).
        ("hola", False, ["jarvis", "hola"], ["▌"]),
        # Empty text (just after begin_assistant_message): cursor still rendered.
        ("", True, ["jarvis", "▌"], []),
        # Mid-sentence with punctuation that previously broke things.
        ("76.829,60 dólares", True, ["76.829,60 dólares", "▌"], []),
    ],
)
def test_format_streaming_markup(
    text: str,
    cursor_visible: bool,
    expected_contains: list[str],
    expected_excludes: list[str],
) -> None:
    out = ConversationPane._format_streaming_markup(text, cursor_visible)
    for needle in expected_contains:
        assert needle in out, f"expected {needle!r} in {out!r}"
    for forbidden in expected_excludes:
        assert forbidden not in out, f"expected {forbidden!r} NOT in {out!r}"


def test_jarvis_label_uses_brand_cyan() -> None:
    """The assistant label should render in the brand cyan colour, distinct
    from the amber "tú" label, so the reader can scan the conversation
    visually instead of decoding words."""
    out = ConversationPane._format_streaming_markup("ok", cursor_visible=False)
    assert "#4fc3f7" in out
    assert "jarvis" in out


def test_hidden_cursor_keeps_render_width_stable() -> None:
    """Visible and hidden variants must end with the same printable length
    so the text doesn't reflow on every blink."""
    visible = ConversationPane._format_streaming_markup("ok", cursor_visible=True)
    hidden = ConversationPane._format_streaming_markup("ok", cursor_visible=False)
    # Strip the Textual markup tags to compare visible-cell counts.
    import re

    strip = re.compile(r"\[/?[^\]]+\]")
    v_clean = strip.sub("", visible)
    h_clean = strip.sub("", hidden)
    # Both end with exactly one "cursor-slot" character (▌ or space).
    assert len(v_clean) == len(h_clean)
    assert v_clean[-1] == "▌"
    assert h_clean[-1] == " "
