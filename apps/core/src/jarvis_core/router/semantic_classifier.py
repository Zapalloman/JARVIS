"""Hybrid request classifier (Router v2, Phase 5.0 sub-phase b).

Replaces the keyword-only default bucket with a semantic kNN over embeddings —
without ever asking a generative LLM for a JSON classification (the failure mode
the original ``Classifier`` hit, see docs/roadmap.md §5.0).

Architecture (deliberately minimal, no JSON, no LLM):

- ``RuleBasedClassifier`` stays as the zero-cost fast path and is **authoritative
  when it hits a keyword**: coding/personal/productivity/realtime/action/chitchat
  patterns are unambiguous and cost nothing.
- Only the *rule-miss* bucket — the plain "standard/technical-public, no flags"
  default that keyword rules can't tell apart — falls through to a kNN over the
  seed (``seeds/semantic_classifier_seed.jsonl``). Each axis (difficulty,
  needs_realtime, needs_action_tool) is predicted by majority class among the
  top-k nearest neighbours, sharing a single input embedding.
- Per-axis confidence gates: a weak kNN match keeps the rule default instead of
  flapping, so unknown queries degrade to the same safe behaviour as today.

The embedder loads lazily in the background (first rule-miss turn returns the
rule result; later turns get the hybrid answer) — mirroring
:mod:`jarvis_core.router.browser_intent` so the cold model load never lands on a
user turn (KI-31 pattern).

Degrades cleanly: no ``sentence_transformers`` -> rules-only (same behaviour as
before this phase).
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from jarvis_core.memory.vector import Embedder
from jarvis_core.router.classifier import (
    Classification,
    Difficulty,
    RuleBasedClassifier,
)

__all__ = [
    "HybridClassifier",
    "SemanticPrediction",
    "make_semantic_classifier",
]

log = logging.getLogger(__name__)

_SEED_PATH: Final[Path] = Path(__file__).parent / "seeds" / "semantic_classifier_seed.jsonl"

# Tuned conservatively: only trust a kNN axis when its winning class clearly
# dominates the top-k vote. Confidence is the winner's *similarity-weighted
# share* of the vote (sim^2 weights) — a lone near-exact match outvotes a tail
# of weak neighbours, which count-majority kNN gets wrong under class imbalance
# (observed live: "cuéntame un chiste" lost to 4 irrelevant ~0.46 neighbours).
# Clear cases sit >= 0.6; weak/ambiguous land ~0.4-0.5 and keep the rule default.
_DEFAULT_TOP_K: Final[int] = 5
_DEFAULT_SIM_POWER: Final[float] = 2.0
_DEFAULT_DIFFICULTY_THRESHOLD: Final[float] = 0.50
_DEFAULT_FLAG_THRESHOLD: Final[float] = 0.55


class _Unset:
    """Sentinel for a not-yet-built semantic detector (distinct from None)."""


_UNSET: Final[_Unset] = _Unset()


@dataclass(frozen=True, slots=True)
class _SeedRow:
    """One labeled example from the seed file."""

    text: str
    difficulty: str
    needs_realtime: bool
    needs_action_tool: bool


@dataclass(frozen=True, slots=True)
class _SeedExample:
    text: str
    vector: tuple[float, ...]
    difficulty: str
    needs_realtime: bool
    needs_action_tool: bool


@dataclass(frozen=True, slots=True)
class SemanticPrediction:
    """Per-axis kNN outcome for one input. Confidence is the winning class's
    similarity-weighted share of the top-k vote (sim^2 weights), in [0, 1]."""

    difficulty: Difficulty
    difficulty_confidence: float
    needs_realtime: bool
    realtime_confidence: float
    needs_action_tool: bool
    action_confidence: float


def _load_seed(path: Path) -> list[_SeedRow]:
    """Read ``{"text", "difficulty", "needs_realtime", "needs_action_tool"}`` JSONL."""
    rows: list[_SeedRow] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            rows.append(
                _SeedRow(
                    text=str(obj["text"]),
                    difficulty=str(obj["difficulty"]),
                    needs_realtime=bool(obj["needs_realtime"]),
                    needs_action_tool=bool(obj["needs_action_tool"]),
                )
            )
        except (json.JSONDecodeError, KeyError):  # pragma: no cover - defensive
            log.warning("skipping malformed semantic-classifier seed line: %r", line)
    return rows


def _cosine(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """Dot product; inputs are already L2-normalized embeddings."""
    return sum(x * y for x, y in zip(a, b, strict=True))


class SemanticClassifier:
    """Embedding kNN: difficulty + realtime/action flags for a request."""

    def __init__(
        self,
        embedder: Embedder,
        *,
        seed: list[_SeedRow] | None = None,
        top_k: int = _DEFAULT_TOP_K,
        sim_power: float = _DEFAULT_SIM_POWER,
        difficulty_threshold: float = _DEFAULT_DIFFICULTY_THRESHOLD,
        flag_threshold: float = _DEFAULT_FLAG_THRESHOLD,
    ) -> None:
        rows = seed if seed is not None else _load_seed(_SEED_PATH)
        if not rows:
            raise ValueError("semantic-classifier seed is empty")
        self._examples = [
            _SeedExample(
                text=r.text,
                vector=tuple(embedder.embed(r.text)),
                difficulty=r.difficulty,
                needs_realtime=r.needs_realtime,
                needs_action_tool=r.needs_action_tool,
            )
            for r in rows
        ]
        self._embedder = embedder
        self._top_k = max(1, min(top_k, len(self._examples)))
        self._sim_power = sim_power
        self._difficulty_threshold = difficulty_threshold
        self._flag_threshold = flag_threshold

    def predict(self, text: str) -> SemanticPrediction:
        query = tuple(self._embedder.embed(text))
        scored = sorted(
            ((_cosine(query, ex.vector), ex) for ex in self._examples),
            key=lambda pair: pair[0],
            reverse=True,
        )[: self._top_k]
        p = self._sim_power

        # Difficulty: winner by weighted vote; confidence = its share of total.
        diff_weights: dict[str, float] = {}
        for sim, ex in scored:
            diff_weights[ex.difficulty] = diff_weights.get(ex.difficulty, 0.0) + sim**p
        total_weight = sum(diff_weights.values())
        winning_diff = max(diff_weights, key=lambda k: diff_weights[k])
        diff_conf = diff_weights[winning_diff] / total_weight if total_weight else 0.0

        # Flags: binary weighted vote; confidence = winner's share of the pair.
        rt_pos = sum(sim**p for sim, _ in scored if _.needs_realtime)
        rt_neg = sum(sim**p for sim, _ in scored if not _.needs_realtime)
        rt_is_pos = rt_pos > rt_neg
        rt_conf = (rt_pos / (rt_pos + rt_neg)) if (rt_pos + rt_neg) else 0.0
        if not rt_is_pos:
            rt_conf = 1.0 - rt_conf

        act_pos = sum(sim**p for sim, _ in scored if _.needs_action_tool)
        act_neg = sum(sim**p for sim, _ in scored if not _.needs_action_tool)
        act_is_pos = act_pos > act_neg
        act_conf = (act_pos / (act_pos + act_neg)) if (act_pos + act_neg) else 0.0
        if not act_is_pos:
            act_conf = 1.0 - act_conf

        return SemanticPrediction(
            difficulty=winning_diff,  # type: ignore[arg-type]
            difficulty_confidence=diff_conf,
            needs_realtime=rt_is_pos and rt_conf >= self._flag_threshold,
            realtime_confidence=rt_conf,
            needs_action_tool=act_is_pos and act_conf >= self._flag_threshold,
            action_confidence=act_conf,
        )


def make_semantic_classifier(
    *,
    top_k: int = _DEFAULT_TOP_K,
    difficulty_threshold: float = _DEFAULT_DIFFICULTY_THRESHOLD,
    flag_threshold: float = _DEFAULT_FLAG_THRESHOLD,
) -> SemanticClassifier | None:
    """Build the kNN head, or ``None`` when embeddings are unavailable."""
    if importlib.util.find_spec("sentence_transformers") is None:
        log.info(
            "sentence_transformers not installed — semantic classifier disabled; "
            "router falls back to keyword rules"
        )
        return None
    from jarvis_core.memory.embedder import make_embedder
    from jarvis_core.memory.episodic import SharedModelEmbedder

    # Multilingual model shared with history recall first: the English-only
    # default flagged Spanish chit-chat ("te amo", "me voy a dormir") as tool
    # actions. The default embedder stays as the fallback.
    for embedder in (SharedModelEmbedder(), make_embedder()):
        try:
            return SemanticClassifier(
                embedder,
                top_k=top_k,
                difficulty_threshold=difficulty_threshold,
                flag_threshold=flag_threshold,
            )
        except Exception:  # pragma: no cover - never break routing on a seed/model error
            log.warning(
                "semantic classifier unavailable with %s",
                type(embedder).__name__,
                exc_info=True,
            )
    log.error("failed to build semantic classifier; falling back to rules")
    return None


# The rule-miss bucket: the plain default classification keyword rules produce
# when nothing unambiguous matched. Everything else is trusted to the rules.
def _is_rule_miss(cls: Classification) -> bool:
    return (
        cls.difficulty == "standard"
        and cls.sensitivity == "technical-public"
        and not cls.needs_realtime
        and not cls.needs_action_tool
    )


class HybridClassifier:
    """Rules fast-path + semantic kNN for the ambiguous bucket.

    Implements the same ``async classify(text) -> Classification`` contract as
    ``RuleBasedClassifier``/``Classifier`` so the router swaps it in without
    knowing the internals. Non-blocking: until the semantic detector is built
    (background), or when embeddings are unavailable, it behaves exactly like
    the rule classifier.
    """

    def __init__(
        self,
        *,
        rule: RuleBasedClassifier | None = None,
        difficulty_threshold: float = _DEFAULT_DIFFICULTY_THRESHOLD,
        flag_threshold: float = _DEFAULT_FLAG_THRESHOLD,
    ) -> None:
        self._rule = rule if rule is not None else RuleBasedClassifier()
        self._difficulty_threshold = difficulty_threshold
        self._flag_threshold = flag_threshold
        self._semantic: SemanticClassifier | None | _Unset = _UNSET
        self._build_task: asyncio.Task[None] | None = None

    async def classify(self, text: str) -> Classification:
        rule_cls = await self._rule.classify(text)
        if not _is_rule_miss(rule_cls):
            # Unambiguous per keywords — the fast path stays authoritative.
            return rule_cls
        self._start_build()
        if not isinstance(self._semantic, SemanticClassifier):
            # Not built yet (or embeddings unavailable) — rule default is safe.
            return rule_cls
        pred = await asyncio.to_thread(self._semantic.predict, text)
        return self._combine(rule_cls, pred)

    def _combine(self, rule_cls: Classification, pred: SemanticPrediction) -> Classification:
        """Merge kNN into the rule default, gated per axis by confidence."""
        difficulty = (
            pred.difficulty
            if pred.difficulty_confidence >= self._difficulty_threshold
            else rule_cls.difficulty
        )
        needs_realtime = (
            pred.needs_realtime
            if pred.realtime_confidence >= self._flag_threshold
            else rule_cls.needs_realtime
        )
        needs_action_tool = (
            pred.needs_action_tool
            if pred.action_confidence >= self._flag_threshold
            else rule_cls.needs_action_tool
        )
        rationale = (
            f"hybrid kNN: diff={pred.difficulty}({pred.difficulty_confidence:.2f}) "
            f"rt={pred.needs_realtime}({pred.realtime_confidence:.2f}) "
            f"act={pred.needs_action_tool}({pred.action_confidence:.2f})"
        )
        return Classification(
            difficulty=difficulty,
            sensitivity=rule_cls.sensitivity,
            rationale=rationale,
            needs_realtime=needs_realtime,
            needs_action_tool=needs_action_tool,
        )

    def _start_build(self) -> None:
        """Kick off building the semantic head in the background, exactly once."""
        if not isinstance(self._semantic, _Unset):
            return  # already built (detector or cached None)
        if self._build_task is not None and not self._build_task.done():
            return  # build already in flight

        async def _build() -> None:
            self._semantic = await asyncio.to_thread(make_semantic_classifier)

        self._build_task = asyncio.create_task(_build())
