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
            # Use plain "json" — verbose_json returns a raw dict in groq SDK 1.x
            # and the typed TranscriptionVerbose is not reliably populated.
        }
        if language:
            kwargs["language"] = language

        resp = await client.audio.transcriptions.create(**kwargs)  # type: ignore[arg-type]

        # SDK 1.x returns a Transcription object with just .text for json format.
        # Handle both object and dict defensively.
        if isinstance(resp, dict):
            text = str(resp.get("text", "")).strip()
        else:
            text = str(getattr(resp, "text", "") or "").strip()

        detected_lang = language or "es"
        segments = [TranscriptionSegment(text=text, start=0.0, end=0.0, language=detected_lang)]

        return Transcription(text=text, segments=segments, language=detected_lang, duration=0.0)

    @property
    def is_available(self) -> bool:
        try:
            import groq  # noqa: F401

            return bool(self._api_key)
        except ImportError:
            return False
