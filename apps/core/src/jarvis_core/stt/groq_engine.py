"""Groq Whisper STT engine — fast cloud transcription via Groq's LPU API."""

from __future__ import annotations

import io
import logging

from .base import STTEngine, Transcription, TranscriptionSegment

log = logging.getLogger(__name__)

_MODEL = "whisper-large-v3-turbo"


class GroqSTTEngine(STTEngine):
    """STT engine backed by Groq's whisper-large-v3-turbo (~200-400ms latency).

    Requires ``groq>=0.9`` and a valid GROQ_API_KEY.  The client is lazy-loaded
    on first use so the engine can be constructed without importing groq at
    module level (keeps startup fast when the dep is absent).
    """

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key
        self._client: object | None = None

    def _get_client(self) -> object:
        if self._client is None:
            from groq import AsyncGroq

            self._client = AsyncGroq(api_key=self._api_key)
        return self._client

    async def transcribe(self, audio: bytes, language: str | None = None) -> Transcription:
        from groq import AsyncGroq

        client: AsyncGroq = self._get_client()  # type: ignore[assignment]

        kwargs: dict[str, object] = {
            "model": _MODEL,
            "file": ("audio.wav", io.BytesIO(audio), "audio/wav"),
            "response_format": "verbose_json",
        }
        if language:
            kwargs["language"] = language

        resp = await client.audio.transcriptions.create(**kwargs)  # type: ignore[arg-type]

        detected_lang: str = getattr(resp, "language", None) or language or "es"
        duration: float = float(getattr(resp, "duration", 0.0) or 0.0)

        raw_segs = getattr(resp, "segments", None) or []
        segments = [
            TranscriptionSegment(
                text=seg.text.strip(),
                start=float(seg.start),
                end=float(seg.end),
                language=detected_lang,
            )
            for seg in raw_segs
        ]
        if not segments:
            segments = [
                TranscriptionSegment(
                    text=resp.text.strip(),
                    start=0.0,
                    end=duration,
                    language=detected_lang,
                )
            ]

        return Transcription(
            text=resp.text.strip(),
            segments=segments,
            language=detected_lang,
            duration=duration,
        )

    @property
    def is_available(self) -> bool:
        try:
            import groq  # noqa: F401

            return bool(self._api_key)
        except ImportError:
            return False
