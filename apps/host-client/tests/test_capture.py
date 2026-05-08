"""Tests for MicCapture and pcm_to_wav."""

from __future__ import annotations

import asyncio
import io
import wave
from unittest.mock import MagicMock, patch

import pytest

from jarvis_host.capture import MicCapture, pcm_to_wav


class TestPcmToWav:
    def test_produces_valid_wav(self) -> None:
        pcm = bytes(3_200)  # 0.1 s silence at 16 kHz int16
        wav = pcm_to_wav(pcm, sample_rate=16_000)
        with io.BytesIO(wav) as buf:
            with wave.open(buf) as wf:
                assert wf.getnchannels() == 1
                assert wf.getsampwidth() == 2
                assert wf.getframerate() == 16_000
                assert wf.getnframes() == 1_600  # 3200 bytes / 2 bytes per sample

    def test_roundtrip_preserves_pcm(self) -> None:
        import struct

        # 4 samples: 0, 100, -100, 32767
        pcm = struct.pack("<4h", 0, 100, -100, 32767)
        wav = pcm_to_wav(pcm, sample_rate=16_000)
        with io.BytesIO(wav) as buf:
            with wave.open(buf) as wf:
                data = wf.readframes(wf.getnframes())
        assert data == pcm

    def test_custom_sample_rate(self) -> None:
        pcm = bytes(8_000)
        wav = pcm_to_wav(pcm, sample_rate=8_000)
        with io.BytesIO(wav) as buf:
            with wave.open(buf) as wf:
                assert wf.getframerate() == 8_000


class TestMicCapture:
    def _make_capture(self) -> MicCapture:
        return MicCapture(device=None, sample_rate=16_000, chunk_samples=1_280)

    def test_properties(self) -> None:
        cap = self._make_capture()
        assert cap.sample_rate == 16_000
        assert cap.chunk_samples == 1_280

    async def test_chunks_flow_through_queue(self) -> None:
        """Simulate the sounddevice callback feeding chunks into the queue."""
        cap = self._make_capture()

        fake_stream = MagicMock()
        chunk_a = b"\x01\x02" * 1_280
        chunk_b = b"\x03\x04" * 1_280

        with patch("sounddevice.RawInputStream", return_value=fake_stream):
            async with cap:
                # Simulate two callback firings.
                cap._callback(chunk_a, 1_280, None, None)
                cap._callback(chunk_b, 1_280, None, None)

                got_a = await cap.read_chunk()
                got_b = await cap.read_chunk()

        assert got_a == chunk_a
        assert got_b == chunk_b

    async def test_drain_clears_queue(self) -> None:
        cap = self._make_capture()
        fake_stream = MagicMock()
        chunk = b"\x00" * 2_560

        with patch("sounddevice.RawInputStream", return_value=fake_stream):
            async with cap:
                cap._callback(chunk, 1_280, None, None)
                cap._callback(chunk, 1_280, None, None)
                await cap.drain()
                # Queue should now be empty.
                assert cap._queue.empty()

    async def test_enter_starts_stream(self) -> None:
        cap = self._make_capture()
        fake_stream = MagicMock()

        with patch("sounddevice.RawInputStream", return_value=fake_stream) as mock_cls:
            async with cap:
                pass

        mock_cls.assert_called_once()
        fake_stream.start.assert_called_once()
        fake_stream.stop.assert_called_once()
        fake_stream.close.assert_called_once()

    async def test_exit_clears_stream(self) -> None:
        cap = self._make_capture()
        fake_stream = MagicMock()

        with patch("sounddevice.RawInputStream", return_value=fake_stream):
            async with cap:
                pass

        assert cap._stream is None
        assert cap._loop is None
