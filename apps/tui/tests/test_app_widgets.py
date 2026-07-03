"""Unit tests for the lightweight TUI widgets that don't need a mounted App.

We exercise the rendering and state-transition logic of the persona widgets
(HeaderTitle, VoiceIndicator animations) in isolation. The async timers
(`set_interval`) are not driven here — those are integration-tested via the
app smoke test.
"""

from __future__ import annotations

import typing
from unittest.mock import MagicMock

import pytest

from jarvis_tui.app import HeaderTitle, ScanlineBar, VoiceIndicator
from jarvis_tui.voice import VoiceState


def _make_header() -> HeaderTitle:
    w = HeaderTitle()
    # Replace the Static.update() with a recorder so we can assert what would
    # be rendered without mounting the widget.
    w.update = MagicMock()  # type: ignore[method-assign]
    return w


class TestHeaderTitle:
    def test_initial_render_uses_first_breath_frame(self) -> None:
        w = _make_header()
        w._redraw()
        # Should call update with the brightest cyan and no suffix.
        rendered = w.update.call_args[0][0]
        # The brand uses spaced-out lettering ("J A R V I S") for the
        # spread-out HUD look — match by the leading glyph + first letter.
        assert HeaderTitle._BASE_TEXT in rendered
        assert HeaderTitle._BREATH_FRAMES[0] in rendered  # brightest cyan
        assert "[dim]" not in rendered  # no suffix yet

    def test_tick_advances_through_all_frames_and_loops(self) -> None:
        w = _make_header()
        seen_colors: list[str] = []
        for _ in range(len(HeaderTitle._BREATH_FRAMES) + 2):
            w._tick()
            rendered = w.update.call_args[0][0]
            for color in HeaderTitle._BREATH_FRAMES:
                if color in rendered:
                    seen_colors.append(color)
                    break
        # All frames must appear at least once.
        assert set(seen_colors) == set(HeaderTitle._BREATH_FRAMES)

    def test_set_suffix_renders_dimmed_provider_hint(self) -> None:
        w = _make_header()
        w.set_suffix("groq-fast")
        rendered = w.update.call_args[0][0]
        assert "groq-fast" in rendered
        assert "[dim]" in rendered
        # Base text still present.
        assert HeaderTitle._BASE_TEXT in rendered

    def test_set_suffix_empty_omits_dim_block(self) -> None:
        w = _make_header()
        w.set_suffix("")
        rendered = w.update.call_args[0][0]
        assert "[dim]" not in rendered


class TestVoiceIndicatorFormatting:
    """The animation task is hard to test directly (asyncio + interval).
    These tests exercise the pure `_format_frame` classmethod so we can
    verify per-state markup without mounting the widget.
    """

    def test_off_renders_empty(self) -> None:
        assert VoiceIndicator._format_frame(VoiceState.OFF, 0) == ""

    def test_listening_cycles_dots(self) -> None:
        frames = [VoiceIndicator._format_frame(VoiceState.LISTENING, i) for i in range(4)]
        # All 4 frames must be distinct → confirms animation actually moves.
        assert len(set(frames)) == 4
        for f in frames:
            assert "mic" in f
            assert "green" in f

    def test_capturing_pulses_dot(self) -> None:
        f0 = VoiceIndicator._format_frame(VoiceState.CAPTURING, 0)
        f1 = VoiceIndicator._format_frame(VoiceState.CAPTURING, 1)
        assert "●" in f0
        assert "○" in f1
        assert "grabando" in f0
        assert "grabando" in f1
        assert "yellow" in f0

    def test_processing_rotates_spinner(self) -> None:
        glyphs = [VoiceIndicator._format_frame(VoiceState.PROCESSING, i) for i in range(4)]
        # All 4 spinner positions must be distinct.
        assert len(set(glyphs)) == 4
        for g in glyphs:
            assert "procesando" in g
            assert "cyan" in g

    def test_speaking_shows_waveform(self) -> None:
        f0 = VoiceIndicator._format_frame(VoiceState.SPEAKING, 0)
        assert "hablando" in f0
        assert "blue" in f0
        # At least one block character must be present (waveform).
        assert any(ch in f0 for ch in "▁▂▃▄▅▆▇")

    @pytest.mark.parametrize(
        "state",
        [
            VoiceState.LISTENING,
            VoiceState.CAPTURING,
            VoiceState.PROCESSING,
            VoiceState.SPEAKING,
        ],
    )
    def test_frame_idx_wraps_safely(self, state: VoiceState) -> None:
        """Out-of-range frame_idx must not raise — uses modulo wrapping
        inside `_format_frame`, so callers don't need to track cycle lengths."""
        big = VoiceIndicator._format_frame(state, 999)
        assert isinstance(big, str)
        assert big  # non-empty for non-OFF states


class TestScanlineBar:
    """`_compose_line` is the pure function powering the animation. We test
    boundary cases here so the asyncio tick loop can stay untested."""

    def test_sweep_fully_off_screen_left_renders_dim_only(self) -> None:
        out = ScanlineBar._compose_line(-ScanlineBar._SWEEP_WIDTH)
        # No bright segment yet.
        assert ScanlineBar._SWEEP_COLOR not in out
        assert ScanlineBar._BASE_COLOR in out

    def test_sweep_fully_on_screen_renders_all_three_segments(self) -> None:
        out = ScanlineBar._compose_line(50)
        # Both dim and bright present.
        assert ScanlineBar._SWEEP_COLOR in out
        assert ScanlineBar._BASE_COLOR in out
        # Bright segment is exactly _SWEEP_WIDTH chars wide.
        assert "━" * ScanlineBar._SWEEP_WIDTH in out

    def test_sweep_partially_off_right_truncates(self) -> None:
        # Position so half the sweep is past the right edge.
        pos = ScanlineBar._LINE_WIDTH - ScanlineBar._SWEEP_WIDTH // 2
        out = ScanlineBar._compose_line(pos)
        # Visible bright width = ceil(SWEEP_WIDTH / 2) since pos is at the
        # midpoint of the sweep relative to the right edge.
        visible = ScanlineBar._SWEEP_WIDTH - ScanlineBar._SWEEP_WIDTH // 2
        assert "━" * visible in out
        # Right-side dim segment is empty (length 0 → no dim wrapper text needed
        # but the wrapper tags still appear; just verify no overflow).
        assert out.count("─") == ScanlineBar._LINE_WIDTH - visible

    def test_initial_pos_produces_non_empty_renderable(self) -> None:
        # The widget starts at -_SWEEP_WIDTH which means no visible bright
        # chars. Composing that position must still return a non-empty
        # string — otherwise Textual's initial layout pass crashes with
        # `NoneType.get_height` (see HeaderTitle regression 2026-05-23).
        initial = ScanlineBar._compose_line(-ScanlineBar._SWEEP_WIDTH)
        assert initial
        assert "─" * ScanlineBar._LINE_WIDTH in initial


# ── markup safety (KI-38: model output with brackets crashed the render) ─────


class TestMarkupSafety:
    """Untrusted text (LLM output, transcripts, exception strings) must never
    be parsed as markup. Two live crashes 2026-07-02 (KI-38): minimax emitted
    ']<]minimax[>[<url>…' and later '[url=…>\\n' — both killed the turn with
    MarkupError. Escaping is NOT enough (both rich's and textual's escape()
    pass '[url=https://x>' through unchanged and Textual's parser still
    rejects it), so untrusted text is wrapped in Content — these tests assert
    the widgets produce Content whose plain text preserves the payload
    verbatim, proving no parser ever saw it."""

    CRASH_PAYLOADS: typing.ClassVar[list[str]] = [
        ">]<]minimax[>[<url>https://www.coingecko.com/en/coins/bitcoin]</invoke>",
        "[url=https://coingecko.com>\n",  # second live crash: found '>\n'
        "El precio es $61,479 [1].",  # citation brackets must render as text
    ]

    def test_message_widget_content_is_not_parsed(self) -> None:
        from textual.content import Content

        from jarvis_tui.widgets.conversation import MessageWidget

        for payload in self.CRASH_PAYLOADS:
            widget = MessageWidget("assistant", payload)
            assert isinstance(widget.content, Content)
            assert payload in widget.content.plain

    def test_streaming_content_is_not_parsed(self) -> None:
        from jarvis_tui.widgets.conversation import ConversationPane

        for payload in self.CRASH_PAYLOADS:
            content = ConversationPane._format_streaming_content(payload, True)
            assert payload in content.plain

    def test_log_drawer_lines_are_not_parsed(self) -> None:
        from jarvis_tui.widgets.log_drawer import LogDrawer

        drawer = LogDrawer()
        for payload in self.CRASH_PAYLOADS:
            drawer.push(f"error: {payload}")
            assert payload in drawer._lines[-1].plain
