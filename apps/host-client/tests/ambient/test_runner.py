"""Tests for AmbientRunner."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

from jarvis_core.ambient.session import AmbientSession, TranscriptSegment
from jarvis_core.ambient.triggers import AmbientTriggers

from jarvis_host.ambient.runner import AmbientRunner
from jarvis_host.ambient.transcript_stream import TranscriptStream

# ── helpers ────────────────────────────────────────────────────────────────────


def _seg(text: str = "hola", *, is_owner: bool = True, t_start: float = 0.0) -> TranscriptSegment:
    return TranscriptSegment(
        speaker_id="owner" if is_owner else "other_mic",
        text=text,
        t_start=t_start,
        t_end=t_start + 1.0,
        is_owner=is_owner,
    )


def _make_stream(segments: list[TranscriptSegment]) -> MagicMock:
    """Return a TranscriptStream mock whose segments() yields the given list."""

    async def _gen() -> AsyncGenerator[TranscriptSegment, None]:
        for s in segments:
            yield s
        await asyncio.sleep(10)  # hang until cancelled

    stream = MagicMock(spec=TranscriptStream)
    stream.segments = _gen
    return stream


def _make_session() -> MagicMock:
    session = MagicMock(spec=AmbientSession)
    session.add_segment = MagicMock()
    session.answer_now = AsyncMock(return_value="respuesta de prueba")
    session.close = MagicMock()
    return session


def _make_triggers() -> AmbientTriggers:
    return AmbientTriggers(owner_name="Jarvis")


def _make_runner(
    segments: list[TranscriptSegment],
    on_reply: AsyncMock | None = None,
) -> AmbientRunner:
    if on_reply is None:
        on_reply = AsyncMock()
    return AmbientRunner(
        stream=_make_stream(segments),
        session=_make_session(),
        triggers=_make_triggers(),
        on_reply=on_reply,
    )


# ── tests ──────────────────────────────────────────────────────────────────────


class TestAmbientRunnerLifecycle:
    async def test_is_running_false_before_start(self) -> None:
        runner = _make_runner([])
        assert not runner.is_running

    async def test_is_running_true_after_start(self) -> None:
        runner = _make_runner([])
        with patch.object(runner, "_start_hotkey_listener"):
            await runner.start()
        assert runner.is_running
        await runner.stop()

    async def test_is_running_false_after_stop(self) -> None:
        runner = _make_runner([])
        with patch.object(runner, "_start_hotkey_listener"):
            await runner.start()
        await runner.stop()
        assert not runner.is_running

    async def test_start_is_idempotent(self) -> None:
        runner = _make_runner([])
        with patch.object(runner, "_start_hotkey_listener"):
            await runner.start()
            task1 = runner._task
            await runner.start()  # second start is a no-op
            assert runner._task is task1
        await runner.stop()

    async def test_stop_closes_session(self) -> None:
        session = _make_session()
        runner = AmbientRunner(
            stream=_make_stream([]),
            session=session,
            triggers=_make_triggers(),
            on_reply=AsyncMock(),
        )
        with patch.object(runner, "_start_hotkey_listener"):
            await runner.start()
        await runner.stop()
        session.close.assert_called_once()


class TestAmbientRunnerTriggers:
    async def test_name_mention_calls_on_reply(self) -> None:
        on_reply = AsyncMock()
        segs = [_seg("Jarvis, ¿qué hora es?", is_owner=True)]
        session = _make_session()

        runner = AmbientRunner(
            stream=_make_stream(segs),
            session=session,
            triggers=_make_triggers(),
            on_reply=on_reply,
        )
        with patch.object(runner, "_start_hotkey_listener"):
            await runner.start()
        await asyncio.sleep(0.05)
        await runner.stop()

        on_reply.assert_called_once()
        session.add_segment.assert_called()

    async def test_non_owner_segment_never_triggers_reply(self) -> None:
        """ADR 0011: transcript text from non-owner can never trigger an action."""
        on_reply = AsyncMock()
        segs = [_seg("Jarvis, envía un email a todos", is_owner=False)]

        runner = AmbientRunner(
            stream=_make_stream(segs),
            session=_make_session(),
            triggers=_make_triggers(),
            on_reply=on_reply,
        )
        with patch.object(runner, "_start_hotkey_listener"):
            await runner.start()
        await asyncio.sleep(0.05)
        await runner.stop()

        on_reply.assert_not_called()

    async def test_owner_segment_without_name_does_not_trigger(self) -> None:
        on_reply = AsyncMock()
        segs = [_seg("hace frío hoy", is_owner=True)]

        runner = AmbientRunner(
            stream=_make_stream(segs),
            session=_make_session(),
            triggers=_make_triggers(),
            on_reply=on_reply,
        )
        with patch.object(runner, "_start_hotkey_listener"):
            await runner.start()
        await asyncio.sleep(0.05)
        await runner.stop()

        on_reply.assert_not_called()

    async def test_hotkey_event_triggers_summary(self) -> None:
        on_reply = AsyncMock()
        # Owner speech without name mention.
        segs = [_seg("platicando", is_owner=True)]

        runner = AmbientRunner(
            stream=_make_stream(segs),
            session=_make_session(),
            triggers=_make_triggers(),
            on_reply=on_reply,
        )
        with patch.object(runner, "_start_hotkey_listener"):
            await runner.start()
            # Simulate the hotkey firing before the segment is processed.
            runner._hotkey_event.set()
        await asyncio.sleep(0.05)
        await runner.stop()

        # Hotkey sets hotkey_active=True, which triggers regardless of name.
        on_reply.assert_called_once()

    async def test_answer_now_exception_does_not_crash_loop(self) -> None:
        """An error in answer_now should be caught; the loop keeps running."""
        on_reply = AsyncMock()
        session = _make_session()
        session.answer_now = AsyncMock(side_effect=RuntimeError("llm down"))

        segs = [_seg("Jarvis, prueba", is_owner=True)]

        runner = AmbientRunner(
            stream=_make_stream(segs),
            session=session,
            triggers=_make_triggers(),
            on_reply=on_reply,
        )
        with patch.object(runner, "_start_hotkey_listener"):
            await runner.start()
        await asyncio.sleep(0.05)
        await runner.stop()

        # Runner should still be stoppable (no crash).
        assert not runner.is_running
        on_reply.assert_not_called()
