"""Tests for the Whisper silence-hallucination filter."""

from __future__ import annotations

import pytest

from jarvis_host.transcript_filter import is_whisper_hallucination


@pytest.mark.parametrize(
    "text",
    [
        # Exact strings observed in /tmp/jarvis-tui.log on 2026-05-23
        "Subtítulos por la comunidad de Amara.org",
        "Subtítulos realizados por la comunidad de Amara.org",
        # Common variants
        "subtítulos por la comunidad de amara.org",  # lowercase
        "  Subtítulos por la comunidad de Amara.org  ",  # padded
        "Subtitles by the Amara.org community",
        "Subtítulo y traducción por Amara.org",
        # YouTube training-data leaks
        "¡Suscríbete al canal!",
        "Thanks for watching!",
        "Thank you for watching",
        "Gracias por ver",
    ],
)
def test_detects_known_hallucinations(text: str) -> None:
    assert is_whisper_hallucination(text) is True, f"expected True for {text!r}"


@pytest.mark.parametrize(
    "text",
    [
        # Legitimate user speech that mentions related words
        "hola Jarvis",
        "dame el precio del Bitcoin",
        "¿qué hora es?",
        "busca noticias sobre SpaceX",
        "agéndame una reunión para mañana",
        # Edge cases that should NOT match
        "",
        "ok",
        "amara es un nombre bonito",  # mentions amara but no full pattern
        "gracias",  # short, not the full phrase
    ],
)
def test_does_not_match_legitimate_speech(text: str) -> None:
    assert is_whisper_hallucination(text) is False, f"expected False for {text!r}"
