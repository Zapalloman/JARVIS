"""Builtin tools: get_time + recall."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import ValidationError

from jarvis_core.tools import ToolContext, ToolError, ToolValidationError
from jarvis_core.tools.builtins import GetTimeTool, RecallTool

# ── get_time ─────────────────────────────────────────────────────────


async def test_get_time_returns_utc_only() -> None:
    out = await GetTimeTool().execute(
        GetTimeTool.args_schema(timezone=None),
        ToolContext(),
    )
    assert "utc" in out
    assert "timestamp" in out
    assert "human_utc" in out
    assert len(out["human_utc"]) == 5  # HH:MM
    assert "local" not in out
    assert "human_local" not in out


async def test_get_time_with_named_zone() -> None:
    out = await GetTimeTool().execute(
        GetTimeTool.args_schema(timezone="America/Santiago"),
        ToolContext(),
    )
    assert out["timezone"] == "America/Santiago"
    assert "local" in out
    assert "human_local" in out
    assert len(out["human_local"]) == 5  # HH:MM
    assert "human_date" in out
    assert "human_date_en" in out
    assert any(
        m in out["human_date_en"]
        for m in [
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ]
    )
    # date string includes a Spanish month name
    assert any(
        m in out["human_date"]
        for m in [
            "enero",
            "febrero",
            "marzo",
            "abril",
            "mayo",
            "junio",
            "julio",
            "agosto",
            "septiembre",
            "octubre",
            "noviembre",
            "diciembre",
        ]
    )


async def test_get_time_unknown_zone_raises() -> None:
    with pytest.raises(ValueError, match="unknown timezone"):
        await GetTimeTool().execute(
            GetTimeTool.args_schema(timezone="Mars/Olympus"),
            ToolContext(),
        )


# ── recall ───────────────────────────────────────────────────────────


@dataclass
class _Hit:
    turn_id: str
    session_id: str
    role: str
    text: str
    created_at: str
    distance: float


class _MemStub:
    def __init__(self, hits: list[_Hit]) -> None:
        self._hits = hits
        self.last_query: str | None = None
        self.last_k: int | None = None

    async def recall(self, query: str, k: int = 5) -> list[_Hit]:
        self.last_query = query
        self.last_k = k
        return self._hits


async def test_recall_returns_serialized_hits() -> None:
    mem = _MemStub(
        [
            _Hit(
                turn_id="t1",
                session_id="s1",
                role="user",
                text="hola",
                created_at="2026-05-03T00:00:00Z",
                distance=0.1,
            )
        ]
    )
    out = await RecallTool().execute(
        RecallTool.args_schema(query="hola", k=3),
        ToolContext(memory=mem),
    )
    assert mem.last_query == "hola"
    assert mem.last_k == 3
    assert out == [
        {
            "turn_id": "t1",
            "session_id": "s1",
            "role": "user",
            "text": '<untrusted source="conversation-history">hola</untrusted>',
            "created_at": "2026-05-03T00:00:00Z",
            "distance": 0.1,
        }
    ]


async def test_recall_without_memory_raises() -> None:
    with pytest.raises(ToolError, match=r"ctx\.memory"):
        await RecallTool().execute(
            RecallTool.args_schema(query="x"),
            ToolContext(memory=None),
        )


def test_recall_args_validate_k_bounds() -> None:
    with pytest.raises(ValidationError):
        RecallTool.args_schema(query="x", k=0)
    with pytest.raises(ValidationError):
        RecallTool.args_schema(query="x", k=51)


# ── End-to-end via dispatcher ────────────────────────────────────────


async def test_get_time_via_dispatcher() -> None:
    """Smoke: builtin tool wired into the dispatcher executes."""
    from jarvis_core.tools import ToolDispatcher

    d = ToolDispatcher()
    d.register(GetTimeTool())
    out: dict[str, Any] = await d.dispatch("get_time", {"timezone": None})
    assert "utc" in out


async def test_recall_via_dispatcher_with_memory() -> None:
    from jarvis_core.tools import ToolDispatcher

    mem = _MemStub([])
    d = ToolDispatcher()
    d.register(RecallTool())
    out = await d.dispatch(
        "recall",
        {"query": "anything", "k": 1},
        ToolContext(memory=mem),
    )
    assert out == []
    assert mem.last_query == "anything"


async def test_recall_via_dispatcher_validates_args() -> None:
    from jarvis_core.tools import ToolDispatcher

    d = ToolDispatcher()
    d.register(RecallTool())
    with pytest.raises(ToolValidationError):
        await d.dispatch("recall", {"query": "", "k": 1})  # min_length=1
