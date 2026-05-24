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
