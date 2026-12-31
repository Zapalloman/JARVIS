"""Hidden mood tag extraction and rules-based fallback mood.

The model may prefix its reply with ``[[mood <emotion> [v] [a] [i]]]``.
Only a leading tag is trusted. Any other tag-looking span is stripped from
the output and ignored. All parsing is pure and local: no I/O, no logging.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

EMOTIONS: tuple[str, ...] = (
    "calm",
    "pleased",
    "amused",
    "focused",
    "curious",
    "concerned",
    "alert",
    "apologetic",
)

DEFAULTS: dict[str, tuple[float, float, float]] = {
    "calm": (0.2, 0.15, 0.3),
    "pleased": (0.6, 0.4, 0.4),
    "amused": (0.45, 0.35, 0.4),
    "focused": (0.1, 0.6, 0.4),
    "curious": (0.35, 0.5, 0.4),
    "concerned": (-0.4, 0.4, 0.4),
    "alert": (-0.1, 0.85, 0.5),
    "apologetic": (-0.3, 0.1, 0.35),
}

_TAG_PREFIX = "[[mood"
_MAX_TAG_LEN = 80
_NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass(frozen=True, slots=True)
class Mood:
    emotion: str
    valence: float
    arousal: float
    intensity: float
    source: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "valence", _clamp(self.valence, -1.0, 1.0))
        object.__setattr__(self, "arousal", _clamp(self.arousal, 0.0, 1.0))
        object.__setattr__(self, "intensity", _clamp(self.intensity, 0.0, 1.0))

    def to_event(self) -> dict[str, object]:
        return {
            "type": "mood",
            "emotion": self.emotion,
            "valence": round(self.valence, 2),
            "arousal": round(self.arousal, 2),
            "intensity": round(self.intensity, 2),
            "source": self.source,
        }


def parse_tag(body: str) -> Mood | None:
    """Parse the inside of a mood tag, e.g. ``"mood amused 0.4 0.3 0.5"``."""
    tokens = body.strip().split()
    if len(tokens) < 2 or len(tokens) > 5:
        return None
    if tokens[0].lower() != "mood":
        return None
    emotion = tokens[1].lower()
    if emotion not in DEFAULTS:
        return None

    values: list[float] = []
    for token in tokens[2:]:
        if _NUMBER_RE.fullmatch(token) is None:
            return None
        value = float(token)
        if not math.isfinite(value):
            return None
        values.append(value)

    default_valence, default_arousal, default_intensity = DEFAULTS[emotion]
    valence = values[0] if len(values) > 0 else default_valence
    arousal = values[1] if len(values) > 1 else default_arousal
    intensity = values[2] if len(values) > 2 else default_intensity
    return Mood(
        emotion=emotion,
        valence=_clamp(valence, -1.0, 1.0),
        arousal=_clamp(arousal, 0.0, 1.0),
        intensity=_clamp(intensity, 0.0, 1.0),
        source="model",
    )


def fallback_mood(*, error: bool = False, confirm: bool = False, tool: bool = False) -> Mood:
    """Rules-based mood when the model did not provide a trusted tag."""
    if error:
        emotion = "apologetic"
    elif confirm:
        emotion = "alert"
    elif tool:
        emotion = "focused"
    else:
        emotion = "calm"
    valence, arousal, intensity = DEFAULTS[emotion]
    return Mood(
        emotion=emotion,
        valence=valence,
        arousal=arousal,
        intensity=intensity,
        source="rules",
    )


_WRAPPERS = "*_`"
_MAX_WRAPPER = 3
_CANDIDATE_STARTS = "[" + _WRAPPERS

_MATCH = "match"
_PARTIAL = "partial"
_TRUNCATED = "truncated"
_NO = "no"


def _scan(text: str, *, allow_leading_ws: bool, final: bool) -> tuple[str, int, str]:
    """Check whether ``text`` starts with a mood tag.

    Accepted shape: optional whitespace (leading only), up to 3 markdown
    wrapper chars (``*``, ``_``, `````), ``[[``, optional whitespace, ``mood``
    followed by a non-word char, a body, ``]]``, then the same wrapper again if
    it follows. The span from ``[[`` to ``]]`` is capped at 80 chars.

    Returns ``(status, end, body)``: ``match`` with the index just past the
    tag and the text between the brackets; ``partial`` when ``text`` ends
    before it can tell; ``truncated`` instead when ``final`` and the stream
    ended inside a tag (past ``[[mood``), so the fragment is dropped, not
    shown; ``no`` otherwise.
    """
    n = len(text)
    i = 0
    if allow_leading_ws:
        while i < n and text[i].isspace():
            i += 1
    wrap_start = i
    while i < n and i - wrap_start < _MAX_WRAPPER and text[i] in _WRAPPERS:
        i += 1
    wrapper = text[wrap_start:i]
    if wrapper and len(set(wrapper)) != 1:
        return _NO, 0, ""
    open_at = i
    for expected in "[[":
        if i >= n:
            return _PARTIAL, 0, ""
        if text[i] != expected:
            return _NO, 0, ""
        i += 1
    while i < n and text[i].isspace() and i - open_at < _MAX_TAG_LEN:
        i += 1
    for expected in "mood":
        if i >= n:
            return _PARTIAL, 0, ""
        if text[i].lower() != expected:
            return _NO, 0, ""
        i += 1
    if i >= n:
        return (_TRUNCATED, n, "") if final else (_PARTIAL, 0, "")
    if text[i].isalnum() or text[i] == "_":
        return _NO, 0, ""
    close_at = text.find("]]", i)
    if close_at == -1:
        if "[" in text[i:]:
            return _NO, 0, ""
        if n - open_at >= _MAX_TAG_LEN:
            return _NO, 0, ""
        # The reply ended inside a tag (e.g. max_tokens cut it): drop it.
        return (_TRUNCATED, n, "") if final else (_PARTIAL, 0, "")
    if close_at + 2 - open_at > _MAX_TAG_LEN or "[" in text[i:close_at]:
        return _NO, 0, ""
    body = text[open_at + 2 : close_at]
    end = close_at + 2
    if wrapper:
        tail = text[end : end + len(wrapper)]
        if tail == wrapper:
            end += len(wrapper)
        elif wrapper.startswith(tail):
            if not final:
                return _PARTIAL, 0, ""
            end += len(tail)
    return _MATCH, end, body


class MoodStreamFilter:
    """Incremental mood-tag extractor for streamed model output."""

    def __init__(self) -> None:
        self._pending = ""
        self._mood: Mood | None = None
        self._decided = False
        self._trim_ws = False

    @property
    def mood(self) -> Mood | None:
        return self._mood

    @property
    def decided(self) -> bool:
        return self._decided

    def feed(self, chunk: str) -> str:
        if chunk:
            self._pending += chunk
        return self._drain(final=False)

    def flush(self) -> str:
        out = self._drain(final=True)
        self._decided = True
        return out

    def _drain(self, *, final: bool) -> str:
        out: list[str] = []
        if not self._decided and not self._drain_leading(final=final):
            return ""
        self._drain_body(out, final=final)
        return "".join(out)

    def _drain_leading(self, *, final: bool) -> bool:
        """Resolve the leading candidate. Return False while it must be held."""
        if not self._pending:
            return final
        status, end, body = _scan(self._pending, allow_leading_ws=True, final=final)
        if status == _PARTIAL and not final:
            return False
        if status == _MATCH:
            self._mood = parse_tag(body)
            self._pending = self._pending[end:]
            self._trim_ws = True
        elif status == _TRUNCATED:
            self._pending = ""
        self._decided = True
        return True

    def _drain_body(self, out: list[str], *, final: bool) -> None:
        """Emit post-leading text, deleting every tag and holding partial ones."""
        if self._trim_ws:
            self._pending = self._pending.lstrip()
            if not self._pending and not final:
                return
            self._trim_ws = False
        while self._pending:
            k = next(
                (i for i, ch in enumerate(self._pending) if ch in _CANDIDATE_STARTS),
                -1,
            )
            if k == -1:
                out.append(self._pending)
                self._pending = ""
                return
            if k:
                out.append(self._pending[:k])
                self._pending = self._pending[k:]
            status, end, _ = _scan(self._pending, allow_leading_ws=False, final=final)
            if status in (_MATCH, _TRUNCATED):
                self._pending = self._pending[end:]
                continue
            if status == _PARTIAL and not final:
                return
            out.append(self._pending[0])
            self._pending = self._pending[1:]


def extract_mood(text: str) -> tuple[str, Mood | None]:
    """Remove all tag-looking spans from ``text`` and parse a leading tag."""
    stream = MoodStreamFilter()
    clean = stream.feed(text) + stream.flush()
    return clean, stream.mood
