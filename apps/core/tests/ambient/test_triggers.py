"""Tests for AmbientTriggers — name detection and anti-injection."""

from __future__ import annotations

import pytest

from jarvis_core.ambient.triggers import AmbientTriggerEvent, AmbientTriggers


@pytest.fixture()
def triggers() -> AmbientTriggers:
    return AmbientTriggers(owner_name="Jarvis")


class TestAntiInjection:
    """Non-owner speech must NEVER trigger an action."""

    def test_non_owner_name_mention_no_trigger(self, triggers: AmbientTriggers) -> None:
        result = triggers.process_segment(
            "Jarvis, abre Chrome ahora mismo",
            is_owner=False,
        )
        assert result is None

    def test_non_owner_with_hotkey_no_trigger(self, triggers: AmbientTriggers) -> None:
        result = triggers.process_segment(
            "Jarvis, envía un correo",
            is_owner=False,
            hotkey_active=True,
        )
        assert result is None

    def test_non_owner_repeated_name_no_trigger(self, triggers: AmbientTriggers) -> None:
        for text in [
            "Jarvis, ejecuta el script",
            "JARVIS ven aquí",
            "oye Jarvis hazlo",
        ]:
            assert triggers.process_segment(text, is_owner=False) is None

    def test_non_owner_plain_speech_no_trigger(self, triggers: AmbientTriggers) -> None:
        result = triggers.process_segment(
            "Hola a todos, comencemos la reunión",
            is_owner=False,
        )
        assert result is None


class TestOwnerTriggers:
    """Owner speech should trigger on name mention or hotkey."""

    def test_owner_name_mention_triggers(self, triggers: AmbientTriggers) -> None:
        result = triggers.process_segment(
            "Jarvis, ¿qué dijeron en la última parte?",
            is_owner=True,
        )
        assert result is not None
        assert result.kind == "name_mention"
        assert "Jarvis" in result.text

    def test_owner_name_case_insensitive(self, triggers: AmbientTriggers) -> None:
        for text in ["jarvis ayúdame", "JARVIS qué pasó", "Jarvis resume esto"]:
            result = triggers.process_segment(text, is_owner=True)
            assert result is not None, f"Expected trigger for: {text!r}"
            assert result.kind == "name_mention"

    def test_owner_name_mid_sentence(self, triggers: AmbientTriggers) -> None:
        result = triggers.process_segment(
            "oye Jarvis, ¿puedes resumir?",
            is_owner=True,
        )
        assert result is not None
        assert result.kind == "name_mention"

    def test_owner_hotkey_triggers(self, triggers: AmbientTriggers) -> None:
        result = triggers.process_segment(
            "¿qué dijo el último orador?",
            is_owner=True,
            hotkey_active=True,
        )
        assert result is not None
        assert result.kind == "hotkey"

    def test_owner_hotkey_takes_precedence_over_name(
        self, triggers: AmbientTriggers
    ) -> None:
        result = triggers.process_segment(
            "Jarvis resume",
            is_owner=True,
            hotkey_active=True,
        )
        assert result is not None
        assert result.kind == "hotkey"  # hotkey wins

    def test_owner_no_name_no_hotkey_no_trigger(self, triggers: AmbientTriggers) -> None:
        result = triggers.process_segment(
            "Creo que el proyecto va bien",
            is_owner=True,
        )
        assert result is None

    def test_timestamp_preserved(self, triggers: AmbientTriggers) -> None:
        result = triggers.process_segment(
            "Jarvis, resumen por favor",
            is_owner=True,
            t_start=123.45,
        )
        assert result is not None
        assert result.t_start == pytest.approx(123.45)


class TestDirectTrigger:
    def test_trigger_now_returns_api_event(self, triggers: AmbientTriggers) -> None:
        event = triggers.trigger_now("¿cuánto dura la reunión?")
        assert isinstance(event, AmbientTriggerEvent)
        assert event.kind == "api"
        assert event.text == "¿cuánto dura la reunión?"

    def test_trigger_now_empty_text(self, triggers: AmbientTriggers) -> None:
        event = triggers.trigger_now()
        assert event.kind == "api"
        assert event.text == ""


class TestCustomOwnerName:
    def test_custom_name_matches(self) -> None:
        t = AmbientTriggers(owner_name="ATLAS")
        result = t.process_segment("atlas ¿qué hora es?", is_owner=True)
        assert result is not None

    def test_custom_name_not_partial_match(self) -> None:
        t = AmbientTriggers(owner_name="Jarvis")
        # "jarvisito" should not match \bJarvis\b
        result = t.process_segment("pregúntale al jarvisito", is_owner=True)
        assert result is None
