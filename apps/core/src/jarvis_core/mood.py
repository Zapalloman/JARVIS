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
        while True:
            if not self._decided:
                if not self._drain_leading(out, final=final):
                    break
                continue
            if not self._drain_body(out, final=final):
                break
        return "".join(out)

    def _drain_leading(self, out: list[str], *, final: bool) -> bool:
        """Resolve or hold the leading candidate. Return True to keep looping."""
        if not self._pending:
            return False

        stripped = self._pending.lstrip()
        if not stripped:
            if not final:
                return False
            self._decided = True
            return True

        ws_len = len(self._pending) - len(stripped)
        lower = stripped.lower()

        if len(stripped) <= len(_TAG_PREFIX) and _TAG_PREFIX.startswith(lower):
            if not final:
                return False
            self._decided = True
            return True

        if not lower.startswith(_TAG_PREFIX):
            self._decided = True
            return True

        boundary = stripped[len(_TAG_PREFIX)]
        if boundary.isalnum() or boundary == "_":
            self._decided = True
            return True

        cand_start = ws_len
        close_idx = self._pending.find("]]", cand_start + 2)
        if close_idx != -1 and close_idx + 2 - cand_start <= _MAX_TAG_LEN:
            end = close_idx + 2
            mood = parse_tag(self._pending[cand_start + 2 : close_idx])
            if mood is not None:
                self._mood = mood
            self._pending = self._pending[end:]
            self._trim_ws = True
            self._decided = True
            return True

        if close_idx != -1:
            # Close exists but candidate is longer than the safety cap.
            self._decided = True
            return True

        if len(self._pending) - cand_start >= _MAX_TAG_LEN:
            self._decided = True
            return True

        if final:
            self._decided = True
            return True

        return False

    def _drain_body(self, out: list[str], *, final: bool) -> bool:
        """Process post-leading text. Return True to keep looping."""
        if self._trim_ws:
            stripped = self._pending.lstrip()
            if not stripped:
                self._pending = ""
                if not final:
                    return False
                self._trim_ws = False
                return False
            self._pending = stripped
            self._trim_ws = False

        if not self._pending:
            return False

        lower = self._pending.lower()
        idx = lower.find("[[")
        if idx == -1:
            if final:
                out.append(self._pending)
                self._pending = ""
                return False
            if self._pending.endswith("["):
                out.append(self._pending[:-1])
                self._pending = "["
            else:
                out.append(self._pending)
                self._pending = ""
            return False

        if idx > 0:
            out.append(self._pending[:idx])
            self._pending = self._pending[idx:]

        lower = self._pending.lower()
        if len(self._pending) < len(_TAG_PREFIX):
            if _TAG_PREFIX.startswith(lower):
                if final:
                    out.append(self._pending)
                    self._pending = ""
                    return False
                return False
            out.append(self._pending[0])
            self._pending = self._pending[1:]
            return True

        if not lower.startswith(_TAG_PREFIX):
            out.append(self._pending[0])
            self._pending = self._pending[1:]
            return True

        if len(self._pending) == len(_TAG_PREFIX):
            if final:
                out.append(self._pending)
                self._pending = ""
                return False
            return False

        boundary = self._pending[len(_TAG_PREFIX)]
        if boundary.isalnum() or boundary == "_":
            out.append(self._pending[0])
            self._pending = self._pending[1:]
            return True

        close_idx = self._pending.find("]]", 2)
        if close_idx != -1 and close_idx + 2 <= _MAX_TAG_LEN:
            self._pending = self._pending[close_idx + 2 :]
            return True

        if close_idx != -1 or len(self._pending) >= _MAX_TAG_LEN:
            # Not a tag: release the leading bracket and keep scanning.
            out.append(self._pending[0])
            self._pending = self._pending[1:]
            return True

        if final:
            out.append(self._pending)
            self._pending = ""
            return False

        return False


def extract_mood(text: str) -> tuple[str, Mood | None]:
    """Remove all tag-looking spans from ``text`` and parse a leading tag."""
    stream = MoodStreamFilter()
    clean = stream.feed(text) + stream.flush()
    return clean, stream.mood
