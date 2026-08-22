"""Tests for AmbientCapture."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest

from jarvis_host.ambient.audio_capture import AmbientCapture


class TestFindMonitorDevice:
    def test_env_var_override_takes_precedence(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("JARVIS_LOOPBACK_DEVICE_INDEX", "7")
        result = AmbientCapture.find_monitor_device()
        assert result == 7

    def test_env_var_invalid_falls_through_to_autodetect(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("JARVIS_LOOPBACK_DEVICE_INDEX", "not_a_number")
        devices = [
            {"name": "Built-in Mic", "max_input_channels": 1},
            {"name": "Monitor of HDMI", "max_input_channels": 2},
        ]
        with patch("sounddevice.query_devices", return_value=devices):
            result = AmbientCapture.find_monitor_device()
        assert result == 1  # index of monitor device

    def test_autodetects_monitor_by_name(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("JARVIS_LOOPBACK_DEVICE_INDEX", raising=False)
        devices = [
            {"name": "Microphone (USB)", "max_input_channels": 1},
            {"name": "alsa_output.pci.monitor", "max_input_channels": 2},
            {"name": "HDMI Output", "max_input_channels": 0},
        ]
        with patch("sounddevice.query_devices", return_value=devices):
            result = AmbientCapture.find_monitor_device()
        assert result == 1

    def test_returns_none_when_no_monitor_device(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("JARVIS_LOOPBACK_DEVICE_INDEX", raising=False)
        devices = [
            {"name": "Microphone", "max_input_channels": 1},
            {"name": "Speaker", "max_input_channels": 0},
        ]
        with patch("sounddevice.query_devices", return_value=devices):
            result = AmbientCapture.find_monitor_device()
        assert result is None

    def test_returns_none_when_query_devices_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("JARVIS_LOOPBACK_DEVICE_INDEX", raising=False)
        with patch("sounddevice.query_devices", side_effect=RuntimeError("no audio")):
            result = AmbientCapture.find_monitor_device()
        assert result is None

    def test_monitor_detection_is_case_insensitive(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("JARVIS_LOOPBACK_DEVICE_INDEX", raising=False)
        devices = [{"name": "MONITOR Source", "max_input_channels": 1}]
        with patch("sounddevice.query_devices", return_value=devices):
            result = AmbientCapture.find_monitor_device()
        assert result == 0

    def test_autodetects_blackhole_by_name(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("JARVIS_LOOPBACK_DEVICE_INDEX", raising=False)
        devices = [
            {"name": "Micrófono de MacBook Pro", "max_input_channels": 1},
            {"name": "BlackHole 2ch", "max_input_channels": 2},
            {"name": "Bocinas de MacBook Pro", "max_input_channels": 0},
        ]
        with patch("sounddevice.query_devices", return_value=devices):
            result = AmbientCapture.find_monitor_device()
        assert result == 1

    def test_autodetects_soundflower_and_loopback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("JARVIS_LOOPBACK_DEVICE_INDEX", raising=False)
        for name in ["Soundflower (2ch)", "Loopback Audio", "Black Hole 16ch"]:
            devices = [{"name": name, "max_input_channels": 2}]
            with patch("sounddevice.query_devices", return_value=devices):
                result = AmbientCapture.find_monitor_device()
            assert result == 0, f"failed for {name!r}"

    def test_ignores_output_only_blackhole(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("JARVIS_LOOPBACK_DEVICE_INDEX", raising=False)
        devices = [{"name": "BlackHole 2ch", "max_input_channels": 0}]
        with patch("sounddevice.query_devices", return_value=devices):
            result = AmbientCapture.find_monitor_device()
        assert result is None


class TestAmbientCaptureProperties:
    def test_default_properties(self) -> None:
        cap = AmbientCapture()
        assert cap.sample_rate == 16_000
        assert cap.chunk_samples == 1_280

    def test_custom_properties(self) -> None:
        cap = AmbientCapture(sample_rate=8_000, chunk_samples=512)
        assert cap.sample_rate == 8_000
        assert cap.chunk_samples == 512

    def test_has_monitor_false_before_enter(self) -> None:
        cap = AmbientCapture()
        assert not cap.has_monitor


class TestAmbientCaptureCallbacks:
    async def test_mic_callback_enqueues_tagged_chunk(self) -> None:
        cap = AmbientCapture()
        cap._loop = asyncio.get_running_loop()

        chunk = b"\x01\x02" * 1_280
        cb = cap._make_callback("mic")
        cb(chunk, 1_280, None, None)

        source, data = await cap.read_chunk()
        assert source == "mic"
        assert data == chunk

    async def test_monitor_callback_enqueues_tagged_chunk(self) -> None:
        cap = AmbientCapture()
        cap._loop = asyncio.get_running_loop()

        chunk = b"\xab\xcd" * 640
        cb = cap._make_callback("monitor")
        cb(chunk, 640, None, None)

        source, data = await cap.read_chunk()
        assert source == "monitor"
        assert data == chunk

    async def test_callback_drops_when_queue_full(self) -> None:
        cap = AmbientCapture(maxsize=2)
        cap._loop = asyncio.get_running_loop()

        cb = cap._make_callback("mic")
        chunk = b"\x00" * 100

        cb(chunk, 50, None, None)  # fills slot 1
        cb(chunk, 50, None, None)  # fills slot 2
        cb(chunk, 50, None, None)  # dropped — queue full

        # Yield to the event loop so the scheduled put_or_drop callbacks run.
        await asyncio.sleep(0)

        # Queue should hold exactly 2 items; no exception raised.
        assert cap._queue.qsize() == 2

    async def test_drain_clears_queue(self) -> None:
        cap = AmbientCapture()
        cap._loop = asyncio.get_running_loop()

        cb = cap._make_callback("mic")
        chunk = b"\x00" * 256
        cb(chunk, 128, None, None)
        cb(chunk, 128, None, None)

        await cap.drain()
        assert cap._queue.empty()


class TestAmbientCaptureContextManager:
    async def test_opens_mic_stream(self) -> None:
        fake_stream = MagicMock()
        # loopback_device=None → falls through to find_monitor_device (patched to None).
        cap = AmbientCapture(loopback_device=None)

        # Patch find_monitor_device to return None so no monitor stream opens.
        with (
            patch.object(AmbientCapture, "find_monitor_device", return_value=None),
            patch("sounddevice.RawInputStream", return_value=fake_stream) as mock_cls,
        ):
            async with cap:
                assert cap._loop is not None

        mock_cls.assert_called_once()
        fake_stream.start.assert_called_once()
        fake_stream.stop.assert_called_once()
        fake_stream.close.assert_called_once()
        assert cap._mic_stream is None
        assert cap._loop is None

    async def test_opens_both_streams_when_monitor_found(self) -> None:
        fake_mic = MagicMock()
        fake_mon = MagicMock()
        streams = [fake_mic, fake_mon]
        call_count = 0

        def _make_stream(**kwargs: object) -> MagicMock:
            nonlocal call_count
            s = streams[call_count]
            call_count += 1
            return s

        cap = AmbientCapture(loopback_device=3)

        with patch("sounddevice.RawInputStream", side_effect=_make_stream):
            async with cap:
                assert cap.has_monitor

        assert fake_mic.start.called
        assert fake_mon.start.called
        assert cap._monitor_stream is None  # cleaned up on exit
