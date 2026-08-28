"""Tests for the hybrid semantic classifier (Router v2, Phase 5.0b).

Uses a deterministic 2-D fake embedder to assert the kNN + confidence gates
without loading a real model, plus a real-model end-to-end test gated on
sentence_transformers being installed (same pattern as test_browser_intent).
"""

from __future__ import annotations

import importlib.util
import math
from typing import ClassVar

import pytest

from jarvis_core.router.classifier import RuleBasedClassifier
from jarvis_core.router.semantic_classifier import (
    HybridClassifier,
    SemanticClassifier,
    _SeedRow,
    make_semantic_classifier,
)

_HAS_ST = importlib.util.find_spec("sentence_transformers") is not None


def _unit(x: float, y: float) -> list[float]:
    n = math.hypot(x, y)
    return [x / n, y / n]


class _FakeEmbedder:
    """Deterministic 2-D embedder with three semantic clusters.

    - ``action`` cluster: x-heavy (mail, calendar, files).
    - ``realtime`` cluster: y-heavy (prices, weather, news).
    - ``trivia`` cluster: diagonal (greetings, jokes, trivial).
    """

    _MAP: ClassVar[dict[str, list[float]]] = {
        "abre mi correo": _unit(1.0, 0.1),
        "mira mi calendario": _unit(0.95, 0.2),
        "guarda esto en mis notas": _unit(0.9, 0.3),
        "cuánto está el dólar": _unit(0.1, 1.0),
        "qué clima hace hoy": _unit(0.2, 0.95),
        "qué pasó en las noticias": _unit(0.3, 0.9),
        "hola qué tal": _unit(0.7, 0.7),
        "cuéntame un chiste": _unit(0.65, 0.65),
        "qué hora es": _unit(0.6, 0.7),
    }

    def embed(self, text: str) -> list[float]:
        return self._MAP.get(text, _unit(0.5, 0.5))  # unknown → ambiguous


_SEED = [
    _SeedRow("abre mi correo", "standard", False, True),
    _SeedRow("mira mi calendario", "standard", False, True),
    _SeedRow("guarda esto en mis notas", "standard", False, True),
    _SeedRow("cuánto está el dólar", "standard", True, False),
    _SeedRow("qué clima hace hoy", "standard", True, False),
    _SeedRow("qué pasó en las noticias", "standard", True, False),
    _SeedRow("hola qué tal", "trivial", False, False),
    _SeedRow("cuéntame un chiste", "trivial", False, False),
    _SeedRow("qué hora es", "trivial", False, False),
]


def _semantic(
    *,
    top_k: int = 3,
    difficulty_threshold: float = 0.42,
    flag_threshold: float = 0.45,
) -> SemanticClassifier:
    return SemanticClassifier(
        _FakeEmbedder(),
        seed=_SEED,
        top_k=top_k,
        difficulty_threshold=difficulty_threshold,
        flag_threshold=flag_threshold,
    )


def test_action_phrasing_detects_action_flag() -> None:
    pred = _semantic().predict("abre mi correo")
    assert pred.needs_action_tool
    assert pred.action_confidence >= 0.45
    assert not pred.needs_realtime


def test_realtime_phrasing_detects_realtime_flag() -> None:
    pred = _semantic().predict("cuánto está el dólar")
    assert pred.needs_realtime
    assert pred.realtime_confidence >= 0.45
    assert not pred.needs_action_tool


def test_trivial_chat_is_trivial_without_flags() -> None:
    pred = _semantic().predict("cuéntame un chiste")
    assert pred.difficulty == "trivial"
    assert not pred.needs_realtime
    assert not pred.needs_action_tool


def test_unknown_text_abstains_when_threshold_high() -> None:
    # The ambiguous diagonal (0.5,0.5) sits between clusters; a strict flag
    # threshold makes the model abstain rather than invent a flag.
    strict = _semantic(flag_threshold=0.99)
    pred = strict.predict("algo totalmente desconocido")
    assert not pred.needs_action_tool
    assert not pred.needs_realtime


def test_empty_seed_rejected() -> None:
    with pytest.raises(ValueError, match="empty"):
        SemanticClassifier(_FakeEmbedder(), seed=[])


def test_make_semantic_none_without_embeddings(monkeypatch: pytest.MonkeyPatch) -> None:
    def _no_st(name: str) -> object | None:
        return None if name == "sentence_transformers" else object()

    monkeypatch.setattr(importlib.util, "find_spec", _no_st)
    assert make_semantic_classifier() is None


async def test_hybrid_keeps_rule_hits_authoritative() -> None:
    """A keyword hit (productivity noun) must NOT be overridden by the kNN."""
    hybrid = HybridClassifier(rule=RuleBasedClassifier())
    cls = await hybrid.classify("abre mi correo")
    assert cls.needs_action_tool  # rule productivity hit
    assert cls.needs_realtime is False


async def test_hybrid_refines_rule_miss_with_semantic() -> None:
    """A rule-miss (chitchat) that the kNN knows is trivial gets refined."""
    from jarvis_core.router.classifier import RuleBasedClassifier

    hybrid = HybridClassifier(rule=RuleBasedClassifier())
    hybrid._semantic = _semantic()  # inject the built detector directly
    cls = await hybrid.classify("cuéntame un chiste")
    assert cls.difficulty == "trivial"
    assert not cls.needs_realtime
    assert not cls.needs_action_tool


async def test_hybrid_non_blocking_before_build() -> None:
    """First rule-miss turn returns the rule default while the kNN builds."""
    from jarvis_core.router.classifier import RuleBasedClassifier

    hybrid = HybridClassifier(rule=RuleBasedClassifier())
    cls = await hybrid.classify("cuéntame un chiste")  # triggers background build
    # Not built synchronously → falls back to the rule default (standard).
    assert cls.difficulty == "standard"
    assert hybrid._build_task is not None
    await hybrid._build_task  # wait for the real build to finish (no crash)


async def test_hybrid_sensitivity_stays_from_rules() -> None:
    """kNN refines difficulty/flags; sensitivity remains keyword-driven."""
    hybrid = HybridClassifier(rule=RuleBasedClassifier())
    hybrid._semantic = _semantic()
    cls = await hybrid.classify("hola qué tal")
    assert cls.sensitivity == "technical-public"
    assert cls.difficulty == "trivial"


@pytest.mark.skipif(not _HAS_ST, reason="sentence_transformers not installed")
def test_real_model_handles_held_out_phrases() -> None:
    """End-to-end with the actual embedder + shipped seed file (Router v2)."""
    detector = make_semantic_classifier()
    assert detector is not None
    # Real phrasings from the handoffs that keyword rules must NOT need to cover.
    p1 = detector.predict("muéstrame mi correo")
    assert p1.needs_action_tool, p1
    assert not p1.needs_realtime, p1
    p2 = detector.predict("precio del bitcoin ahora")
    assert p2.needs_realtime, p2
    assert not p2.needs_action_tool, p2
    p3 = detector.predict("hola qué tal")
    assert p3.difficulty == "trivial", p3
    assert not p3.needs_realtime, p3
    assert not p3.needs_action_tool, p3


@pytest.mark.skipif(not _HAS_ST, reason="sentence_transformers not installed")
def test_real_model_expanded_seed_natural_phrases() -> None:
    """Natural phrasings added 2026-08-28 (browser follow-ups, realtime, hard)."""
    detector = make_semantic_classifier()
    assert detector is not None
    cases = [
        ("muéstrame el penúltimo correo", "standard", False, True),
        ("qué tengo en el correo sin leer", "standard", False, True),
        ("cuándo es mi próxima reunión", "standard", False, True),
        ("agenda una reunión con juan el lunes", "standard", False, True),
        ("cómo está el dólar hoy en chile", "standard", True, False),
        ("precio de la bencina hoy", "standard", True, False),
        ("resultados del fútbol de hoy", "standard", True, False),
        ("revisa este código y dime qué falla", "hard", False, False),
        ("escribe una api rest con fastapi", "hard", False, False),
        ("cuéntame un dato curioso", "trivial", False, False),
        ("buenas noches", "trivial", False, False),
        ("pon música", "trivial", False, True),
    ]
    for text, want_diff, want_rt, want_act in cases:
        p = detector.predict(text)
        assert p.difficulty == want_diff, (text, p)
        assert p.needs_realtime == want_rt, (text, p)
        assert p.needs_action_tool == want_act, (text, p)


@pytest.mark.skipif(not _HAS_ST, reason="sentence_transformers not installed")
@pytest.mark.asyncio
async def test_hybrid_real_round_trip() -> None:
    """The full HybridClassifier path with the real embedder + seed."""
    hybrid = HybridClassifier()
    # First rule-miss turn kicks off the background build; wait for it so the
    # subsequent turns use the real semantic head.
    await hybrid.classify("cuéntame un chiste")
    assert hybrid._build_task is not None
    await hybrid._build_task
    # Rule-miss phrasings (no keyword) that only the kNN can tell apart.
    for text, want_diff, want_rt, want_act in [
        ("muéstrame mi correo", "standard", False, True),
        ("precio del bitcoin ahora", "standard", True, False),
        ("cuéntame un chiste", "trivial", False, False),
        ("abre mi correo", "standard", False, True),  # keyword hit stays
    ]:
        cls = await hybrid.classify(text)
        assert cls.difficulty == want_diff, (text, cls)
        assert cls.needs_realtime == want_rt, (text, cls)
        assert cls.needs_action_tool == want_act, (text, cls)
