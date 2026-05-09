"""Tests for AmbientSession — rolling window, token budget, LLM operations."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from jarvis_core.ambient.session import AmbientSession, TranscriptSegment, _fmt_time
from jarvis_core.llm.base import ChatResponse, Usage


def _make_provider(reply: str = "Respuesta de prueba") -> MagicMock:
    provider = MagicMock()
    response = ChatResponse(
        content=reply,
        model="test-model",
        provider="test",
        usage=Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
    )
    provider.chat = AsyncMock(return_value=response)
    return provider


def _seg(
    text: str,
    *,
    speaker_id: str = "speaker_1",
    is_owner: bool = False,
    t_start: float = 0.0,
    t_end: float = 1.0,
) -> TranscriptSegment:
    return TranscriptSegment(
        speaker_id=speaker_id,
        text=text,
        t_start=t_start,
        t_end=t_end,
        is_owner=is_owner,
    )


class TestTranscriptSegment:
    def test_estimated_tokens_nonempty(self) -> None:
        seg = _seg("hola mundo")  # 10 chars → 10//4 = 2, max(1, 2) = 2
        assert seg.estimated_tokens() == 2

    def test_estimated_tokens_minimum_one(self) -> None:
        seg = _seg("hi")  # 2 chars → 2//4 = 0, max(1, 0) = 1
        assert seg.estimated_tokens() == 1

    def test_estimated_tokens_long(self) -> None:
        seg = _seg("x" * 400)  # 400 chars → 100 tokens
        assert seg.estimated_tokens() == 100


class TestRollingWindow:
    def test_add_segment_increments_count(self) -> None:
        session = AmbientSession(provider=_make_provider(), max_tokens=1000)
        session.add_segment(_seg("hola"))
        assert session.segment_count == 1

    def test_token_count_tracks_segments(self) -> None:
        session = AmbientSession(provider=_make_provider(), max_tokens=1000)
        seg = _seg("hola mundo")
        session.add_segment(seg)
        assert session.estimated_tokens == seg.estimated_tokens()

    def test_oldest_dropped_when_over_budget(self) -> None:
        # Budget = 5 tokens; each segment ≈ 100 tokens (400 chars).
        session = AmbientSession(provider=_make_provider(), max_tokens=5)
        seg_a = _seg("A" * 400, speaker_id="s1", t_start=1.0)
        seg_b = _seg("B" * 400, speaker_id="s2", t_start=2.0)
        session.add_segment(seg_a)
        session.add_segment(seg_b)
        # seg_a should have been evicted; only seg_b remains
        assert session.segment_count == 1
        assert session.estimated_tokens <= 5 + seg_b.estimated_tokens()

    def test_budget_not_exceeded_with_small_segments(self) -> None:
        session = AmbientSession(provider=_make_provider(), max_tokens=500)
        for i in range(10):
            session.add_segment(_seg(f"seg{i}"))  # tiny, ~1 token each
        assert session.estimated_tokens <= 500
        assert session.segment_count == 10

    def test_token_count_never_negative(self) -> None:
        session = AmbientSession(provider=_make_provider(), max_tokens=1)
        session.add_segment(_seg("x" * 4000))
        assert session.estimated_tokens >= 0


class TestSessionLifecycle:
    def test_starts_active(self) -> None:
        session = AmbientSession(provider=_make_provider())
        assert session.is_active

    def test_close_deactivates(self) -> None:
        session = AmbientSession(provider=_make_provider())
        session.add_segment(_seg("texto"))
        session.close()
        assert not session.is_active

    def test_close_clears_segments(self) -> None:
        session = AmbientSession(provider=_make_provider())
        session.add_segment(_seg("texto"))
        session.close()
        assert session.segment_count == 0
        assert session.estimated_tokens == 0


class TestLLMOperations:
    async def test_answer_now_calls_provider(self) -> None:
        provider = _make_provider("el tema fue Python")
        session = AmbientSession(provider=provider)
        session.add_segment(_seg("hablamos de Python", is_owner=True))
        result = await session.answer_now("¿de qué hablaron?")
        provider.chat.assert_called_once()
        assert result == "el tema fue Python"

    async def test_answer_now_includes_transcript_in_prompt(self) -> None:
        provider = _make_provider()
        session = AmbientSession(provider=provider)
        session.add_segment(_seg("Python es genial", is_owner=True, t_start=60.0))
        await session.answer_now("¿qué dijeron?")
        call_args = provider.chat.call_args[0][0]  # list[ChatMessage]
        assert any("Python es genial" in m.content for m in call_args)

    async def test_answer_now_empty_window(self) -> None:
        provider = _make_provider()
        session = AmbientSession(provider=provider)
        result = await session.answer_now("¿qué pasó?")
        provider.chat.assert_not_called()
        assert "sin transcripción" in result

    async def test_summarize_window_calls_provider(self) -> None:
        provider = _make_provider("• Punto 1\n• Punto 2")
        session = AmbientSession(provider=provider)
        session.add_segment(_seg("discutimos el roadmap"))
        result = await session.summarize_window()
        provider.chat.assert_called_once()
        assert "Punto 1" in result

    async def test_summarize_window_empty(self) -> None:
        provider = _make_provider()
        session = AmbientSession(provider=provider)
        result = await session.summarize_window()
        provider.chat.assert_not_called()
        assert "sin transcripción" in result

    async def test_followups_parses_numbered_list(self) -> None:
        provider = _make_provider(
            "1. Enviar acta\n2. Agendar siguiente reunión\n3. Revisar código"
        )
        session = AmbientSession(provider=provider)
        session.add_segment(_seg("reunión de cierre"))
        items = await session.followups()
        assert len(items) == 3
        assert items[0] == "Enviar acta"
        assert items[1] == "Agendar siguiente reunión"

    async def test_followups_empty_window(self) -> None:
        provider = _make_provider()
        session = AmbientSession(provider=provider)
        items = await session.followups()
        assert items == []
        provider.chat.assert_not_called()

    async def test_followups_max_five(self) -> None:
        provider = _make_provider(
            "1. A\n2. B\n3. C\n4. D\n5. E\n6. F\n7. G"
        )
        session = AmbientSession(provider=provider)
        session.add_segment(_seg("texto"))
        items = await session.followups()
        assert len(items) <= 5

    async def test_context_includes_owner_label(self) -> None:
        provider = _make_provider()
        session = AmbientSession(provider=provider, owner_label="Javier")
        session.add_segment(_seg("hola soy el dueño", is_owner=True))
        await session.answer_now("¿quién habló?")
        prompt = provider.chat.call_args[0][0][0].content
        assert "Javier" in prompt

    async def test_context_timestamps_formatted(self) -> None:
        provider = _make_provider()
        session = AmbientSession(provider=provider)
        session.add_segment(_seg("texto", t_start=90.0))  # 01:30
        await session.answer_now("algo")
        prompt = provider.chat.call_args[0][0][0].content
        assert "01:30" in prompt


class TestFmtTime:
    def test_seconds_only(self) -> None:
        assert _fmt_time(45.0) == "00:45"

    def test_minutes_and_seconds(self) -> None:
        assert _fmt_time(90.0) == "01:30"

    def test_zero(self) -> None:
        assert _fmt_time(0.0) == "00:00"

    def test_truncates_fractional(self) -> None:
        assert _fmt_time(61.9) == "01:01"
