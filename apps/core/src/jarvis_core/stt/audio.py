"""Audio ingestion helpers: normalize browser recordings to WAV.

Browser ``MediaRecorder`` uploads arrive as ``audio/mp4`` (iOS Safari) or
``audio/webm`` (Chrome), which Parakeet's WAV-only decoder can't read.
``ensure_wav`` transcodes those containers to 16 kHz mono PCM WAV via
ffmpeg; anything not recognized (WAV included) passes through untouched so
engines that decode other formats themselves keep working.

ffmpeg reads from a temp file, not stdin: iOS MP4 puts the moov atom at the
end, which breaks demuxing from a non-seekable pipe.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile

log = logging.getLogger(__name__)

_TARGET_SAMPLE_RATE = 16_000
_FFMPEG_TIMEOUT_S = 30.0


class TranscodeError(RuntimeError):
    """ffmpeg failed to decode the uploaded audio."""


def _needs_transcode(data: bytes) -> bool:
    if len(data) < 12:
        return False
    if data[:4] == b"\x1a\x45\xdf\xa3":  # WebM/Matroska (Chrome, Firefox)
        return True
    if data[4:8] == b"ftyp":  # MP4/M4A (iOS Safari)
        return True
    return data[:4] == b"OggS"  # Ogg (older Firefox opus)


async def ensure_wav(data: bytes) -> bytes:
    """Return *data* as 16 kHz mono PCM WAV when it's a browser container.

    WAV and unrecognized payloads are returned as-is. Raises
    :class:`TranscodeError` when ffmpeg can't decode a recognized container.
    """
    if not _needs_transcode(data):
        return data

    with tempfile.NamedTemporaryFile(suffix=".audio") as src:
        src.write(data)
        src.flush()
        try:
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                src.name,
                "-ac",
                "1",
                "-ar",
                str(_TARGET_SAMPLE_RATE),
                "-f",
                "wav",
                "pipe:1",
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise TranscodeError("ffmpeg is not installed on the Hub") from exc
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=_FFMPEG_TIMEOUT_S)
        except TimeoutError as exc:
            proc.kill()
            raise TranscodeError("ffmpeg timed out") from exc

    if proc.returncode != 0 or not out:
        detail = err.decode(errors="replace").strip()[-300:] or "unknown ffmpeg error"
        raise TranscodeError(detail)
    log.debug("transcoded %d container bytes → %d bytes WAV", len(data), len(out))
    return out
