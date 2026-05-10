"""Tests for TranscriptStream."""

from __future__ import annotations

import asyncio
import io
import struct
import wave
from unittest.mock import AsyncMock, MagicMock

import pytest
from jarvis_core.ambient.session import TranscriptSegment
from jarvis_core.stt.base import Transcription, TranscriptionSegment

from jarvis_host.ambient.diarization import Diarizer
from jarvis_host.ambient.transcript_stream import TranscriptStream, _rms

# ── helpers ────────────────────────────────────────────────────────────────────


def _silent_pcm(n_samples: int = 1_280) -> bytes:
    """Raw int16 silence (all zeros)."""
    return bytes(n_samples * 2)


def _loud_pcm(n_samples: int = 1_280, amplitude: int = 20_000) -> bytes:
    """Raw int16 with uniform amplitude."""
    return struct.pack(f"<{n_samples}h", *([amplitude] * n_samples))


def _make_wav(pcm: bytes, sample_rate: int = 16_000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


class _FakeCapture:
    """Pre-loaded AmbientCapture stand-in.

    Feeds the given (source, pcm_chunk) tuples then raises CancelledError.
    """

    def __init__(self, items: list[tuple[str, bytes]]) -> None:
        self._q: asyncio.Queue[tuple[str, bytes] | None] = asyncio.Queue()
        for item in items:
            self._q.put_nowait(item)
        self._q.put_nowait(None)  # sentinel
        self.sample_rate = 16_000

    async def read_chunk(self) -> tuple[str, bytes]:
        item = await self._q.get()
        if item is None:
            raise asyncio.CancelledError
        return item


def _make_stt(text: str = "hola mundo") -> MagicMock:
    stt = MagicMock()
    stt.transcribe = AsyncMock(
        return_value=Transcription(
            text=text,
            segments=[TranscriptionSegment(text=text, start=0.0, end=1.0)],
            language="es",
            duration=1.0,
        )
    )
    return stt


def _make_diarizer(*, owner: bool = True) -> MagicMock:
    d = MagicMock(spec=Diarizer)
    d.is_owner = AsyncMock(return_value=owner)
    return d


async def _collect(
    stream: TranscriptStream, max_wait: float = 2.0
) -> list[TranscriptSegment]:
    """Collect all segments from stream.segments() until CancelledError."""
    results: list[TranscriptSegment] = []
    try:
        async with asyncio.timeout(max_wait):
            async for seg in stream.segments():
                results.append(seg)
    except (asyncio.CancelledError, TimeoutError):
        pass
    return results


# ── tests ──────────────────────────────────────────────────────────────────────


class TestRmsHelper:
    def test_silence_is_zero(self) -> None:
        assert _rms(_silent_pcm()) == pytest.approx(0.0)

    def test_loud_signal_is_nonzero(self) -> None:
        assert _rms(_loud_pcm()) > 0.5

    def test_empty_chunk_is_zero(self) -> None:
        assert _rms(b"") == pytest.approx(0.0)


class TestTranscriptStreamSegmentation:
    async def test_flushes_after_silence_chunks(self) -> None:
        """Segment should be yielded once silence_chunks consecutive silent chunks arrive."""
        loud = _loud_pcm()
        silent = _silent_pcm()

        # 3 loud chunks (speech) then 3 silent (silence_chunks=3 → flush).
        items = [("mic", loud)] * 3 + [("mic", silent)] * 3
        capture = _FakeCapture(items)
        stt = _make_stt("buenas tardes")
        diarizer = _make_diarizer(owner=True)

        stream = TranscriptStream(
            capture=capture,  # type: ignore[arg-type]
            stt=stt,
            diarizer=diarizer,
            silence_chunks=3,
        )
        segments = await _collect(stream)

        assert len(segments) == 1
        assert segments[0].text == "buenas tardes"
        assert segments[0].is_owner is True
        assert segments[0].speaker_id == "owner"

    async def test_flushes_when_max_chunks_reached(self) -> None:
        """Segment flushes when max_segment_chunks is reached even without silence."""
        loud = _loud_pcm()
        items = [("mic", loud)] * 5
        capture = _FakeCapture(items)
        stt = _make_stt("larga frase")
        diarizer = _make_diarizer(owner=False)

        stream = TranscriptStream(
            capture=capture,  # type: ignore[arg-type]
            stt=stt,
            diarizer=diarizer,
            max_segment_chunks=4,
            silence_chunks=999,  # never triggers silence flush
        )
        segments = await _collect(stream)

        assert len(segments) >= 1
        assert segments[0].text == "larga frase"

    async def test_empty_transcription_not_yielded(self) -> None:
        """Segments where STT returns empty text must not be yielded."""
        loud = _loud_pcm()
        items = [("mic", loud)] * 2 + [("mic", _silent_pcm())] * 2
        capture = _FakeCapture(items)
        stt = _make_stt("")  # blank transcription
        diarizer = _make_diarizer()

        stream = TranscriptStream(
            capture=capture,  # type: ignore[arg-type]
            stt=stt,
            diarizer=diarizer,
            silence_chunks=2,
        )
        segments = await _collect(stream)
        assert len(segments) == 0

    async def test_stt_exception_does_not_crash_stream(self) -> None:
        stt = MagicMock()
        stt.transcribe = AsyncMock(side_effect=RuntimeError("stt broken"))
        diarizer = _make_diarizer()

        loud = _loud_pcm()
        items = [("mic", loud)] * 2 + [("mic", _silent_pcm())] * 2
        capture = _FakeCapture(items)

        stream = TranscriptStream(
            capture=capture,  # type: ignore[arg-type]
            stt=stt,
            diarizer=diarizer,
            silence_chunks=2,
        )
        segments = await _collect(stream)
        assert len(segments) == 0  # error silenced, no crash


class TestTranscriptStreamSourceLabelling:
    async def test_monitor_source_never_owner(self) -> None:
        """ADR 0011 anti-injection: monitor/system audio is never the owner."""
        loud = _loud_pcm()
        items = [("monitor", loud)] * 2 + [("monitor", _silent_pcm())] * 3
        capture = _FakeCapture(items)
        stt = _make_stt("texto del sistema")
        diarizer = _make_diarizer(owner=True)  # verifier would accept, but source is monitor

        stream = TranscriptStream(
            capture=capture,  # type: ignore[arg-type]
            stt=stt,
            diarizer=diarizer,
            silence_chunks=3,
        )
        segments = await _collect(stream)

        assert len(segments) == 1
        assert segments[0].is_owner is False
        assert segments[0].speaker_id == "other_monitor"
        # Diarizer should NOT have been called for monitor source.
        diarizer.is_owner.assert_not_called()

    async def test_mic_source_can_be_owner(self) -> None:
        loud = _loud_pcm()
        items = [("mic", loud)] * 2 + [("mic", _silent_pcm())] * 3
        capture = _FakeCapture(items)
        stt = _make_stt("soy el dueño")
        diarizer = _make_diarizer(owner=True)

        stream = TranscriptStream(
            capture=capture,  # type: ignore[arg-type]
            stt=stt,
            diarizer=diarizer,
            silence_chunks=3,
        )
        segments = await _collect(stream)

        assert len(segments) == 1
        assert segments[0].is_owner is True
        assert segments[0].speaker_id == "owner"

    async def test_mic_source_non_owner(self) -> None:
        loud = _loud_pcm()
        items = [("mic", loud)] * 2 + [("mic", _silent_pcm())] * 3
        capture = _FakeCapture(items)
        stt = _make_stt("soy otra persona")
        diarizer = _make_diarizer(owner=False)

        stream = TranscriptStream(
            capture=capture,  # type: ignore[arg-type]
            stt=stt,
            diarizer=diarizer,
            silence_chunks=3,
        )
        segments = await _collect(stream)

        assert len(segments) == 1
        assert segments[0].is_owner is False
        assert segments[0].speaker_id == "other_mic"

    async def test_unknown_source_ignored(self) -> None:
        """Chunks from an unknown source label are skipped without crash."""
        items = [("unknown", _loud_pcm())]
        capture = _FakeCapture(items)
        stt = _make_stt("irrelevante")
        diarizer = _make_diarizer()

        stream = TranscriptStream(
            capture=capture,  # type: ignore[arg-type]
            stt=stt,
            diarizer=diarizer,
        )
        segments = await _collect(stream)
        assert len(segments) == 0

    async def test_mixed_sources_segmented_independently(self) -> None:
        """Mic and monitor buffers are independent — silence in one doesn't flush the other."""
        loud = _loud_pcm()
        silent = _silent_pcm()

        # 3 loud mic chunks then enough silence to flush mic segment only.
        items = (
            [("mic", loud)] * 3
            + [("monitor", loud)] * 3
            + [("mic", silent)] * 3  # silence for mic → flush mic
            # monitor buffer still accumulating, not flushed yet
        )
        capture = _FakeCapture(items)
        stt = _make_stt("mic text")
        diarizer = _make_diarizer(owner=True)

        stream = TranscriptStream(
            capture=capture,  # type: ignore[arg-type]
            stt=stt,
            diarizer=diarizer,
            silence_chunks=3,
        )
        segments = await _collect(stream)

        # At least the mic segment was yielded.
        assert any(s.speaker_id == "owner" for s in segments)
