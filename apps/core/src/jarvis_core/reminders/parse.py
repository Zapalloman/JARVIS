"""Recognise "recuérdame …" requests and resolve when they are due.

Fixed patterns on the owner's own turn (never the LLM, never page or mail
content). Spanish first, basic English. Supported times:

- relative: "en 20 minutos", "en 2 horas", "en una hora", "en media hora"
- clock: "a las 8", "a las 8:30", "a las 20 hrs", "a las 8 de la noche", "a las 9 pm"
- day: "hoy", "mañana", "pasado mañana", a weekday ("el martes")

"a las 8" without a part of day is the next 8:00 or 20:00, whichever comes
first; the reply always states the resolved time so the owner can correct it.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta

WEEKDAYS = {
    "lunes": 0,
    "martes": 1,
    "miercoles": 2,
    "jueves": 3,
    "viernes": 4,
    "sabado": 5,
    "domingo": 6,
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
NUMBERS = {
    "un": 1,
    "una": 1,
    "uno": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "diez": 10,
    "quince": 15,
    "veinte": 20,
    "treinta": 30,
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "five": 5,
    "ten": 10,
}


def _fold(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in folded if unicodedata.category(c) != "Mn")


@dataclass(frozen=True)
class ReminderRequest:
    text: str
    due: datetime  # timezone-aware
    english: bool = False


_TRIGGER = re.compile(
    r"^(?:jarvis[, :]+)?(?:por favor[, ]+|please[, ]+)?"
    r"(?P<lead>recuerdame|recordarme|avisame|remind me)\b[, ]*"
)
_RELATIVE = re.compile(
    r"\b(?:en|dentro de|in)\s+(?P<n>\d+|un|una|uno|dos|tres|cuatro|cinco|diez|quince|veinte|"
    r"treinta|a|an|one|two|five|ten|media)\s*(?P<unit>minutos?|mins?|horas?|hrs?|hours?|minutes?|hora)\b"
)
_CLOCK = re.compile(
    r"\b(?:a las|a la|at)\s+(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?"
    r"(?:\s*(?P<suffix>hrs?|horas|h|am|pm|a\.m\.|p\.m\.)(?![a-z]))?"
    r"(?:\s+(?:de la|del|in the)\s+"
    r"(?P<part>manana|tarde|noche|madrugada|morning|afternoon|evening|night))?"
)
DAY = re.compile(
    r"\b(?P<day>pasado manana|manana|hoy|tomorrow|today)\b"
    r"|\b(?:el|este|on)\s+(?P<weekday>lunes|martes|miercoles|jueves|viernes|sabado|domingo|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"
)
_LEADING_LINK = re.compile(r"^(?:que|de|to|that)\s+")


def _clock_hour(hour: int, suffix: str, part: str) -> tuple[int, bool]:
    """24 h hour and whether the part of day was explicit."""
    suffix = suffix.replace(".", "")
    if suffix == "pm" or part in {"tarde", "noche", "afternoon", "evening", "night"}:
        return (hour % 12) + 12, True
    if suffix == "am" or part in {"manana", "madrugada", "morning"}:
        return hour % 12, True
    if hour > 12 or suffix in {"h", "hr", "hrs", "horas"}:
        return hour, True
    return hour, False


def parse_reminder(text: str, now: datetime) -> ReminderRequest | None:
    """A reminder request, or None. ``now`` must be timezone-aware (owner's zone)."""
    folded = _fold(text).strip(" ¿?¡!.")
    trigger = _TRIGGER.match(folded)
    if trigger is None:
        return None
    english = trigger.group("lead") == "remind me"
    body = folded[trigger.end() :]
    # Work on the original text (accents kept) for the reminder wording;
    # folding keeps the same length for Spanish text, so spans line up.
    original = text.strip(" ¿?¡!.")
    offset = len(folded) - len(body)
    spans: list[tuple[int, int]] = []

    due: datetime | None = None
    relative = _RELATIVE.search(body)
    if relative:
        n_raw = relative.group("n")
        unit = relative.group("unit")
        amount = 0.5 if n_raw == "media" else float(NUMBERS.get(n_raw, 0) or int(n_raw))
        minutes = amount * (60 if unit.startswith(("hora", "hr", "hour")) else 1)
        if minutes <= 0:
            return None
        due = now + timedelta(minutes=minutes)
        spans.append(relative.span())
    else:
        clock = _CLOCK.search(body)
        day = DAY.search(body)
        if clock is None and day is None:
            return None
        base = now
        if day is not None:
            spans.append(day.span())
            name = day.group("day")
            weekday = day.group("weekday")
            if name in {"manana", "tomorrow"}:
                base = now + timedelta(days=1)
            elif name == "pasado manana":
                base = now + timedelta(days=2)
            elif weekday:
                ahead = (WEEKDAYS[weekday] - now.weekday()) % 7 or 7
                base = now + timedelta(days=ahead)
        if clock is None:
            return None  # "recuérdame mañana" without a time: ask instead
        spans.append(clock.span())
        hour, explicit = _clock_hour(
            int(clock.group("h")), clock.group("suffix") or "", clock.group("part") or ""
        )
        minute = int(clock.group("m") or 0)
        if hour > 23 or minute > 59:
            return None
        candidate = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if not explicit and hour < 12:
            evening = candidate + timedelta(hours=12)
            if candidate <= now < evening or (day is not None and candidate <= now):
                candidate = evening
        if candidate <= now:
            if day is not None:
                return None  # a past time on a named day ("hoy a las 7" at 9): ask
            candidate += timedelta(days=1)
        due = candidate

    # The reminder text is the body without the time expressions.
    wording = body
    for start, end in sorted(spans, reverse=True):
        wording = wording[:start] + " " + wording[end:]
    # Map back to the original casing/accents where lengths allow.
    source = original[offset:] if len(original) == len(folded) else ""
    if source:
        kept = list(source)
        for start, end in spans:
            for i in range(start, end):
                kept[i] = " "
        wording = "".join(kept)
    wording = re.sub(r"\s+", " ", wording).strip(" ,.")
    wording = _LEADING_LINK.sub("", wording).strip()
    wording = re.sub(r"^(?:que|de|to)\s+", "", wording, flags=re.IGNORECASE)
    if not wording:
        return None
    return ReminderRequest(wording, due, english)
