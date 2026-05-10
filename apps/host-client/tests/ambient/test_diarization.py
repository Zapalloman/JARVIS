"""Tests for Diarizer."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from jarvis_core.speaker.base import VerificationResult

from jarvis_host.ambient.diarization import Diarizer


def _make_verifier(
    *,
    enrolled: bool = True,
    available: bool = True,
    score: float = 0.85,
    threshold: float = 0.75,
) -> MagicMock:
    v = MagicMock()
    v.is_enrolled = enrolled
    v.is_available = available
    v.verify = AsyncMock(
        return_value=VerificationResult(
            accepted=score >= threshold, score=score, threshold=threshold
        )
    )
    return v


WAV_DUMMY = b"\x00" * 32_000  # 1 s silence at 16 kHz int16


class TestDiarizerIsOwner:
    async def test_returns_true_when_score_above_threshold(self) -> None:
        verifier = _make_verifier(score=0.90, threshold=0.75)
        d = Diarizer(verifier=verifier)
        assert await d.is_owner(WAV_DUMMY) is True

    async def test_returns_false_when_score_below_threshold(self) -> None:
        verifier = _make_verifier(score=0.60, threshold=0.75)
        d = Diarizer(verifier=verifier)
        assert await d.is_owner(WAV_DUMMY) is False

    async def test_returns_false_when_not_enrolled(self) -> None:
        verifier = _make_verifier(enrolled=False)
        d = Diarizer(verifier=verifier)
        assert await d.is_owner(WAV_DUMMY) is False
        verifier.verify.assert_not_called()

    async def test_returns_false_on_verifier_exception(self) -> None:
        verifier = _make_verifier()
        verifier.verify = AsyncMock(side_effect=RuntimeError("model not loaded"))
        d = Diarizer(verifier=verifier)
        assert await d.is_owner(WAV_DUMMY) is False

    async def test_threshold_override_respected(self) -> None:
        verifier = _make_verifier(score=0.80, threshold=0.75)
        # With override=0.85, score 0.80 should NOT qualify as owner.
        d = Diarizer(verifier=verifier, threshold_override=0.85)
        assert await d.is_owner(WAV_DUMMY) is False

    async def test_threshold_override_lower_qualifies(self) -> None:
        verifier = _make_verifier(score=0.70, threshold=0.75)
        # Score 0.70 is normally below threshold but override sets it lower.
        d = Diarizer(verifier=verifier, threshold_override=0.65)
        assert await d.is_owner(WAV_DUMMY) is True

    async def test_exact_threshold_boundary(self) -> None:
        # score == threshold → qualifies (>=).
        verifier = _make_verifier(score=0.75, threshold=0.75)
        d = Diarizer(verifier=verifier)
        assert await d.is_owner(WAV_DUMMY) is True
