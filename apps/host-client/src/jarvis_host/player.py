"""Audio playback — plays WAV bytes through sounddevice."""

from __future__ import annotations

import asyncio
import io
import logging
import threading
import wave
from typing import Any

_log = logging.getLogger(__name__)


class AudioPlayer:
    """Plays WAV audio bytes through the system speaker.

    ``play`` runs the blocking playback in a thread so the event loop is not
    blocked. Each playback owns a dedicated ``sounddevice.OutputStream`` that
    is opened, written, and closed by that same thread — never the module-wide
    ``sd.play``/``sd.stop`` pair, whose shared global stream corrupts the heap
    (``free(): invalid pointer`` in ``snd_pcm_close``) when a barge-in calls
    ``sd.stop()`` from another thread mid-playback (KI-37).

    To interrupt playback, call :meth:`stop`: it signals the playing thread,
    which exits within one write block (~50 ms) and closes its own stream.

    On first use the configured device is validated for output capability.
    Common pitfall: index conventions like ``spdif``/``sysdefault`` advertise
    only input channels — sending audio to them fails with PortAudio error
    ``-9998 (Invalid number of channels)``. When that's detected we fall
    back to ``None`` (system default output) so TTS still works.
    """

    def __init__(self, *, device: int | str | None = None) -> None:
        self._device = _resolve_output_device(device)
        self._abort: threading.Event | None = None

    async def play(self, wav_bytes: bytes) -> None:
        """Decode *wav_bytes* and play synchronously (blocking the coroutine)."""
        samples, rate, n_channels = _decode_wav(wav_bytes)
        # Fresh event per playback so a stale stop() cannot cancel (or fail to
        # cancel) a later play.
        abort = threading.Event()
        self._abort = abort
        await asyncio.to_thread(_play_blocking, samples, rate, n_channels, self._device, abort)

    def stop(self) -> None:
        """Ask the current playback (if any) to stop. Thread-safe, non-blocking."""
        if self._abort is not None:
            self._abort.set()


# ── helpers ────────────────────────────────────────────────────────────────────


def _resolve_output_device(device: int | str | None) -> int | str | None:
    """Validate `device` has output channels; otherwise fall back to default.

    Returns the input unchanged when:
      - `device is None` (system default)
      - the device exists and reports ``max_output_channels > 0``
    Logs a warning and returns ``None`` when the device has 0 output channels
    or cannot be queried.
    """
    if device is None:
        return None
    try:
        import sounddevice as sd

        info = sd.query_devices(device)
    except Exception as e:  # pragma: no cover — defensive
        _log.warning("audio device %r query failed (%s); using system default", device, e)
        return None
    out_ch = int(info.get("max_output_channels", 0))
    if out_ch <= 0:
        name = info.get("name", "?")
        _log.warning(
            "audio device %r (%r) has 0 output channels; falling back to system default. "
            "Set JARVIS_SPEAKER_DEVICE to a device with output channels (e.g. 'pipewire').",
            device,
            name,
        )
        return None
    return device


def _decode_wav(wav_bytes: bytes) -> tuple[bytes, int, int]:
    """Return (raw_pcm_bytes, sample_rate, n_channels) from WAV container."""
    with io.BytesIO(wav_bytes) as buf, wave.open(buf) as wf:
        rate = wf.getframerate()
        n_ch = wf.getnchannels()
        data = wf.readframes(wf.getnframes())
    return data, rate, n_ch


def _output_samplerate(device: int | str | None) -> int | None:
    """Return the output device's native sample rate, or None if unknown."""
    try:
        import sounddevice as sd

        target = device if device is not None else sd.default.device[1]
        info = sd.query_devices(target)
    except Exception:  # pragma: no cover — defensive
        return None
    rate = info.get("default_samplerate")
    return int(rate) if rate else None


def _resample_int16(samples: Any, src_rate: int, dst_rate: int) -> Any:
    """Resample int16 PCM from src_rate to dst_rate (channels in axis 0)."""
    import numpy as np
    from scipy.signal import resample_poly

    as_float = samples.astype(np.float32)
    resampled = resample_poly(as_float, dst_rate, src_rate, axis=0)
    return np.clip(resampled, -32768, 32767).astype(np.int16)


# Seconds of audio per stream.write — also the worst-case latency of stop().
_WRITE_BLOCK_SECONDS = 0.05


def _play_blocking(
    pcm: bytes,
    sample_rate: int,
    n_channels: int,
    device: int | str | None,
    abort: threading.Event | None = None,
) -> None:
    """Play raw PCM (int16) synchronously through a dedicated OutputStream.

    EdgeTTS emits 24 kHz audio, but the output device often only supports its own
    native rate (e.g. 44.1 kHz on HDMI), so playing at the WAV rate fails with
    PortAudio ``Invalid sample rate [-9997]`` (KI-33). Resample to the device's
    native rate first so playback actually happens.

    The stream is created, written, and closed entirely on this thread; *abort*
    is checked between write blocks so another thread can end playback without
    ever touching the stream (KI-37).
    """
    import numpy as np
    import sounddevice as sd

    samples = np.frombuffer(pcm, dtype=np.int16).reshape(-1, max(1, n_channels))

    target_rate = _output_samplerate(device)
    if target_rate and target_rate != sample_rate:
        samples = _resample_int16(samples, sample_rate, target_rate)
        sample_rate = target_rate

    block = max(1, int(sample_rate * _WRITE_BLOCK_SECONDS))
    with sd.OutputStream(
        samplerate=sample_rate,
        device=device,
        channels=samples.shape[1],
        dtype="int16",
    ) as stream:
        for start in range(0, len(samples), block):
            if abort is not None and abort.is_set():
                break
            stream.write(np.ascontiguousarray(samples[start : start + block]))
