"""Unit tests for the y/n confirmation gate consumer.

Exercises `JarvisApp._consume_for_pending_confirm` with a lightweight stub
(no full Textual app). The contract under test is the fix for the voice/worker
race: while a confirmation is pending, *all* input is consumed by the gate
(return True) so it never spawns a new exclusive worker that would cancel the
one holding the gate open. Only a clear yes/no resolves the future.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from pydantic import BaseModel

from jarvis_tui.app import JarvisApp


class _FakeConv:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def add_system_message(self, m: str) -> None:
        self.messages.append(m)


class _FakeLog:
    def __init__(self) -> None:
        self.pushed: list[str] = []

    def push(self, m: str, **_: Any) -> None:
        self.pushed.append(m)


class _Fake:
    """Minimal stand-in carrying just what the method touches."""

    _CONFIRM_YES = JarvisApp._CONFIRM_YES
    _CONFIRM_NO = JarvisApp._CONFIRM_NO

    def __init__(self, future: asyncio.Future[bool] | None) -> None:
        self._confirm_pending = future
        self.conv = _FakeConv()
        self.log = _FakeLog()

    def query_one(self, selector: str, _type: Any = None) -> Any:
        return self.conv if "conversation" in selector else self.log


def _consume(fake: _Fake, text: str) -> bool:
    return JarvisApp._consume_for_pending_confirm(fake, text)  # type: ignore[arg-type]


async def test_no_pending_returns_false() -> None:
    assert _consume(_Fake(None), "hola") is False


async def test_yes_resolves_true_and_is_consumed() -> None:
    fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
    fake = _Fake(fut)
    assert _consume(fake, "sí") is True
    assert fut.result() is True


@pytest.mark.parametrize(
    "token",
    ["y", "yes", "ok", "dale", "confirmo", "Sí.", "sí, claro", "sí señor", "dale, envíalo"],
)
async def test_various_yes_tokens(token: str) -> None:
    # Word-membership matching: spoken/STT answers with punctuation or extra
    # words must still resolve True.
    fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
    assert _consume(_Fake(fut), token) is True
    assert fut.result() is True


async def test_no_resolves_false_and_notifies() -> None:
    fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
    fake = _Fake(fut)
    assert _consume(fake, "cancela") is True
    assert fut.result() is False
    assert any("cancel" in m.lower() for m in fake.conv.messages)


async def test_ambiguous_input_is_swallowed_not_resolved() -> None:
    # The crucial guarantee: ambiguous text (e.g. stray voice transcript) is
    # consumed (True → no new worker) but does NOT resolve the gate.
    fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
    fake = _Fake(fut)
    assert _consume(fake, "envíame otro correo a Ana") is True
    assert not fut.done()
    assert fake.log.pushed  # logged that it ignored ambiguous input


async def test_already_resolved_future_returns_false() -> None:
    fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
    fut.set_result(True)
    assert _consume(_Fake(fut), "sí") is False


# ── Integration: real app, real event loop ─────────────────────────────


class _Args(BaseModel):
    to: str = "javier@example.com"
    subject: str = "x"


class _ToolStub:
    name = "gmail_send"


async def test_tui_confirm_resolves_on_typed_y() -> None:
    """End-to-end in the Textual harness: `_tui_confirm` blocks, the user types
    `y`, the future resolves True. This is the gate the dispatcher awaits."""
    app = JarvisApp()
    async with app.run_test(headless=True) as pilot:
        task: asyncio.Task[bool] = asyncio.ensure_future(
            app._tui_confirm(_ToolStub(), _Args(), None)
        )
        await pilot.pause()  # let _tui_confirm create the future + print the gate
        assert app._confirm_pending is not None
        assert not app._confirm_pending.done()
        await pilot.press("y")
        await pilot.press("enter")
        granted = await asyncio.wait_for(task, timeout=3)
        assert granted is True


async def test_tui_confirm_denies_on_typed_n() -> None:
    app = JarvisApp()
    async with app.run_test(headless=True) as pilot:
        task: asyncio.Task[bool] = asyncio.ensure_future(
            app._tui_confirm(_ToolStub(), _Args(), None)
        )
        await pilot.pause()
        await pilot.press("n")
        await pilot.press("enter")
        granted = await asyncio.wait_for(task, timeout=3)
        assert granted is False


async def test_tui_confirm_remembers_grant_and_skips_prompt(tmp_path: Any) -> None:
    """First grant is persisted; a second call to the same tool auto-confirms
    without a prompt (no pending future)."""
    app = JarvisApp()
    async with app.run_test(headless=True) as pilot:
        app._consent_state_path = tmp_path / "consent.json"
        # First call: prompt, confirm with y → persisted.
        task: asyncio.Task[bool] = asyncio.ensure_future(
            app._tui_confirm(_ToolStub(), _Args(), None)
        )
        await pilot.pause()
        await pilot.press("y")
        await pilot.press("enter")
        assert await asyncio.wait_for(task, timeout=3) is True
        # Second call: remembered → returns True immediately, never sets a gate.
        granted = await asyncio.wait_for(app._tui_confirm(_ToolStub(), _Args(), None), timeout=3)
        assert granted is True
        assert app._confirm_pending is None
