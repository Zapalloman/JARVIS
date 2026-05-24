"""Whisper silence-hallucination filter.

Whisper models (especially `small`/`tiny`) hallucinate stock phrases over
silence or noise — most commonly the Amara.org / YouTube subtitle credits
that appear in their training data. Without filtering, every silent
recording becomes a turn that the orchestrator tries to answer, polluting
memory and wasting LLM calls.

This module owns the deny-list and the matcher so it can be unit-tested
independently of the audio loop.
"""

from __future__ import annotations

import re

# Phrases Whisper emits over silence/noise. Match is case-insensitive and
# tolerant of leading/trailing punctuation. Add new entries as they are
# observed in production logs — keep them as substring fragments long
# enough to avoid false positives on legitimate user speech.
_HALLUCINATION_FRAGMENTS: tuple[str, ...] = (
    # Spanish — observed 2026-05-23 in /tmp/jarvis-tui.log
    "subtítulos por la comunidad de amara.org",
    "subtítulos realizados por la comunidad de amara.org",
    "subtítulo y traducción por amara.org",
    "subtítulos creados por la comunidad de amara.org",
    # English equivalents from the same training corpus
    "subtitles by the amara.org community",
    "subtitles by the amara.org",
    # YouTube training-data leaks
    "¡suscríbete al canal!",
    "subscribe to the channel",
    "thanks for watching",
    "thank you for watching",
    "gracias por ver",
)

_HALLUCINATION_RE = re.compile(
    "|".join(re.escape(frag) for frag in _HALLUCINATION_FRAGMENTS),
    re.IGNORECASE,
)


def is_whisper_hallucination(text: str) -> bool:
    """Return True if `text` matches a known Whisper silence-hallucination.

    Substring match (case-insensitive): the phrase only has to appear inside
    `text` to count, so leading/trailing punctuation or capitalization
    differences don't matter.
    """
    if not text:
        return False
    return _HALLUCINATION_RE.search(text) is not None
