"""Tests for SessionConsentCache (session-scoped consent memory)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel

from jarvis_core.tools.base import Tool, ToolContext
from jarvis_core.tools.session_consent import SessionConsentCache


class _NoArgs(BaseModel):
    pass


def _make_tool(name: str, sensitivity: str) -> Tool[Any, Any]:
    class _T(Tool[_NoArgs, dict[str, Any]]):
        args_schema = _NoArgs

        async def execute(self, args: _NoArgs, ctx: ToolContext) -> dict[str, Any]:
            return {}

    _T.name = name
    _T.description = f"test tool {name}"
    _T.sensitivity = sensitivity  # type: ignore[assignment]
    return _T()


class _CountingProvider:
    def __init__(self, answers: list[bool]) -> None:
        self.calls = 0
        self._answers = answers

    async def __call__(self, tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
        answer = self._answers[min(self.calls, len(self._answers) - 1)]
        self.calls += 1
        return answer


_CTX = ToolContext(initiator="user")


@pytest.mark.asyncio
async def test_confirm_yes_is_remembered_for_the_session() -> None:
    provider = _CountingProvider([True])
    cached = SessionConsentCache().wrap(provider)
    tool = _make_tool("shell_run", "confirm")

    assert await cached(tool, _NoArgs(), _CTX) is True
    assert await cached(tool, _NoArgs(), _CTX) is True
    assert await cached(tool, _NoArgs(), _CTX) is True
    assert provider.calls == 1  # prompted once


@pytest.mark.asyncio
async def test_confirm_no_is_not_cached() -> None:
    provider = _CountingProvider([False, True])
    cached = SessionConsentCache().wrap(provider)
    tool = _make_tool("file_write", "confirm")

    assert await cached(tool, _NoArgs(), _CTX) is False
    assert await cached(tool, _NoArgs(), _CTX) is True  # re-prompted, now yes
    assert await cached(tool, _NoArgs(), _CTX) is True  # cached from here on
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_dangerous_always_reprompts() -> None:
    provider = _CountingProvider([True])
    cached = SessionConsentCache().wrap(provider)
    tool = _make_tool("wipe_disk", "dangerous")

    assert await cached(tool, _NoArgs(), _CTX) is True
    assert await cached(tool, _NoArgs(), _CTX) is True
    assert provider.calls == 2  # no caching for dangerous


@pytest.mark.asyncio
async def test_grant_is_per_tool() -> None:
    provider = _CountingProvider([True])
    cached = SessionConsentCache().wrap(provider)

    assert await cached(_make_tool("shell_run", "confirm"), _NoArgs(), _CTX) is True
    assert await cached(_make_tool("app_launch", "confirm"), _NoArgs(), _CTX) is True
    assert provider.calls == 2  # each tool prompts its own first time


@pytest.mark.asyncio
async def test_caches_are_independent_sessions() -> None:
    provider = _CountingProvider([True])
    tool = _make_tool("shell_run", "confirm")

    assert await SessionConsentCache().wrap(provider)(tool, _NoArgs(), _CTX) is True
    assert await SessionConsentCache().wrap(provider)(tool, _NoArgs(), _CTX) is True
    assert provider.calls == 2  # a new session prompts again
