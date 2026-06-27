"""Audio playback — plays WAV bytes through sounddevice."""

from __future__ import annotations

import asyncio
import io
import logging
import wave
from typing import Any

_log = logging.getLogger(__name__)


class AudioPlayer:
    """Plays WAV audio bytes through the system speaker.

    ``play`` runs ``sounddevice.play`` (+ ``wait``) in a thread so the
    event loop is not blocked during playback.

    On first use the configured device is validated for output capability.
    Common pitfall: index conventions like ``spdif``/``sysdefault`` advertise
    only input channels — sending audio to them fails with PortAudio error
    ``-9998 (Invalid number of channels)``. When that's detected we fall
    back to ``None`` (system default output) so TTS still works.
    """

    def __init__(self, *, device: int | None = None) -> None:
        self._device = _resolve_output_device(device)

    async def play(self, wav_bytes: bytes) -> None:
        """Decode *wav_bytes* and play synchronously (blocking the coroutine)."""
        samples, rate, n_channels = _decode_wav(wav_bytes)
        await asyncio.to_thread(_play_blocking, samples, rate, n_channels, self._device)


# ── helpers ────────────────────────────────────────────────────────────────────


def _resolve_output_device(device: int | None) -> int | None:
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
        _log.warning("audio device %d query failed (%s); using system default", device, e)
        return None
    out_ch = int(info.get("max_output_channels", 0))
    if out_ch <= 0:
        name = info.get("name", "?")
        _log.warning(
            "audio device %d (%r) has 0 output channels; falling back to system default. "
            "Set JARVIS_SPEAKER_DEVICE to a device with output channels (e.g. 'pulse').",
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


def _output_samplerate(device: int | None) -> int | None:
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


def _play_blocking(pcm: bytes, sample_rate: int, n_channels: int, device: int | None) -> None:
    """Play raw PCM (int16) synchronously via sounddevice.

    EdgeTTS emits 24 kHz audio, but the output device often only supports its own
    native rate (e.g. 44.1 kHz on HDMI), so playing at the WAV rate fails with
    PortAudio ``Invalid sample rate [-9997]`` (KI-33). Resample to the device's
    native rate first so playback actually happens.
    """
    import numpy as np
    import sounddevice as sd

    samples = np.frombuffer(pcm, dtype=np.int16)
    if n_channels > 1:
        samples = samples.reshape(-1, n_channels)

    target_rate = _output_samplerate(device)
    if target_rate and target_rate != sample_rate:
        samples = _resample_int16(samples, sample_rate, target_rate)
        sample_rate = target_rate

    sd.play(samples, sample_rate, device=device)
    sd.wait()
