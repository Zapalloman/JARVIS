"""Microphone capture — bridges sounddevice callbacks into an asyncio queue."""

from __future__ import annotations

import asyncio
import io
import logging
import math
import os
import wave
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

_SAMPLE_WIDTH = 2  # int16 = 2 bytes per sample


class MicCapture:
    """Async context manager around sounddevice.RawInputStream.

    The sounddevice callback fires from a C thread; chunks are transferred
    to the async event loop via ``loop.call_soon_threadsafe``.

    If the audio device does not support the requested *sample_rate* natively
    (common with onboard ALSA devices like ALC887 that only do 44.1/48 kHz),
    the stream opens at the device's default sample rate and each chunk is
    resampled to *sample_rate* transparently.  The rest of the pipeline always
    sees 16 kHz int16 mono PCM.

    Expected format: int16, mono, ``sample_rate`` Hz, ``chunk_samples`` frames.
    """

    def __init__(
        self,
        *,
        device: int | str | None = None,
        sample_rate: int = 16_000,
        chunk_samples: int = 1_280,
    ) -> None:
        self._device = device
        self._target_rate = sample_rate
        self._chunk_samples = chunk_samples
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._stream: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None

        # Set when resampling is active (hw_rate != target_rate).
        self._hw_rate: int = sample_rate
        self._resample_fn: Any = None  # callable(np.ndarray) -> np.ndarray

    # ── sounddevice callback (C thread → asyncio) ──────────────────────────────

    def _callback(
        self,
        indata: bytes,
        frames: int,
        time: Any,
        status: Any,
    ) -> None:
        if self._loop is None:
            return

        raw = bytes(indata)

        if self._resample_fn is not None:
            # Resample from hw rate → target rate.
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            resampled = self._resample_fn(arr)
            raw = resampled.astype(np.int16).tobytes()

        self._loop.call_soon_threadsafe(self._queue.put_nowait, raw)

    # ── async context manager ──────────────────────────────────────────────────

    async def __aenter__(self) -> MicCapture:
        import sounddevice as sd

        self._loop = asyncio.get_running_loop()

        try:
            # Happy path: device supports the target rate natively.
            # PortAudio prints error messages to stderr from C before raising,
            # so we suppress fd 2 during the probe to keep the TUI clean.
            saved_stderr = os.dup(2)
            try:
                devnull = os.open(os.devnull, os.O_WRONLY)
                os.dup2(devnull, 2)
                os.close(devnull)
                self._stream = sd.RawInputStream(
                    device=self._device,
                    samplerate=self._target_rate,
                    channels=1,
                    dtype="int16",
                    blocksize=self._chunk_samples,
                    callback=self._callback,
                )
            finally:
                os.dup2(saved_stderr, 2)
                os.close(saved_stderr)
            self._hw_rate = self._target_rate
            self._resample_fn = None
            log.info(
                "Mic opened at %d Hz (native) on device %s",
                self._target_rate,
                self._device,
            )
        except sd.PortAudioError:
            # Device doesn't support target rate — open at its default rate
            # and set up resampling.
            info = sd.query_devices(self._device, kind="input")
            self._hw_rate = int(info["default_samplerate"])

            # Scale blocksize so each callback delivers ~the same duration.
            hw_blocksize = math.ceil(self._chunk_samples * self._hw_rate / self._target_rate)

            self._stream = sd.RawInputStream(
                device=self._device,
                samplerate=self._hw_rate,
                channels=1,
                dtype="int16",
                blocksize=hw_blocksize,
                callback=self._callback,
            )

            # Build a resample function using scipy for quality resampling.
            from scipy.signal import resample_poly

            g = math.gcd(self._hw_rate, self._target_rate)
            up = self._target_rate // g
            down = self._hw_rate // g

            def _resample(arr: np.ndarray, _u: int = up, _d: int = down) -> np.ndarray:
                return resample_poly(arr, _u, _d).astype(np.float32)  # type: ignore[no-any-return]

            self._resample_fn = _resample
            log.info(
                "Mic opened at %d Hz (device native) with resample → %d Hz "
                "(device %s, blocksize %d→%d)",
                self._hw_rate,
                self._target_rate,
                self._device,
                hw_blocksize,
                self._chunk_samples,
            )

        self._stream.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self._loop = None
        self._resample_fn = None

    # ── public API ─────────────────────────────────────────────────────────────

    async def read_chunk(self) -> bytes:
        """Block until the next audio chunk is available."""
        return await self._queue.get()

    async def drain(self) -> None:
        """Discard all currently queued chunks (e.g. audio captured while speaking)."""
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    def pop_buffered(self) -> list[bytes]:
        """Return and clear all chunks currently in the queue (non-blocking).

        Used by VoiceLoop to retrieve speech that accumulated while processing
        a previous utterance, so it is not lost when skipping the drain step.
        """
        chunks: list[bytes] = []
        while not self._queue.empty():
            try:
                chunks.append(self._queue.get_nowait())
            except asyncio.QueueEmpty:
                break
        return chunks

    @property
    def sample_rate(self) -> int:
        """Target sample rate (what the rest of the pipeline sees)."""
        return self._target_rate

    @property
    def chunk_samples(self) -> int:
        return self._chunk_samples


def pcm_to_wav(pcm: bytes, sample_rate: int = 16_000) -> bytes:
    """Wrap raw int16 mono PCM bytes in a RIFF/WAV container.

    Both faster-whisper (writes to a temp .wav file) and SpeechBrain
    (uses torchaudio.load on a BytesIO) need a valid WAV header.
    """
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(_SAMPLE_WIDTH)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()
