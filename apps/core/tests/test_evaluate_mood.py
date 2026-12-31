"""Tests for scripts/evaluate_mood.py (no network: a fake provider answers)."""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

from jarvis_core.llm.base import ChatMessage, ChatResponse
from jarvis_core.mood import EMOTIONS


def _load() -> ModuleType:
    path = Path(__file__).resolve().parents[3] / "scripts" / "evaluate_mood.py"
    spec = importlib.util.spec_from_file_location("evaluate_mood", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["evaluate_mood"] = module
    spec.loader.exec_module(module)
    return module


em = _load()


class _Fake:
    def __init__(self, reply: Any) -> None:
        self._reply = reply
        self.seen: list[list[ChatMessage]] = []

    async def chat(self, messages: list[ChatMessage], **_: Any) -> ChatResponse:
        self.seen.append(messages)
        text = self._reply(messages) if callable(self._reply) else self._reply
        return ChatResponse(content=text, model="fake", provider="fake")


def test_battery_has_40_cases_5_per_emotion_with_unique_ids() -> None:
    assert len(em.CASES) == 40
    assert len({c.id for c in em.CASES}) == 40
    per = {e: sum(c.expected == e for c in em.CASES) for e in EMOTIONS}
    assert set(per.values()) == {5}
    assert all(c.turns[-1][0] == "user" for c in em.CASES)


def test_messages_carry_mood_directive_and_the_conversation() -> None:
    case = next(c for c in em.CASES if len(c.turns) > 1)
    msgs = em.build_messages(case, now=datetime.now(UTC))
    assert msgs[0].role == "system"
    assert "[[mood" in msgs[0].content
    assert [(m.role, m.content) for m in msgs[1:]] == list(case.turns)


def test_score_accepts_tag_and_strips_thinking() -> None:
    case = next(c for c in em.CASES if c.id == "calm-greeting")
    r = em.score(case, "<think>hmm</think>[[mood calm 0.2 0.1 0.2]] Buenos días, señor.", 1.0)
    assert r.tag_present
    assert r.acceptable
    assert not r.leaked
    assert r.visible == "Buenos días, señor."


def test_score_flags_other_tag_shapes_as_leaks() -> None:
    case = em.CASES[0]
    for raw in (
        "[mood calm 0.2 0.1 0.2] Hola",
        "(mood: calm) Hola",
        "Hola. mood: calm",
        "calm 0.2 0.1 0.3 Hola",
    ):
        r = em.score(case, raw, 0.1)
        assert r.leaked, raw
        assert not r.tag_present


def test_score_wrong_emotion_and_missing_tag() -> None:
    case = next(c for c in em.CASES if c.id == "concerned-sick")
    assert not em.score(case, "[[mood amused]] Vaya.", 0.1).acceptable
    missing = em.score(case, "Lo siento, señor.", 0.1)
    assert not missing.tag_present
    assert not missing.acceptable
    assert not missing.leaked


async def test_evaluate_and_summarize_end_to_end() -> None:
    by_id = {c.turns[-1][1]: c.expected for c in em.CASES}
    fake = _Fake(lambda msgs: f"[[mood {by_id[msgs[-1].content]}]] Sí, señor.")
    results = await em.evaluate(fake, model=None)
    summary = em.summarize(results)
    assert summary["cases"] == 40
    assert summary["accuracy"] == 1.0
    assert summary["leaks"] == 0
    assert summary["passed"] is True
    assert summary["confusion"]["amused"] == {"amused": 5}


async def test_provider_errors_are_recorded_not_raised() -> None:
    class _Boom:
        async def chat(self, *_: Any, **__: Any) -> ChatResponse:
            raise RuntimeError("down")

    results = await em.evaluate(_Boom(), model=None, cases=em.CASES[:2])
    summary = em.summarize(results)
    assert summary["errors"] == 2
    assert summary["passed"] is False
