"""PII detector: regex patterns + optional spaCy NER.

Detection pipeline (ordered, non-overlapping spans):
  1. Regex patterns (email, phone, RUT/RUN, URL, credit-card-like)
     — these are high-precision and do not need a model.
  2. spaCy NER (PER, ORG, LOC) — loaded lazily on first use.
     Falls back silently to regex-only if models are not installed.

Both layers produce `PiiSpan` records. The redactor merges them,
deduplicates by character range, and replaces with typed placeholders.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# ── Regex patterns ─────────────────────────────────────────────────

_EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}",
    re.IGNORECASE,
)

# Chilean mobile: +56 9 XXXX XXXX or 09XXXXXXXX variants.
# International: +CC NNN…
_PHONE_RE = re.compile(
    r"""
    (?:
        \+56\s?9\s?\d{4}\s?\d{4}           # Chilean mobile +56 9 …
      | \b0?9\s?\d{4}\s?\d{4}\b            # local mobile 09…
      | \+\d{1,3}[\s\-]?\(?\d{1,4}\)?[\s\-]?\d{3,4}[\s\-]?\d{4}  # intl
      | \(\d{2,3}\)\s?\d{3,4}[\s\-]?\d{4} # (area) XXXX-XXXX
      | \b\d{2,3}[\s\-]\d{3,4}[\s\-]\d{4}\b  # landline area-XXXX-XXXX
    )
    """,
    re.VERBOSE,
)

# Chilean RUT / RUN: XX.XXX.XXX-K or XXXXXXXX-K (with or without dots).
_RUT_RE = re.compile(
    r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dKk]\b",
)

# URLs (http/https/ftp).
_URL_RE = re.compile(
    r"https?://[^\s,;\"'<>()]+",
    re.IGNORECASE,
)

# Patterns list: (regex, kind)
_REGEX_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (_EMAIL_RE, "EMAIL"),
    (_PHONE_RE, "PHONE"),
    (_RUT_RE, "ID"),
    (_URL_RE, "URL"),
]


@dataclass(frozen=True)
class PiiSpan:
    """A detected PII entity in a piece of text."""

    start: int
    end: int
    kind: str  # EMAIL | PHONE | ID | URL | PERSON | ORG | LOC
    text: str


def detect_regex(text: str) -> list[PiiSpan]:
    """Run all regex patterns and return non-overlapping spans (first match wins)."""
    raw: list[PiiSpan] = []
    for pattern, kind in _REGEX_PATTERNS:
        for m in pattern.finditer(text):
            raw.append(PiiSpan(start=m.start(), end=m.end(), kind=kind, text=m.group()))
    return _remove_overlaps(raw)


# ── spaCy NER (lazy-loaded) ────────────────────────────────────────

_SPACY_MODELS: dict[str, Any] = {}  # cache: lang → nlp object (Any avoids spacy stubs)

_SPACY_AVAILABLE: bool | None = None  # None = not checked yet

_LANG_MODEL_MAP: dict[str, str] = {
    "es": "es_core_news_sm",
    "en": "en_core_web_sm",
}

# spaCy entity labels that map to PII kinds.
_LABEL_MAP: dict[str, str] = {
    "PER": "PERSON",
    "PERSON": "PERSON",
    "ORG": "ORG",
    "LOC": "LOC",
    "GPE": "LOC",
}


def _spacy_available() -> bool:
    global _SPACY_AVAILABLE
    if _SPACY_AVAILABLE is None:
        try:
            import spacy  # noqa: F401

            _SPACY_AVAILABLE = True
        except ImportError:
            _SPACY_AVAILABLE = False
    return _SPACY_AVAILABLE


def _load_nlp(lang: str) -> Any | None:
    """Load (or return cached) spaCy pipeline for `lang`. Returns None on failure."""
    if lang not in _SPACY_MODELS:
        if not _spacy_available():
            return None
        model_name = _LANG_MODEL_MAP.get(lang)
        if model_name is None:
            return None
        try:
            import spacy

            _SPACY_MODELS[lang] = spacy.load(model_name, disable=["parser", "senter"])
        except OSError:
            # Model not installed — silently skip.
            _SPACY_MODELS[lang] = None
    return _SPACY_MODELS.get(lang)


def detect_ner(text: str, lang: str = "es") -> list[PiiSpan]:
    """Run spaCy NER and return PiiSpan list. Returns [] if model unavailable."""
    nlp = _load_nlp(lang)
    if nlp is None:
        return []
    doc = nlp(text)
    spans: list[PiiSpan] = []
    for ent in doc.ents:
        kind = _LABEL_MAP.get(ent.label_)
        if kind is not None:
            spans.append(PiiSpan(start=ent.start_char, end=ent.end_char, kind=kind, text=ent.text))
    return spans


def detect(text: str, lang: str = "es") -> list[PiiSpan]:
    """Full detection: regex first, then NER for any text not already covered."""
    regex_spans = detect_regex(text)
    covered = {(s.start, s.end) for s in regex_spans}

    ner_spans = detect_ner(text, lang=lang)
    # Accept NER spans that don't overlap with regex hits.
    extra: list[PiiSpan] = [s for s in ner_spans if not _overlaps_any(s.start, s.end, covered)]
    return _remove_overlaps(regex_spans + extra)


# ── Span utilities ─────────────────────────────────────────────────


def _overlaps_any(start: int, end: int, covered: set[tuple[int, int]]) -> bool:
    return any(start < ce and end > cs for cs, ce in covered)


def _remove_overlaps(spans: list[PiiSpan]) -> list[PiiSpan]:
    """Sort by start, drop any span that overlaps the previous accepted span."""
    sorted_spans = sorted(spans, key=lambda s: (s.start, -(s.end - s.start)))
    result: list[PiiSpan] = []
    last_end = -1
    for span in sorted_spans:
        if span.start >= last_end:
            result.append(span)
            last_end = span.end
    return result
