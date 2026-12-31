"""Tests for hidden mood tag extraction and fallback moods."""

from __future__ import annotations

import math
from collections.abc import Sequence

import pytest

from jarvis_core.mood import (
    DEFAULTS,
    EMOTIONS,
    Mood,
    MoodStreamFilter,
    extract_mood,
    fallback_mood,
    parse_tag,
)


def _run_stream(chunks: Sequence[str]) -> tuple[str, Mood | None, bool]:
    stream = MoodStreamFilter()
    parts = [stream.feed(chunk) for chunk in chunks]
    parts.append(stream.flush())
    return "".join(parts), stream.mood, stream.decided


def _chunkings(text: str) -> list[list[str]]:
    chunkings: list[list[str]] = [list(text)]
    chunkings.extend([text[:i], text[i:]] for i in range(len(text) + 1))
    chunkings.extend(
        [text[:i], text[i:j], text[j:]]
        for i in range(len(text) + 1)
        for j in range(i, len(text) + 1)
    )
    return chunkings


def test_emotions_and_defaults_have_expected_values() -> None:
    assert EMOTIONS == (
        "calm",
        "pleased",
        "amused",
        "focused",
        "curious",
        "concerned",
        "alert",
        "apologetic",
    )
    assert DEFAULTS["calm"] == (0.2, 0.15, 0.3)
    assert DEFAULTS["pleased"] == (0.6, 0.4, 0.4)
    assert DEFAULTS["amused"] == (0.45, 0.35, 0.4)
    assert DEFAULTS["focused"] == (0.1, 0.6, 0.4)
    assert DEFAULTS["curious"] == (0.35, 0.5, 0.4)
    assert DEFAULTS["concerned"] == (-0.4, 0.4, 0.4)
    assert DEFAULTS["alert"] == (-0.1, 0.85, 0.5)
    assert DEFAULTS["apologetic"] == (-0.3, 0.1, 0.35)


def test_parse_tag_defaults_and_explicit_numbers() -> None:
    mood = parse_tag("mood amused")
    assert mood == Mood("amused", 0.45, 0.35, 0.4, "model")

    full = parse_tag("mood amused 0.4 0.3 0.5")
    assert full == Mood("amused", 0.4, 0.3, 0.5, "model")

    partial = parse_tag("mood curious 0.7")
    assert partial == Mood("curious", 0.7, 0.5, 0.4, "model")


def test_parse_tag_case_and_whitespace_insensitive() -> None:
    mood = parse_tag("  MOOD\tAmUsEd   0.4   0.3   0.5  ")
    assert mood == Mood("amused", 0.4, 0.3, 0.5, "model")


def test_parse_tag_clamps_values() -> None:
    mood = parse_tag("mood alert 3 -2 9")
    assert mood is not None
    assert mood.valence == 1.0
    assert mood.arousal == 0.0
    assert mood.intensity == 1.0


def test_mood_constructor_clamps_values() -> None:
    mood = Mood("calm", 4.0, -3.0, 2.0, "model")
    assert mood.valence == 1.0
    assert mood.arousal == 0.0
    assert mood.intensity == 1.0


def test_parse_tag_rejects_bad_input() -> None:
    assert parse_tag("mood furious 0.1 0.2 0.3") is None
    assert parse_tag("mood amused nan") is None
    assert parse_tag("mood amused inf") is None
    assert parse_tag("mood amused -inf") is None
    assert parse_tag("mood amused 1e999") is None
    assert parse_tag("mood amused abc") is None
    assert parse_tag("mood amused 0.1 0.2 0.3 0.4") is None
    assert parse_tag("mood") is None
    assert parse_tag("") is None
    assert parse_tag("other amused") is None
    for token in ("NaN", "Infinity", "--1", "1_0", "0x10", "1,2"):
        assert parse_tag(f"mood calm {token}") is None
    assert parse_tag("mood calm ") == Mood("calm", 0.2, 0.15, 0.3, "model")


def test_to_event_rounds_and_has_type() -> None:
    mood = Mood("curious", 0.4567, 0.5067, 0.4044, "model")
    event = mood.to_event()
    assert event == {
        "type": "mood",
        "emotion": "curious",
        "valence": 0.46,
        "arousal": 0.51,
        "intensity": 0.4,
        "source": "model",
    }
    assert isinstance(event["valence"], float)
    assert isinstance(event["arousal"], float)
    assert isinstance(event["intensity"], float)


def test_fallback_mood_priority() -> None:
    error = fallback_mood(error=True, confirm=True, tool=True)
    assert error == Mood("apologetic", -0.3, 0.1, 0.35, "rules")

    confirm = fallback_mood(confirm=True, tool=True)
    assert confirm == Mood("alert", -0.1, 0.85, 0.5, "rules")

    tool = fallback_mood(tool=True)
    assert tool == Mood("focused", 0.1, 0.6, 0.4, "rules")

    calm = fallback_mood()
    assert calm == Mood("calm", 0.2, 0.15, 0.3, "rules")


def test_extract_leading_tag_and_whitespace() -> None:
    clean, mood = extract_mood("  [[mood calm]] Sí, señor.")
    assert clean == "Sí, señor."
    assert mood == Mood("calm", 0.2, 0.15, 0.3, "model")


def test_extract_leading_tag_strips_following_whitespace_across_newlines() -> None:
    clean, mood = extract_mood("[[mood amused 0.4 0.3 0.5]]\n\n  Lo sospechaba.")
    assert clean == "Lo sospechaba."
    assert mood == Mood("amused", 0.4, 0.3, 0.5, "model")


def test_extract_midstream_tag_removed_without_setting_mood() -> None:
    clean, mood = extract_mood("Hola [[mood alert 1 1 1]] señor")
    assert clean == "Hola  señor"
    assert mood is None


def test_extract_removes_second_leading_looking_tag() -> None:
    clean, mood = extract_mood("[[mood calm]][[mood alert]]Ok")
    assert clean == "Ok"
    assert mood == Mood("calm", 0.2, 0.15, 0.3, "model")


def test_extract_removes_all_tags_after_leading() -> None:
    clean, mood = extract_mood("[[mood calm]] Uno [[mood alert]] dos [[mood amused 1 1 1]] tres")
    assert clean == "Uno  dos  tres"
    assert mood == Mood("calm", 0.2, 0.15, 0.3, "model")


def test_extract_leading_malformed_tag_removed_without_mood() -> None:
    clean, mood = extract_mood("[[mood ???]] Hola")
    assert clean == "Hola"
    assert mood is None


def test_extract_leading_unknown_emotion_removed_without_mood() -> None:
    clean, mood = extract_mood("[[mood furious 0.1 0.2 0.3]] Hola")
    assert clean == "Hola"
    assert mood is None


def test_extract_leading_uppercase_keyword_and_emotion() -> None:
    clean, mood = extract_mood("[[MOOD Amused 0.4]] Hola")
    assert clean == "Hola"
    assert mood == Mood("amused", 0.4, 0.35, 0.4, "model")


def test_extract_text_without_tags_is_unchanged() -> None:
    for text in ("Ver [[nota]] aquí", "Hola", "", "  espacios  ", "[single]", "[[[triple]]]"):
        clean, mood = extract_mood(text)
        assert clean == text
        assert mood is None


def test_extract_non_mood_bracket_near_start_is_unchanged() -> None:
    clean, mood = extract_mood("[[nota]] Hola")
    assert clean == "[[nota]] Hola"
    assert mood is None


def test_extract_unclosed_leading_tag_is_dropped() -> None:
    # A reply cut off inside its tag (seen live: max_tokens) must not show it.
    clean, mood = extract_mood("[[mood calm")
    assert clean == ""
    assert mood is None
    assert extract_mood("[[mood") == ("", None)
    assert extract_mood("[[mo") == ("[[mo", None)


def test_extract_tag_of_exactly_eighty_chars_is_recognized() -> None:
    tag = "[[mood amused " + " " * 61 + "0.4]]"
    assert len(tag) == 80
    clean, mood = extract_mood(tag + " Hola")
    assert clean == "Hola"
    assert mood == Mood("amused", 0.4, 0.35, 0.4, "model")


def test_extract_tag_over_eighty_chars_is_plain_text() -> None:
    tag = "[[mood amused " + " " * 62 + "0.4]]"
    assert len(tag) == 81
    clean, mood = extract_mood(tag + " Hola")
    assert clean == tag + " Hola"
    assert mood is None


def test_extract_malformed_leading_tag_followed_by_other_brackets() -> None:
    clean, mood = extract_mood("[[mood ???]] [[nota]] Hola")
    assert clean == "[[nota]] Hola"
    assert mood is None


@pytest.mark.parametrize(
    "sample",
    [
        "",
        "Hola señor.",
        "  [[mood calm]] Sí, señor.",
        "[[mood amused 0.4 0.3 0.5]] Lo sospechaba.",
        "[[MOOD Alert 3 -2 9]] Atento.",
        "Hola [[mood alert 1 1 1]] señor",
        "[[mood calm]][[mood alert]]Ok",
        "[[mood ???]] Hola",
        "Ver [[nota]] aquí",
        "  Hola [[mood curious 0.2]] mundo",
        "[[mood amused]] Lo sospechaba.",
        "[[mood calm]] [[mood alert]]  Ok",
        "[[mood",
        "  [[mood calm",
        "[[mood calm]]",
        "[",
        "[[",
        "[[m",
        "[[moodx]] hola",
        "[[moody]]",
        "[[mood " + "a" * 73,
        "  " + "[[mood " + "a" * 73,
        "[[mood amused " + " " * 61 + "0.4]]",
        "[[mood amused " + " " * 62 + "0.4]]",
        "x [[mood calm]] y [[mood alert 1 1 1]] z",
        "x [[[mood calm]] y",
        "[[mood calm]]\n\nHola",
        "[[mood\namused\t0.1\t0.2\t0.3]]Hi",
        "Hola [",
        "Hola [[mo",
        "[[ mood calm ]] Sí, señor.",
        "**[[mood amused 0.4]]** Lo sospechaba.",
        "`[[mood calm]]` Hola",
        "Hola **[[mood alert 1 1 1]]** señor",
        "**Nota:** sin etiqueta",
        "*[[mood calm]]",
        "**[[mood calm]]*",
        "*_[[mood calm]]_* hola",
        "Hola *",
    ],
)
def test_stream_matches_extract_for_every_chunking(sample: str) -> None:
    expected_clean, expected_mood = extract_mood(sample)
    for chunks in _chunkings(sample):
        clean, mood, decided = _run_stream(chunks)
        assert clean == expected_clean
        assert mood == expected_mood
        assert decided is True


def test_stream_one_char_at_a_time_example() -> None:
    stream = MoodStreamFilter()
    chunks = ["[", "[mo", "od amu", "sed 0.4]", "] Lo sospechaba."]
    output = "".join(stream.feed(chunk) for chunk in chunks) + stream.flush()
    assert output == "Lo sospechaba."
    assert stream.mood == Mood("amused", 0.4, 0.35, 0.4, "model")
    assert stream.decided is True


def test_stream_holds_leading_possible_tag_then_releases() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("  [[mo") == ""
    assert stream.decided is False
    assert stream.mood is None
    assert stream.feed("x") == "  [[mox"
    assert stream.decided is True
    assert stream.mood is None


def test_stream_emits_immediately_when_leading_text_is_not_a_tag() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("Hola") == "Hola"
    assert stream.decided is True
    assert stream.mood is None


def test_stream_holds_leading_whitespace_until_decided() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("   ") == ""
    assert stream.decided is False
    assert stream.feed("Hola") == "   Hola"
    assert stream.decided is True


def test_stream_midstream_holds_only_possible_tag_prefix() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("Hola ") == "Hola "
    assert stream.decided is True
    assert stream.feed("[[") == ""
    assert stream.feed("n") == "[[n"
    assert stream.feed("ota]] fin") == "ota]] fin"
    assert stream.mood is None


def test_stream_midstream_releases_possible_tag_when_ruled_out() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("Ver ") == "Ver "
    assert stream.feed("[[mo") == ""
    assert stream.feed("x") == "[[mox"
    assert stream.feed(" fin") == " fin"


def test_stream_midstream_parses_and_removes_tag() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("Hola [[mo") == "Hola "
    assert stream.feed("od alert 1 1 1]] señor") == " señor"
    assert stream.mood is None
    assert stream.decided is True


def test_stream_midstream_holds_trailing_single_bracket() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("Hola [") == "Hola "
    assert stream.feed("x") == "[x"
    assert stream.flush() == ""


def test_stream_safety_cap_leading_releases_plain_text() -> None:
    stream = MoodStreamFilter()
    candidate = "[[mood " + "a" * 73
    assert len(candidate) == 80
    assert stream.feed(candidate) == candidate
    assert stream.mood is None
    assert stream.decided is True


def test_stream_safety_cap_midstream_releases_plain_text() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("Hola ") == "Hola "
    candidate = "[[mood " + "a" * 73
    assert stream.feed(candidate) == candidate
    assert stream.mood is None


def test_stream_decided_becomes_true_when_leading_tag_parsed() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("[[mood calm]]") == ""
    assert stream.decided is True
    assert stream.mood == Mood("calm", 0.2, 0.15, 0.3, "model")
    assert stream.feed(" Hola") == "Hola"


def test_stream_decided_becomes_true_when_leading_tag_malformed() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("[[mood ???]]") == ""
    assert stream.decided is True
    assert stream.mood is None
    assert stream.feed(" Hola") == "Hola"


def test_stream_flush_always_sets_decided_and_drops_cut_tag() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("  [[mood calm") == ""
    assert stream.decided is False
    assert stream.flush() == ""
    assert stream.decided is True
    assert stream.mood is None


def test_stream_flush_drops_midstream_incomplete_tag() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("Hola [[mood calm") == "Hola "
    assert stream.flush() == ""
    assert stream.mood is None


def test_stream_flush_after_leading_tag_discards_trailing_whitespace() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("[[mood calm]]   ") == ""
    assert stream.mood == Mood("calm", 0.2, 0.15, 0.3, "model")
    assert stream.flush() == ""


def test_stream_filter_does_not_mutate_clean_numbers() -> None:
    text = "[[mood pleased 0.123 0.456 0.789]] Total: 123.456"
    clean, mood, _ = _run_stream([text])
    assert clean == "Total: 123.456"
    assert mood == Mood("pleased", 0.123, 0.456, 0.789, "model")


def test_parse_tag_accepts_scientific_notation_and_finite_values() -> None:
    mood = parse_tag("mood calm 1e-1 -2.5e-1 .5")
    assert mood == Mood("calm", 0.1, 0.0, 0.5, "model")
    assert mood is not None
    assert math.isfinite(mood.valence)


def test_space_inside_brackets_is_still_a_tag() -> None:
    clean, mood = extract_mood("[[ mood calm ]] Sí, señor.")
    assert clean == "Sí, señor."
    assert mood == Mood("calm", 0.2, 0.15, 0.3, "model")


def test_markdown_wrapped_leading_tag_is_stripped_with_its_wrapper() -> None:
    clean, mood = extract_mood("**[[mood amused 0.4]]** Lo sospechaba.")
    assert clean == "Lo sospechaba."
    assert mood == Mood("amused", 0.4, 0.35, 0.4, "model")
    assert extract_mood("`[[mood calm]]` Hola")[0] == "Hola"


def test_markdown_wrapped_midstream_tag_is_removed_and_ignored() -> None:
    clean, mood = extract_mood("Hola **[[mood alert 1 1 1]]** señor")
    assert clean == "Hola  señor"
    assert mood is None


def test_wrapped_tag_at_end_of_stream_is_still_removed() -> None:
    assert extract_mood("**[[mood calm]]*") == ("", Mood("calm", 0.2, 0.15, 0.3, "model"))
    assert extract_mood("Ok **[[mood calm]]") == ("Ok ", None)


def test_mixed_wrappers_are_not_a_tag_wrapper() -> None:
    clean, mood = extract_mood("*_[[mood calm]]_* hola")
    assert "[[mood" not in clean
    assert mood is None


def test_markdown_without_tag_is_unchanged_and_not_held() -> None:
    stream = MoodStreamFilter()
    assert stream.feed("**Nota:** sin etiqueta") == "**Nota:** sin etiqueta"
    assert stream.decided is True
