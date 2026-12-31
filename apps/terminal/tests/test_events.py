from __future__ import annotations

import json
from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from jarvis_terminal.events import (
    Attachment,
    ConfirmRequest,
    Done,
    ErrorEvent,
    MoodEvent,
    Session,
    StateEvent,
    Token,
    ToolCall,
    parse_event,
)


def _frame(**data: Any) -> str:
    return json.dumps(data)


def test_parse_all_valid_events() -> None:
    assert parse_event(_frame(type="session", session_id="s1")) == Session("s1")
    assert parse_event(_frame(type="token", text="hola")) == Token("hola")
    assert parse_event(_frame(type="tool_call", tool="search")) == ToolCall("search")
    assert parse_event(
        _frame(type="done", session_id="s1", provider="openai", model="gpt")
    ) == Done("s1", "openai", "gpt")
    assert parse_event(_frame(type="attachment", kind="image", path="/v1/media/abc")) == Attachment(
        "image", "/v1/media/abc"
    )
    assert parse_event(_frame(type="error", code="bad_message", message="boom")) == ErrorEvent(
        "bad_message", "boom"
    )
    assert parse_event(_frame(type="state", state="working")) == StateEvent("working")
    assert parse_event(
        _frame(
            type="mood",
            emotion="calm",
            valence=0.2,
            arousal=0.3,
            intensity=0.4,
            source="model",
        )
    ) == MoodEvent("calm", 0.2, 0.3, 0.4, "model")


def test_frozen() -> None:
    event = Token("x")
    with pytest.raises(FrozenInstanceError):
        event.text = "y"  # type: ignore[misc]


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        "123",
        '"text"',
        "null",
        _frame(type="unknown"),
        _frame(type="session"),
        _frame(type="token"),
        _frame(type="tool_call"),
        _frame(type="done", session_id="s", provider="p"),
        _frame(type="attachment", kind="image"),
        _frame(type="confirm_request", id="c", tool="t"),
        _frame(type="confirm_request", id="c", tool="t", sensitivity="confirm"),
        _frame(type="error", code="x"),
        _frame(type="state"),
        _frame(type="mood", emotion="calm", valence=0, arousal=0, source="rules"),
    ],
)
def test_invalid_frames_return_none(raw: str) -> None:
    assert parse_event(raw) is None


def test_state_event_unknown_state_is_none() -> None:
    assert parse_event(_frame(type="state", state="dancing")) is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("emotion", "angry"),
        ("valence", "NaN"),
        ("valence", "Infinity"),
        ("arousal", "-Infinity"),
        ("intensity", float("nan")),
        ("arousal", True),
        ("source", None),
    ],
)
def test_mood_rejects_bad_values(field: str, value: Any) -> None:
    mood: dict[str, Any] = {
        "type": "mood",
        "emotion": "calm",
        "valence": 0.0,
        "arousal": 0.5,
        "intensity": 0.5,
        "source": "rules",
    }
    mood[field] = value
    assert parse_event(json.dumps(mood)) is None


def test_mood_clamps_to_ranges() -> None:
    event = parse_event(
        _frame(
            type="mood",
            emotion="alert",
            valence=4,
            arousal=-2,
            intensity=9,
            source="model",
        )
    )
    assert event == MoodEvent("alert", 1.0, 0.0, 1.0, "model")
    event = parse_event(
        _frame(
            type="mood",
            emotion="alert",
            valence=-4,
            arousal=2,
            intensity=-1,
            source="rules",
        )
    )
    assert event == MoodEvent("alert", -1.0, 1.0, 0.0, "rules")


def test_confirm_request_non_dict_args_becomes_empty() -> None:
    for args in ("nope", 1, None, ["a"]):
        event = parse_event(
            _frame(
                type="confirm_request",
                id="c1",
                tool="run_shell",
                sensitivity="dangerous",
                args=args,
            )
        )
        assert event == ConfirmRequest("c1", "run_shell", "dangerous", {})


def test_done_accepts_null_model_but_requires_the_key() -> None:
    assert parse_event(_frame(type="done", session_id="s", provider="p", model=None)) == Done(
        "s", "p", None
    )
    assert parse_event(_frame(type="done", session_id="s", provider="p", model=3)) is None
