"""Tests for AudioPlayer."""

from __future__ import annotations

import io
import struct
import wave
from unittest.mock import call, patch

import pytest

from jarvis_host.player import AudioPlayer, _decode_wav


def _make_wav(samples: list[int], rate: int = 16_000) -> bytes:
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buf.getvalue()


class TestDecodeWav:
    def test_returns_pcm_and_rate(self) -> None:
        wav = _make_wav([0, 100, -100], rate=16_000)
        pcm, rate = _decode_wav(wav)
        assert rate == 16_000
        expected = struct.pack("<3h", 0, 100, -100)
        assert pcm == expected

    def test_custom_rate(self) -> None:
        wav = _make_wav([0], rate=44_100)
        _, rate = _decode_wav(wav)
        assert rate == 44_100


class TestAudioPlayer:
    async def test_play_calls_sounddevice(self) -> None:
        import numpy as np
        from unittest.mock import MagicMock

        player = AudioPlayer(device=None)
        wav = _make_wav([0, 1000, -1000, 0])

        mock_sd = MagicMock()
        with patch.dict("sys.modules", {"sounddevice": mock_sd}):
            with patch("jarvis_host.player._play_blocking") as mock_play:
                await player.play(wav)

        mock_play.assert_called_once()
        call_args = mock_play.call_args[0]
        pcm_arg, rate_arg, device_arg = call_args
        import struct
        expected = struct.pack("<4h", 0, 1000, -1000, 0)
        assert pcm_arg == expected
        assert rate_arg == 16_000
        assert device_arg is None

    async def test_play_passes_device(self) -> None:
        player = AudioPlayer(device=2)
        wav = _make_wav([0])

        with patch("jarvis_host.player._play_blocking") as mock_play:
            await player.play(wav)

        assert mock_play.call_args[0][2] == 2

    async def test_play_passes_sample_rate(self) -> None:
        player = AudioPlayer()
        wav = _make_wav([0], rate=22_050)

        with patch("jarvis_host.player._play_blocking") as mock_play:
            await player.play(wav)

        assert mock_play.call_args[0][1] == 22_050
