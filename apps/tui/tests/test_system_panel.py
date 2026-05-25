"""Tests for the SystemPanel HUD widget.

The widget itself is mostly setters + a single render method. We exercise
the pure `_format_panel` classmethod so the markup composition can be
verified without mounting an App.
"""

from __future__ import annotations

from jarvis_tui.voice import VoiceState
from jarvis_tui.widgets.system_panel import SystemPanel


def _render(**kwargs):  # type: ignore[no-untyped-def]
    """Render with sensible defaults so each test only overrides what matters."""
    base = {
        "provider": "groq-fast",
        "model": "llama-4-scout",
        "voice": VoiceState.OFF,
        "tools": [],
        "classification": "standard/technical-public",
        "mode": "chat",
        "tokens": 14,
        "session_id": "abc12345",
        "token_history": [],
        "cost_usd": 0.0,
    }
    base.update(kwargs)
    return SystemPanel._format_panel(**base)


def test_renders_three_sections() -> None:
    out = _render()
    assert "SISTEMA" in out
    assert "RUTEO" in out
    assert "HERRAMIENTAS" in out


def test_provider_and_model_shown() -> None:
    out = _render(provider="moonshot-kimi", model="kimi-k2.6")
    assert "moonshot-kimi" in out
    assert "kimi-k2.6" in out


def test_voice_state_off_shown_dim() -> None:
    out = _render(voice=VoiceState.OFF)
    assert "apagado" in out
    assert "#455a64" in out  # dim grey


def test_voice_state_capturing_shown_bold() -> None:
    out = _render(voice=VoiceState.CAPTURING)
    assert "captura" in out
    assert "bold" in out


def test_tools_listed_with_marker_glyph() -> None:
    out = _render(tools=["get_time", "recall", "file_write"])
    for t in ["get_time", "recall", "file_write"]:
        assert t in out
    # Marker glyph in front of each entry.
    assert out.count("⊙") >= 3


def test_no_tools_shows_placeholder() -> None:
    out = _render(tools=[])
    assert "ninguna registrada" in out


def test_session_id_truncated_to_8_chars() -> None:
    panel = SystemPanel()
    panel.set_session("a06638f9deadbeef")
    assert panel._session_id == "a06638f9"
    assert len(panel._session_id) == 8


def test_long_model_name_truncated() -> None:
    panel = SystemPanel()
    panel.set_provider("groq", model="llama-4-scout-17b-16e-instruct-tool-use-preview")
    assert len(panel._model) <= 24
    # Truncation marker visible.
    assert panel._model.endswith("…")


def test_tokens_none_renders_dash() -> None:
    out = _render(tokens=None)
    # The label "tokens" should be followed by a "—" placeholder.
    assert "tokens" in out
    assert "—" in out


def test_classification_and_mode_appear_in_routing_section() -> None:
    out = _render(classification="hard/technical-public", mode="realtime")
    assert "hard/technical-public" in out
    assert "realtime" in out


def test_sparkline_appears_with_token_history() -> None:
    out = _render(token_history=[10, 200, 50, 400])
    assert "turnos" in out
    # The largest value maps to the tallest block, the smallest to the lowest.
    assert "█" in out  # peak (400)
    assert "▁" in out  # trough (10)


def test_sparkline_omitted_when_no_history() -> None:
    assert "turnos" not in _render(token_history=[])


def test_sparkline_handles_all_zero_history() -> None:
    # No division-by-zero when every turn reported 0 tokens.
    out = _render(token_history=[0, 0, 0])
    assert "turnos" in out


def test_cost_shown_with_four_decimals_when_sub_cent() -> None:
    out = _render(cost_usd=0.0023)
    assert "$0.0023" in out


def test_cost_shown_with_two_decimals_when_over_a_cent() -> None:
    out = _render(cost_usd=1.5)
    assert "$1.50" in out


def test_set_turn_accumulates_cost_for_priced_model() -> None:
    panel = SystemPanel()
    panel.set_provider("openrouter", model="deepseek-v4-flash")  # priced > 0
    panel.set_turn(classification="hard", mode="chat", tokens=1000)
    panel.set_turn(classification="hard", mode="chat", tokens=1000)
    # 2 x 1000 tokens x $0.0004/1k = $0.0008.
    assert round(panel._cost_usd, 4) == 0.0008
    assert list(panel._token_history) == [1000, 1000]


def test_set_turn_is_free_for_groq_models() -> None:
    panel = SystemPanel()
    panel.set_provider("groq", model="llama-4-scout-17b")
    panel.set_turn(classification="trivial", mode="chat", tokens=5000)
    assert panel._cost_usd == 0.0
