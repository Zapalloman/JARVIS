"""ES/EN stopword language guess (Phase 4.2.1)."""

from __future__ import annotations

import pytest

from jarvis_core.stt.language import guess_language_es_en


@pytest.mark.parametrize(
    "text",
    [
        "Please tell me three interesting facts about Mars",
        "What time is it right now",
        "Good evening, could you open the garage",
        "Search the web for the latest news",
    ],
)
def test_english_phrases(text: str) -> None:
    assert guess_language_es_en(text) == "en"


@pytest.mark.parametrize(
    "text",
    [
        "Hola, ¿qué hora es?",
        "Dime el tiempo para mañana por favor",
        "que hora es",  # no accents (STT often drops them)
        "Busca el precio del bitcoin",
    ],
)
def test_spanish_phrases(text: str) -> None:
    assert guess_language_es_en(text) == "es"


def test_accented_chars_force_spanish() -> None:
    assert guess_language_es_en("¿Mars?") == "es"


def test_tie_falls_back_to_default() -> None:
    assert guess_language_es_en("") == "es"
    assert guess_language_es_en("bitcoin", default="en") == "en"
    assert guess_language_es_en("Jarvis") == "es"
