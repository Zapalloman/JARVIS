"""Tests for the Whisper silence-hallucination filter."""

from __future__ import annotations

import pytest

from jarvis_host.transcript_filter import is_low_confidence, is_whisper_hallucination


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


@pytest.mark.parametrize(
    "text",
    [
        # YouTube outros observed 2026-05-24 over room noise
        "Y nos vemos en el próximo vídeo, ¡hasta la próxima!",
        "nos vemos en el próximo video",
        "¡Hasta la próxima!",
        "¡Hola y gracias!",
    ],
)
def test_detects_youtube_outro_hallucinations(text: str) -> None:
    assert is_whisper_hallucination(text) is True, f"expected True for {text!r}"


class TestConfidenceGate:
    """The generic, phrase-independent hallucination guard."""

    def test_high_no_speech_prob_is_rejected(self) -> None:
        assert is_low_confidence(no_speech_prob=0.85, avg_logprob=-0.3) is True

    def test_very_low_logprob_is_rejected(self) -> None:
        assert is_low_confidence(no_speech_prob=0.2, avg_logprob=-1.4) is True

    def test_confident_speech_is_kept(self) -> None:
        # Real utterance: low no-speech prob, healthy log-prob.
        assert is_low_confidence(no_speech_prob=0.15, avg_logprob=-0.35) is False

    def test_missing_signals_never_drop(self) -> None:
        # Engines that don't report confidence (e.g. Groq) must not be gated.
        assert is_low_confidence(no_speech_prob=None, avg_logprob=None) is False

    def test_either_signal_alone_triggers(self) -> None:
        # Stricter than Whisper's internal AND-gate: either is enough.
        assert is_low_confidence(no_speech_prob=0.7, avg_logprob=None) is True
        assert is_low_confidence(no_speech_prob=None, avg_logprob=-1.2) is True
