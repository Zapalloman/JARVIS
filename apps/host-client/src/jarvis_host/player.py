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
        samples, rate = _decode_wav(wav_bytes)
        device = self._device
        await asyncio.to_thread(_play_blocking, samples, rate, device)


# ── helpers ────────────────────────────────────────────────────────────────────


def _decode_wav(wav_bytes: bytes) -> tuple[bytes, int]:
    """Return (raw_pcm_bytes, sample_rate) from WAV container."""
    with io.BytesIO(wav_bytes) as buf:
        with wave.open(buf) as wf:
            rate = wf.getframerate()
            data = wf.readframes(wf.getnframes())
    return data, rate


def _play_blocking(pcm: bytes, sample_rate: int, device: int | None) -> None:
    """Play raw PCM (int16) synchronously via sounddevice."""
    import numpy as np
    import sounddevice as sd

    samples = np.frombuffer(pcm, dtype=np.int16)
    sd.play(samples, sample_rate, device=device)
    sd.wait()
