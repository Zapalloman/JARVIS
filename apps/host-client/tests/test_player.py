"""Tests for AudioPlayer."""

from __future__ import annotations

import io
import struct
import wave
from unittest.mock import patch

import numpy as np

from jarvis_host.player import (
    AudioPlayer,
    _decode_wav,
    _play_blocking,
    _resample_int16,
    _resolve_output_device,
)


def _make_wav(samples: list[int], rate: int = 16_000, channels: int = 1) -> bytes:
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return buf.getvalue()


class TestDecodeWav:
    def test_returns_pcm_rate_and_channels(self) -> None:
        wav = _make_wav([0, 100, -100], rate=16_000)
        pcm, rate, n_ch = _decode_wav(wav)
        assert rate == 16_000
        assert n_ch == 1
        expected = struct.pack("<3h", 0, 100, -100)
        assert pcm == expected

    def test_custom_rate(self) -> None:
        wav = _make_wav([0], rate=44_100)
        _, rate, _ = _decode_wav(wav)
        assert rate == 44_100

    def test_reports_stereo(self) -> None:
        wav = _make_wav([0, 0, 100, 100], rate=44_100, channels=2)
        _, _, n_ch = _decode_wav(wav)
        assert n_ch == 2


class TestResolveOutputDevice:
    def test_none_passes_through(self) -> None:
        assert _resolve_output_device(None) is None

    def test_valid_output_device_passes_through(self) -> None:
        fake_info = {"name": "speakers", "max_output_channels": 2}
        with patch("sounddevice.query_devices", return_value=fake_info):
            assert _resolve_output_device(5) == 5

    def test_zero_output_channels_falls_back_to_default(self) -> None:
        """Devices like 'spdif' or 'sysdefault' advertise 0 output channels —
        sending audio to them triggers PortAudio error -9998."""
        fake_info = {"name": "spdif", "max_output_channels": 0}
        with patch("sounddevice.query_devices", return_value=fake_info):
            assert _resolve_output_device(9) is None

    def test_query_failure_falls_back_to_default(self) -> None:
        with patch("sounddevice.query_devices", side_effect=RuntimeError("no device")):
            assert _resolve_output_device(99) is None


class TestAudioPlayer:
    async def test_play_calls_sounddevice(self) -> None:
        with patch("jarvis_host.player._resolve_output_device", return_value=None):
            player = AudioPlayer(device=None)
        wav = _make_wav([0, 1000, -1000, 0])

        with patch("jarvis_host.player._play_blocking") as mock_play:
            await player.play(wav)

        mock_play.assert_called_once()
        pcm_arg, rate_arg, n_ch_arg, device_arg, _abort = mock_play.call_args[0]
        expected = struct.pack("<4h", 0, 1000, -1000, 0)
        assert pcm_arg == expected
        assert rate_arg == 16_000
        assert n_ch_arg == 1
        assert device_arg is None

    async def test_play_passes_device(self) -> None:
        with patch("jarvis_host.player._resolve_output_device", return_value=2):
            player = AudioPlayer(device=2)
        wav = _make_wav([0])

        with patch("jarvis_host.player._play_blocking") as mock_play:
            await player.play(wav)

        assert mock_play.call_args[0][3] == 2

    async def test_play_falls_back_when_device_has_no_output(self) -> None:
        """If the configured device has 0 output channels, AudioPlayer must
        substitute None (system default) at construction time."""
        with patch("jarvis_host.player._resolve_output_device", return_value=None):
            player = AudioPlayer(device=9)  # would have been spdif
        wav = _make_wav([0])

        with patch("jarvis_host.player._play_blocking") as mock_play:
            await player.play(wav)

        assert mock_play.call_args[0][3] is None

    async def test_play_passes_sample_rate(self) -> None:
        with patch("jarvis_host.player._resolve_output_device", return_value=None):
            player = AudioPlayer()
        wav = _make_wav([0], rate=22_050)

        with patch("jarvis_host.player._play_blocking") as mock_play:
            await player.play(wav)

        assert mock_play.call_args[0][1] == 22_050


class TestResampleAndPlay:
    def test_resample_changes_length_to_target_rate(self) -> None:
        src = (np.sin(np.linspace(0, 2 * np.pi * 440, 24_000)) * 1000).astype(np.int16)
        out = _resample_int16(src, 24_000, 44_100)
        assert out.dtype == np.int16
        assert out.shape[0] == 44_100  # 1s of audio at the new rate

    def test_resample_preserves_channels(self) -> None:
        src = np.zeros((24_000, 2), dtype=np.int16)
        out = _resample_int16(src, 24_000, 44_100)
        assert out.shape == (44_100, 2)

    def test_play_blocking_resamples_to_device_rate(self) -> None:
        """EdgeTTS 24 kHz audio must be resampled to the device's 44.1 kHz native
        rate before playback, or PortAudio rejects it with -9997 (KI-33)."""
        pcm = struct.pack("<24000h", *([0] * 24_000))
        with (
            patch("jarvis_host.player._output_samplerate", return_value=44_100),
            patch("sounddevice.OutputStream") as mock_stream_cls,
        ):
            _play_blocking(pcm, 24_000, 1, None)
        stream = mock_stream_cls.return_value.__enter__.return_value
        assert mock_stream_cls.call_args.kwargs["samplerate"] == 44_100
        written = sum(c.args[0].shape[0] for c in stream.write.call_args_list)
        assert written == 44_100

    def test_play_blocking_no_resample_when_rates_match(self) -> None:
        pcm = struct.pack("<4h", 0, 100, -100, 0)
        with (
            patch("jarvis_host.player._output_samplerate", return_value=24_000),
            patch("sounddevice.OutputStream") as mock_stream_cls,
        ):
            _play_blocking(pcm, 24_000, 1, None)
        assert mock_stream_cls.call_args.kwargs["samplerate"] == 24_000


class TestAbortablePlayback:
    """Barge-in must stop playback via the abort signal, never a cross-thread
    sd.stop() on the shared global stream (KI-37: free(): invalid pointer)."""

    def test_abort_set_before_start_writes_nothing(self) -> None:
        import threading

        pcm = struct.pack("<24000h", *([0] * 24_000))
        abort = threading.Event()
        abort.set()
        with (
            patch("jarvis_host.player._output_samplerate", return_value=24_000),
            patch("sounddevice.OutputStream") as mock_stream_cls,
        ):
            _play_blocking(pcm, 24_000, 1, None, abort)
        stream = mock_stream_cls.return_value.__enter__.return_value
        stream.write.assert_not_called()

    def test_abort_mid_playback_stops_writing(self) -> None:
        import threading

        pcm = struct.pack("<24000h", *([0] * 24_000))  # 1 s → 20 blocks of 50 ms
        abort = threading.Event()
        with (
            patch("jarvis_host.player._output_samplerate", return_value=24_000),
            patch("sounddevice.OutputStream") as mock_stream_cls,
        ):
            stream = mock_stream_cls.return_value.__enter__.return_value

            # Trip the abort from inside the 3rd write, as a barge-in would.
            def _write(_data: object) -> None:
                if stream.write.call_count >= 3:
                    abort.set()

            stream.write.side_effect = _write
            _play_blocking(pcm, 24_000, 1, None, abort)
        assert stream.write.call_count == 3  # far fewer than the 20 full blocks

    async def test_player_stop_sets_abort_of_current_play(self) -> None:
        player = AudioPlayer()
        with patch("jarvis_host.player._play_blocking") as mock_play:
            await player.play(_make_wav([0, 1000, -1000, 0]))
        abort = mock_play.call_args[0][4]
        assert not abort.is_set()
        player.stop()
        assert abort.is_set()

    def test_stop_without_play_is_noop(self) -> None:
        AudioPlayer().stop()  # must not raise
