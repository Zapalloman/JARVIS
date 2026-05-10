"""TranscriptStream — continuous audio segmentation → STT → diarization.

Segments audio from AmbientCapture by source (mic / monitor), transcribes
each segment in-process, diarizes it, and yields TranscriptSegments ready
for AmbientSession.add_segment().

Segmentation: accumulates chunks per source until either:
  - ``silence_chunks`` consecutive chunks fall below ``silence_threshold`` RMS, or
  - ``max_segment_chunks`` is reached (hard cap, ~30 s by default).

Privacy (ADR 0004 + 0011):
  - Monitor-source segments are NEVER labelled as owner: system audio
    (meeting participants, YouTube, etc.) is not the user speaking into the mic.
  - The is_owner flag stays False for all non-mic sources, regardless of
    what the SpeakerVerifier would return.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncGenerator

import numpy as np
from jarvis_core.ambient.session import TranscriptSegment
from jarvis_core.stt.base import STTEngine

from ..capture import pcm_to_wav
from .audio_capture import AmbientCapture
from .diarization import Diarizer

log = logging.getLogger(__name__)

_DEFAULT_SILENCE_THRESHOLD = 0.01
_DEFAULT_SILENCE_CHUNKS = 12    # ~1 s silence at 80 ms / chunk
_DEFAULT_MAX_SEGMENT_CHUNKS = 375  # ~30 s at 80 ms / chunk


def _rms(chunk: bytes) -> float:
    """Normalised root-mean-square energy of a raw int16 PCM chunk."""
    if not chunk:
        return 0.0
    arr = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32_768.0
    return float(np.sqrt(np.mean(arr**2)))


class TranscriptStream:
    """Yields diarized TranscriptSegments from a live AmbientCapture.

    Args:
        capture:              AmbientCapture providing tagged audio chunks.
        stt:                  STT engine (called in-process, no HTTP hop).
        diarizer:             Diarizer for mic-source speaker classification.
        silence_threshold:    RMS below which a chunk is considered silent.
        silence_chunks:       Consecutive silent chunks needed to flush a segment.
        max_segment_chunks:   Hard segment length limit (prevents unbounded growth).
        sample_rate:          Sample rate in Hz — must match capture's sample_rate.
    """

    def __init__(
        self,
        *,
        capture: AmbientCapture,
        stt: STTEngine,
        diarizer: Diarizer,
        silence_threshold: float = _DEFAULT_SILENCE_THRESHOLD,
        silence_chunks: int = _DEFAULT_SILENCE_CHUNKS,
        max_segment_chunks: int = _DEFAULT_MAX_SEGMENT_CHUNKS,
        sample_rate: int = 16_000,
    ) -> None:
        self._capture = capture
        self._stt = stt
        self._diarizer = diarizer
        self._silence_threshold = silence_threshold
        self._silence_chunks = silence_chunks
        self._max_segment_chunks = max_segment_chunks
        self._sample_rate = sample_rate

    # ── async generator ────────────────────────────────────────────────────────

    async def segments(self) -> AsyncGenerator[TranscriptSegment, None]:
        """Yield diarized TranscriptSegments until cancelled."""
        chunks: dict[str, list[bytes]] = {"mic": [], "monitor": []}
        silent_streak: dict[str, int] = {"mic": 0, "monitor": 0}
        session_t0 = time.monotonic()
        t_start: dict[str, float] = {"mic": 0.0, "monitor": 0.0}

        while True:
            source, chunk = await self._capture.read_chunk()

            if source not in chunks:
                continue

            chunks[source].append(chunk)
            rms = _rms(chunk)

            if rms < self._silence_threshold:
                silent_streak[source] += 1
            else:
                silent_streak[source] = 0

            should_flush = (
                silent_streak[source] >= self._silence_chunks
                or len(chunks[source]) >= self._max_segment_chunks
            )

            if should_flush and chunks[source]:
                seg = await self._flush(
                    source,
                    chunks[source],
                    t_start[source],
                    session_t0,
                )
                t_start[source] = time.monotonic() - session_t0
                chunks[source] = []
                silent_streak[source] = 0

                if seg is not None:
                    yield seg

    # ── internals ──────────────────────────────────────────────────────────────

    async def _flush(
        self,
        source: str,
        raw_chunks: list[bytes],
        t_start_rel: float,
        session_t0: float,
    ) -> TranscriptSegment | None:
        """Transcribe + diarize one accumulated segment.

        Returns None when the segment contains no speech.
        """
        raw = b"".join(raw_chunks)
        t_end_rel = time.monotonic() - session_t0

        wav = pcm_to_wav(raw, self._sample_rate)
        try:
            result = await self._stt.transcribe(wav)
        except Exception:
            log.exception("STT failed for %s segment — skipping", source)
            return None

        text = result.text.strip()
        if not text:
            return None

        # Monitor/system audio is NEVER the owner (ADR 0011 anti-injection gate).
        owner = source == "mic" and await self._diarizer.is_owner(wav)
        speaker_id = "owner" if owner else f"other_{source}"

        return TranscriptSegment(
            speaker_id=speaker_id,
            text=text,
            t_start=t_start_rel,
            t_end=t_end_rel,
            is_owner=owner,
        )
