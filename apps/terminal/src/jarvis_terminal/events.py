"""Server→client events of the Jarvis core WebSocket protocol.

Parsing is deliberately strict: malformed or unknown messages are dropped
(``None``) rather than guessed at, and every field that reaches the UI is a
plain value, never markup.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

EMOTIONS: frozenset[str] = frozenset(
    {
        "calm",
        "pleased",
        "amused",
        "focused",
        "curious",
        "concerned",
        "alert",
        "apologetic",
    }
)

STATES: frozenset[str] = frozenset({"thinking", "working", "confirm", "idle"})


@dataclass(frozen=True)
class Session:
    session_id: str


@dataclass(frozen=True)
class Token:
    text: str


@dataclass(frozen=True)
class ToolCall:
    tool: str


@dataclass(frozen=True)
class Done:
    session_id: str
    provider: str
    model: str | None  # null when the provider's default model was used


@dataclass(frozen=True)
class Attachment:
    kind: str
    path: str


@dataclass(frozen=True)
class ConfirmRequest:
    id: str
    tool: str
    sensitivity: str
    args: dict[str, Any]


@dataclass(frozen=True)
class ErrorEvent:
    code: str
    message: str


@dataclass(frozen=True)
class StateEvent:
    state: str


@dataclass(frozen=True)
class MoodEvent:
    emotion: str
    valence: float
    arousal: float
    intensity: float
    source: str


type Event = (
    Session
    | Token
    | ToolCall
    | Done
    | Attachment
    | ConfirmRequest
    | ErrorEvent
    | StateEvent
    | MoodEvent
)


def _required_str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _number(data: dict[str, Any], key: str) -> float | None:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def parse_event(raw: str) -> Event | None:
    """Parse one raw server frame, returning ``None`` if it is not valid."""
    try:
        data: Any = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None

    kind = data.get("type")
    if not isinstance(kind, str):
        return None

    if kind == "session":
        session_id = _required_str(data, "session_id")
        return Session(session_id) if session_id is not None else None

    if kind == "token":
        text = _required_str(data, "text")
        return Token(text) if text is not None else None

    if kind == "tool_call":
        tool = _required_str(data, "tool")
        return ToolCall(tool) if tool is not None else None

    if kind == "done":
        session_id = _required_str(data, "session_id")
        provider = _required_str(data, "provider")
        raw_model = data.get("model", ...)
        if session_id is None or provider is None:
            return None
        if raw_model is not None and not isinstance(raw_model, str):
            return None
        return Done(session_id, provider, raw_model)

    if kind == "attachment":
        attachment_kind = _required_str(data, "kind")
        path = _required_str(data, "path")
        if attachment_kind is None or path is None:
            return None
        return Attachment(attachment_kind, path)

    if kind == "confirm_request":
        request_id = _required_str(data, "id")
        tool = _required_str(data, "tool")
        sensitivity = _required_str(data, "sensitivity")
        if request_id is None or tool is None or sensitivity is None or "args" not in data:
            return None
        raw_args = data["args"]
        args: dict[str, Any] = dict(raw_args) if isinstance(raw_args, dict) else {}
        return ConfirmRequest(request_id, tool, sensitivity, args)

    if kind == "error":
        code = _required_str(data, "code")
        message = _required_str(data, "message")
        if code is None or message is None:
            return None
        return ErrorEvent(code, message)

    if kind == "state":
        state = _required_str(data, "state")
        if state is None or state not in STATES:
            return None
        return StateEvent(state)

    if kind == "mood":
        emotion = _required_str(data, "emotion")
        source = _required_str(data, "source")
        valence = _number(data, "valence")
        arousal = _number(data, "arousal")
        intensity = _number(data, "intensity")
        if (
            emotion is None
            or emotion not in EMOTIONS
            or source is None
            or valence is None
            or arousal is None
            or intensity is None
        ):
            return None
        return MoodEvent(
            emotion=emotion,
            valence=_clamp(valence, -1.0, 1.0),
            arousal=_clamp(arousal, 0.0, 1.0),
            intensity=_clamp(intensity, 0.0, 1.0),
            source=source,
        )

    return None
