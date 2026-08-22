"""AmbientCapture — captures system audio (loopback/monitor) + mic simultaneously.

Auto-detects the system loopback/monitor source:

* Linux (PipeWire/PulseAudio): first input device whose name contains
  ``"monitor"`` (case-insensitive).
* macOS (CoreAudio + BlackHole): first input device whose name contains
  ``"monitor"``, ``"blackhole"``, ``"soundflower"`` or ``"loopback"``
  (case-insensitive). Requires `BlackHole 2ch <https://github.com/ExistentialAudio/BlackHole>`_
  installed via ``brew install blackhole-2ch`` and routed via a
  Multi-Output Device + Aggregate Device in Audio MIDI Setup.

Falls back to the ``JARVIS_LOOPBACK_DEVICE_INDEX`` env var if auto-detection
fails.

Both streams run at 16 kHz mono int16. A shared asyncio.Queue receives
``(source, chunk)`` tuples where *source* is ``"mic"`` or ``"monitor"``.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

_DEFAULT_SAMPLE_RATE = 16_000
_DEFAULT_CHUNK_SAMPLES = 1_280
_QUEUE_MAXSIZE = 400  # ~16 s of audio at 80 ms chunks for both sources combined

# Substrings that identify a loopback/monitor virtual device across platforms.
# Linux: "monitor" (PipeWire/PulseAudio). macOS: "BlackHole", "Soundflower",
# "Loopback" (Rogue Amoeba). Matched case-insensitive against the
# sounddevice input name when max_input_channels > 0.
_LOOPBACK_KEYWORDS: tuple[str, ...] = (
    "monitor",
    "blackhole",
    "black hole",
    "soundflower",
    "loopback",
)


class AmbientCapture:
    """Dual-source audio capture for ambient/meeting mode.

    Args:
        mic_device:       sounddevice device (index or name substring) for the
                          microphone. None = system default input.
        loopback_device:  sounddevice device index for the monitor/loopback source.
                          None = auto-detected via :meth:`find_monitor_device`;
                          if not found, only mic audio is captured.
        sample_rate:      Capture sample rate in Hz (applied to both sources).
        chunk_samples:    Frames per callback chunk.
        maxsize:          Maximum queue depth; new chunks are dropped when full.
    """

    def __init__(
        self,
        *,
        mic_device: int | str | None = None,
        loopback_device: int | None = None,
        sample_rate: int = _DEFAULT_SAMPLE_RATE,
        chunk_samples: int = _DEFAULT_CHUNK_SAMPLES,
        maxsize: int = _QUEUE_MAXSIZE,
    ) -> None:
        self._mic_device = mic_device
        self._loopback_device = loopback_device
        self._sample_rate = sample_rate
        self._chunk_samples = chunk_samples
        self._queue: asyncio.Queue[tuple[str, bytes]] = asyncio.Queue(maxsize=maxsize)
        self._mic_stream: Any = None
        self._monitor_stream: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None

    # ── static helpers ─────────────────────────────────────────────────────────

    @staticmethod
    def find_monitor_device() -> int | None:
        """Return the device index of the first loopback/monitor source.

        Platform-aware search:

        * Linux: PipeWire/PulseAudio monitor (``"monitor"``).
        * macOS: BlackHole/Soundflower/Loopback virtual devices.

        Search order:
        1. ``JARVIS_LOOPBACK_DEVICE_INDEX`` env var (explicit override wins).
        2. First sounddevice input device whose name contains any of
           ``_LOOPBACK_KEYWORDS`` (case-insensitive, requires
           ``max_input_channels > 0``).

        Returns ``None`` if no monitor device is found; ambient mode is mic-only.
        """
        if idx_str := os.environ.get("JARVIS_LOOPBACK_DEVICE_INDEX", "").strip():
            try:
                return int(idx_str)
            except ValueError:
                log.warning(
                    "JARVIS_LOOPBACK_DEVICE_INDEX=%r is not an integer — ignoring",
                    idx_str,
                )

        import sounddevice as sd

        try:
            devices = sd.query_devices()
        except Exception:
            log.exception("sounddevice.query_devices() failed — no monitor device")
            return None

        for idx, dev in enumerate(devices):
            name_lower = dev.get("name", "").lower()
            if dev.get("max_input_channels", 0) > 0 and any(
                kw in name_lower for kw in _LOOPBACK_KEYWORDS
            ):
                log.info("Auto-detected loopback/monitor device: [%d] %s", idx, dev["name"])
                return idx

        log.warning(
            "No monitor/loopback device found — ambient will be mic-only "
            "(Linux: PipeWire monitor; macOS: install BlackHole 2ch via "
            "`brew install blackhole-2ch` and create a Multi-Output Device)"
        )
        return None

    # ── sounddevice callbacks (C thread → asyncio) ─────────────────────────────

    def _make_callback(self, source: str) -> Callable[..., None]:
        """Return a sounddevice callback that tags chunks with *source*."""

        def _callback(
            indata: bytes,
            frames: int,
            time: Any,
            status: Any,
        ) -> None:
            if self._loop is None:
                return
            chunk = bytes(indata)

            # put_nowait runs later on the event loop thread; QueueFull must be
            # caught inside the scheduled callable, not around call_soon_threadsafe.
            def _put_or_drop() -> None:
                import contextlib

                with contextlib.suppress(asyncio.QueueFull):
                    self._queue.put_nowait((source, chunk))

            self._loop.call_soon_threadsafe(_put_or_drop)

        return _callback

    # ── async context manager ──────────────────────────────────────────────────

    async def __aenter__(self) -> AmbientCapture:
        import sounddevice as sd

        self._loop = asyncio.get_running_loop()

        self._mic_stream = sd.RawInputStream(
            device=self._mic_device,
            samplerate=self._sample_rate,
            channels=1,
            dtype="int16",
            blocksize=self._chunk_samples,
            callback=self._make_callback("mic"),
        )
        self._mic_stream.start()

        if self._loopback_device is not None:
            loopback: int | None = self._loopback_device
        else:
            loopback = self.find_monitor_device()

        if loopback is not None:
            self._monitor_stream = sd.RawInputStream(
                device=loopback,
                samplerate=self._sample_rate,
                channels=1,
                dtype="int16",
                blocksize=self._chunk_samples,
                callback=self._make_callback("monitor"),
            )
            self._monitor_stream.start()
        else:
            log.info("Ambient mode: mic-only (no loopback device available)")

        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        for stream in (self._mic_stream, self._monitor_stream):
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    log.exception("Error closing audio stream")
        self._mic_stream = None
        self._monitor_stream = None
        self._loop = None

    # ── public API ─────────────────────────────────────────────────────────────

    async def read_chunk(self) -> tuple[str, bytes]:
        """Block until the next chunk is available.

        Returns:
            ``("mic", data)`` or ``("monitor", data)``.
        """
        return await self._queue.get()

    async def drain(self) -> None:
        """Discard all currently queued chunks."""
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    @property
    def chunk_samples(self) -> int:
        return self._chunk_samples

    @property
    def has_monitor(self) -> bool:
        """True if a monitor/loopback stream is active."""
        return self._monitor_stream is not None
