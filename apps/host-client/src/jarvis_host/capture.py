"""Microphone capture — bridges sounddevice callbacks into an asyncio queue."""

from __future__ import annotations

import asyncio
import io
import wave
from typing import Any

_SAMPLE_WIDTH = 2  # int16 = 2 bytes per sample


class MicCapture:
    """Async context manager around sounddevice.RawInputStream.

    The sounddevice callback fires from a C thread; chunks are transferred
    to the async event loop via ``loop.call_soon_threadsafe``.

    Expected format: int16, mono, ``sample_rate`` Hz, ``chunk_samples`` frames.
    """

    def __init__(
        self,
        *,
        device: int | None = None,
        sample_rate: int = 16_000,
        chunk_samples: int = 1_280,
    ) -> None:
        self._device = device
        self._sample_rate = sample_rate
        self._chunk_samples = chunk_samples
        self._queue: asyncio.Queue[bytes] = asyncio.Queue()
        self._stream: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None

    # ── sounddevice callback (C thread → asyncio) ──────────────────────────────

    def _callback(
        self,
        indata: bytes,
        frames: int,  # noqa: ARG002
        time: Any,  # noqa: ARG002
        status: Any,  # noqa: ARG002
    ) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._queue.put_nowait, bytes(indata))

    # ── async context manager ──────────────────────────────────────────────────

    async def __aenter__(self) -> "MicCapture":
        import sounddevice as sd

        self._loop = asyncio.get_running_loop()
        self._stream = sd.RawInputStream(
            device=self._device,
            samplerate=self._sample_rate,
            channels=1,
            dtype="int16",
            blocksize=self._chunk_samples,
            callback=self._callback,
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

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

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
