"""Semantic browser-intent detector (Router v2, Phase 5.0 sub-phase a).

Fixes KI-28: a natural request like "léeme el correo" never matched the
substring cues in :mod:`jarvis_core.router.modality` (``_DEFAULT_BROWSER_CUES``),
so the turn fell back to ``fast_api`` and Jarvis answered "no tengo acceso a tu
correo" instead of driving the owner's browser. This detector replaces the
brittle keyword check with a small embedding kNN over a labeled seed set.

Design (deliberately minimal, no LLM, no JSON):

- Embed each seed phrase once at construction (~one-time cost).
- ``predict(text)`` embeds the input (~<50ms CPU on the Hub) and runs cosine
  kNN over the seed. Embeddings are L2-normalized, so cosine == dot product.
- Returns ``(is_browser, confidence)`` where ``confidence`` is the mean
  similarity of the winning class among the top-k neighbours. The caller treats
  ``is_browser and confidence >= threshold`` like an explicit browser cue.

Degrades cleanly: :func:`make_browser_intent_detector` returns ``None`` when
``sentence_transformers`` is absent (same ``find_spec`` pattern as the rest of
the codebase), so the router silently keeps the substring-cue behaviour and the
embedder is never a hard dependency.
"""

from __future__ import annotations

import importlib.util
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from jarvis_core.memory.vector import Embedder

__all__ = [
    "BrowserIntentDetector",
    "BrowserIntentPrediction",
    "make_browser_intent_detector",
]

log = logging.getLogger(__name__)

# In-package seed: generic phrasings only, zero PII (safe to ship/commit, and
# tests/CI can see it). Lives under ``seeds/`` rather than ``data/`` because the
# latter is gitignored (runtime data) — these are package resources.
_SEED_PATH: Final[Path] = Path(__file__).parent / "seeds" / "browser_intent_seed.jsonl"
_BROWSER_LABEL: Final[str] = "browser"

# Tuned conservatively: only flip to the browser when the input is clearly close
# to known browser phrasings, so unrelated chit-chat is never trapped.
_DEFAULT_TOP_K: Final[int] = 5
_DEFAULT_THRESHOLD: Final[float] = 0.45


@dataclass(frozen=True, slots=True)
class BrowserIntentPrediction:
    """Outcome of a single classification."""

    is_browser: bool
    confidence: float


@dataclass(frozen=True, slots=True)
class _SeedExample:
    label: str
    vector: tuple[float, ...]


def _load_seed(path: Path) -> list[tuple[str, str]]:
    """Read ``{"text", "label"}`` JSONL rows. Skips blanks/malformed lines."""
    rows: list[tuple[str, str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            rows.append((str(obj["text"]), str(obj["label"])))
        except (json.JSONDecodeError, KeyError):  # pragma: no cover - defensive
            log.warning("skipping malformed browser-intent seed line: %r", line)
    return rows


def _cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Dot product; inputs are already L2-normalized embeddings."""
    return sum(x * y for x, y in zip(a, b, strict=True))


class BrowserIntentDetector:
    """Embedding kNN classifier: does this turn want the owner's browser?"""

    def __init__(
        self,
        embedder: Embedder,
        *,
        seed: list[tuple[str, str]] | None = None,
        top_k: int = _DEFAULT_TOP_K,
        threshold: float = _DEFAULT_THRESHOLD,
    ) -> None:
        rows = seed if seed is not None else _load_seed(_SEED_PATH)
        if not rows:
            raise ValueError("browser-intent seed is empty")
        self._examples = [_SeedExample(label, tuple(embedder.embed(text))) for text, label in rows]
        self._embedder = embedder
        self._top_k = max(1, min(top_k, len(self._examples)))
        self._threshold = threshold

    def predict(self, text: str) -> BrowserIntentPrediction:
        """Return whether ``text`` wants the browser and how confident we are."""
        query = tuple(self._embedder.embed(text))
        scored = sorted(
            ((_cosine(query, ex.vector), ex.label) for ex in self._examples),
            key=lambda pair: pair[0],
            reverse=True,
        )
        top = scored[: self._top_k]
        browser_sims = [sim for sim, label in top if label == _BROWSER_LABEL]
        other_sims = [sim for sim, label in top if label != _BROWSER_LABEL]
        # Majority class among the nearest neighbours wins; confidence is that
        # class's mean similarity, gated by the threshold so weak matches abstain.
        is_browser = len(browser_sims) > len(other_sims)
        winning = browser_sims if is_browser else other_sims
        confidence = sum(winning) / len(winning) if winning else 0.0
        return BrowserIntentPrediction(
            is_browser=is_browser and confidence >= self._threshold,
            confidence=confidence,
        )


def make_browser_intent_detector(
    *,
    threshold: float = _DEFAULT_THRESHOLD,
) -> BrowserIntentDetector | None:
    """Build the detector, or ``None`` when embeddings are unavailable.

    Mirrors :func:`jarvis_core.memory.embedder.make_embedder`: no torch ->
    no semantic detector -> router falls back to substring cues. The embedder is
    never a hard dependency of the router.
    """
    if importlib.util.find_spec("sentence_transformers") is None:
        log.info(
            "sentence_transformers not installed — browser-intent detector "
            "disabled; router falls back to substring cues"
        )
        return None
    from jarvis_core.memory.embedder import make_embedder
    from jarvis_core.memory.episodic import SharedModelEmbedder

    # The multilingual model (shared with history recall) understands Spanish;
    # the English-only default put chit-chat such as "te amo" next to browser
    # phrasings. It is only used when already in the local cache.
    for embedder in (SharedModelEmbedder(), make_embedder()):
        try:
            return BrowserIntentDetector(embedder, threshold=threshold)
        except Exception:  # pragma: no cover - never break routing on a seed/model error
            log.warning(
                "browser-intent detector unavailable with %s",
                type(embedder).__name__,
                exc_info=True,
            )
    log.error("failed to build browser-intent detector; falling back to cues")
    return None
