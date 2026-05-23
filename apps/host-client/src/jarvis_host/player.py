"""Audio playback — plays WAV bytes through sounddevice."""

from __future__ import annotations

import asyncio
import io
import wave


class AudioPlayer:
    """Plays WAV audio bytes through the system speaker.

    ``play`` runs ``sounddevice.play`` (+ ``wait``) in a thread so the
    event loop is not blocked during playback.
    """

    def __init__(self, *, device: int | None = None) -> None:
        self._device = device

    async def play(self, wav_bytes: bytes) -> None:
        """Decode *wav_bytes* and play synchronously (blocking the coroutine)."""
        samples, rate, n_channels = _decode_wav(wav_bytes)
        device = self._device
        await asyncio.to_thread(_play_blocking, samples, rate, n_channels, device)


# ── helpers ────────────────────────────────────────────────────────────────────


def _decode_wav(wav_bytes: bytes) -> tuple[bytes, int, int]:
    """Return (raw_pcm_bytes, sample_rate, n_channels) from WAV container."""
    with io.BytesIO(wav_bytes) as buf, wave.open(buf) as wf:
        rate = wf.getframerate()
        n_ch = wf.getnchannels()
        data = wf.readframes(wf.getnframes())
    return data, rate, n_ch


def _play_blocking(pcm: bytes, sample_rate: int, n_channels: int, device: int | None) -> None:
    """Play raw PCM (int16) synchronously via sounddevice.

    Passing `channels` explicitly prevents PortAudio from guessing the
    channel count from the device's max_output_channels (which can be 128
    for PipeWire virtual devices and triggers a channel-count validation error).
    """
    import numpy as np
    import sounddevice as sd

    samples = np.frombuffer(pcm, dtype=np.int16)
    if n_channels > 1:
        samples = samples.reshape(-1, n_channels)
    sd.play(samples, sample_rate, device=device)
    sd.wait()
