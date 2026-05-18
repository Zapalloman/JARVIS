"""EdgeTTS engine — free Microsoft neural TTS via the Edge browser speech API."""

from __future__ import annotations

import asyncio
import logging
import subprocess

from .base import TTSEngine

log = logging.getLogger(__name__)

# High-quality neural voices for each language. Male, MCU-butler tone for ES/EN.
_VOICES: dict[str, str] = {
    "es": "es-ES-AlvaroNeural",
    "en": "en-GB-RyanNeural",
    "pt": "pt-BR-AntonioNeural",
    "fr": "fr-FR-HenriNeural",
    "de": "de-DE-ConradNeural",
}
_DEFAULT_VOICE = "es-ES-AlvaroNeural"


def _mp3_to_wav(mp3_bytes: bytes) -> bytes:
    """Convert MP3 bytes → WAV bytes using ffmpeg (mono 22 kHz int16)."""
    result = subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "quiet",
            "-i",
            "pipe:0",
            "-f",
            "wav",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "22050",
            "-ac",
            "1",
            "pipe:1",
        ],
        input=mp3_bytes,
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg conversion failed: {result.stderr.decode()[:200]}")
    return result.stdout


class EdgeTTSEngine(TTSEngine):
    """Text-to-speech via Microsoft Edge's neural TTS (free, no API key).

    Requires ``edge-tts>=6`` and ``ffmpeg`` in PATH for MP3→WAV conversion.
    Latency: ~300-600ms round-trip (cloud synthesis).
    """

    async def synthesize(self, text: str, language: str = "es") -> bytes:
        if not text:
            raise ValueError("text must not be empty")

        from edge_tts import Communicate

        lang = language[:2].lower()
        voice = _VOICES.get(lang, _DEFAULT_VOICE)
        log.debug("EdgeTTS synthesizing %d chars with voice %s", len(text), voice)

        communicate = Communicate(text, voice)
        mp3_chunks: list[bytes] = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                mp3_chunks.append(chunk["data"])

        mp3_bytes = b"".join(mp3_chunks)
        if not mp3_bytes:
            raise RuntimeError("EdgeTTS returned empty audio")

        wav = await asyncio.to_thread(_mp3_to_wav, mp3_bytes)
        log.debug("EdgeTTS: %d MP3 bytes → %d WAV bytes", len(mp3_bytes), len(wav))
        return wav

    @property
    def is_available(self) -> bool:
        try:
            import shutil

            import edge_tts  # noqa: F401

            return shutil.which("ffmpeg") is not None
        except ImportError:
            return False
