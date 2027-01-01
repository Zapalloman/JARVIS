"""Tests for the semantic browser-intent detector (KI-28, Phase 5.0a)."""

from __future__ import annotations

import importlib.util
import math
from typing import ClassVar

import pytest

from jarvis_core.router.browser_intent import (
    BrowserIntentDetector,
    make_browser_intent_detector,
)

_HAS_ST = importlib.util.find_spec("sentence_transformers") is not None


def _unit(x: float, y: float) -> list[float]:
    n = math.hypot(x, y)
    return [x / n, y / n]


class _FakeEmbedder:
    """Deterministic 2-D embedder: browser phrases point east, others north.

    Lets us assert the kNN + confidence logic without loading a real model.
    """

    _MAP: ClassVar[dict[str, list[float]]] = {
        "léeme el correo": _unit(1.0, 0.1),
        "revisa mi correo": _unit(1.0, 0.2),
        "abre mi banco": _unit(0.9, 0.1),
        "cómo estás": _unit(0.1, 1.0),
        "qué hora es": _unit(0.2, 1.0),
        "cuánto está el dólar": _unit(0.1, 0.9),
    }

    def embed(self, text: str) -> list[float]:
        return self._MAP.get(text, _unit(0.7, 0.7))  # unknown → ambiguous diagonal


_SEED = [
    ("léeme el correo", "browser"),
    ("revisa mi correo", "browser"),
    ("abre mi banco", "browser"),
    ("cómo estás", "other"),
    ("qué hora es", "other"),
    ("cuánto está el dólar", "other"),
]


def _detector(threshold: float = 0.45) -> BrowserIntentDetector:
    return BrowserIntentDetector(_FakeEmbedder(), seed=_SEED, top_k=3, threshold=threshold)


def test_browser_phrase_is_detected() -> None:
    pred = _detector().predict("léeme el correo")
    assert pred.is_browser
    assert pred.confidence >= 0.45


def test_other_phrase_is_not_browser() -> None:
    pred = _detector().predict("cuánto está el dólar")
    assert not pred.is_browser


def test_threshold_gates_weak_matches() -> None:
    # The ambiguous diagonal sits between both classes; a high threshold makes
    # the detector abstain rather than flip to the browser.
    strict = _detector(threshold=0.99)
    pred = strict.predict("algo totalmente desconocido")
    assert not pred.is_browser


def test_empty_seed_rejected() -> None:
    with pytest.raises(ValueError, match="empty"):
        BrowserIntentDetector(_FakeEmbedder(), seed=[])


def test_make_detector_none_without_embeddings(monkeypatch: pytest.MonkeyPatch) -> None:
    def _no_st(name: str) -> object | None:
        return None if name == "sentence_transformers" else object()

    monkeypatch.setattr(importlib.util, "find_spec", _no_st)
    assert make_browser_intent_detector() is None


@pytest.mark.skipif(not _HAS_ST, reason="sentence_transformers not installed")
def test_real_model_separates_browser_from_other() -> None:
    """End-to-end with the actual embedder and shipped seed file (KI-28)."""
    detector = make_browser_intent_detector()
    assert detector is not None
    # The exact phrasings Javier reported failing — none match a literal cue.
    assert detector.predict("léeme el último correo").is_browser
    assert detector.predict("revísame el correo").is_browser
    assert detector.predict("qué me llegó al correo").is_browser
    assert not detector.predict("cuánto está el dólar").is_browser
    assert not detector.predict("cómo estás hoy").is_browser
    assert not detector.predict("refactoriza este módulo").is_browser


@pytest.mark.skipif(not _HAS_ST, reason="sentence_transformers not installed")
def test_real_model_keeps_spanish_chit_chat_out_of_the_browser() -> None:
    """Owner report 2026-12-31: "te amo" became a browser task when Jev was down."""
    detector = make_browser_intent_detector()
    assert detector is not None
    chat = ("te amo", "te quiero mucho", "me voy a dormir", "tengo hambre", "te echo de menos")
    for text in chat:
        assert not detector.predict(text).is_browser, text
