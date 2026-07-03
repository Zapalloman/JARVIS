"""Tests for ConversationPane streaming-cursor logic.

We only exercise the pure helpers (`_format_streaming_content`). The mount /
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
        # Cursor visible: half-block glyph rendered at the end.
        ("hola", True, ["jarvis", "hola", "▌"], []),
        # Cursor hidden: replaced with a single space (keeps render width stable).
        ("hola", False, ["jarvis", "hola"], ["▌"]),
        # Empty text (just after begin_assistant_message): cursor still rendered.
        ("", True, ["jarvis", "▌"], []),
        # Mid-sentence with punctuation that previously broke things.
        ("76.829,60 dólares", True, ["76.829,60 dólares", "▌"], []),
    ],
)
def test_format_streaming_content(
    text: str,
    cursor_visible: bool,
    expected_contains: list[str],
    expected_excludes: list[str],
) -> None:
    out = ConversationPane._format_streaming_content(text, cursor_visible).plain
    for needle in expected_contains:
        assert needle in out, f"expected {needle!r} in {out!r}"
    for forbidden in expected_excludes:
        assert forbidden not in out, f"expected {forbidden!r} NOT in {out!r}"


def test_jarvis_label_uses_brand_cyan() -> None:
    """The assistant label should render in the brand cyan colour, distinct
    from the amber "tú" label, so the reader can scan the conversation
    visually instead of decoding words."""
    content = ConversationPane._format_streaming_content("ok", cursor_visible=False)
    assert "jarvis" in content.plain
    # The label span carries the brand cyan; check the resolved style spans.
    assert any("#4fc3f7" in str(span.style) for span in content.spans)


def test_hidden_cursor_keeps_render_width_stable() -> None:
    """Visible and hidden variants must end with the same printable length
    so the text doesn't reflow on every blink."""
    visible = ConversationPane._format_streaming_content("ok", cursor_visible=True).plain
    hidden = ConversationPane._format_streaming_content("ok", cursor_visible=False).plain
    # Both end with exactly one "cursor-slot" character (▌ or space).
    assert len(visible) == len(hidden)
    assert visible[-1] == "▌"
    assert hidden[-1] == " "
