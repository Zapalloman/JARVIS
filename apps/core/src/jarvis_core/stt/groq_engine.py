"""Groq Whisper STT engine — fast cloud transcription via Groq's LPU API."""

from __future__ import annotations

import io
import logging
import os

from .base import STTEngine, Transcription, TranscriptionSegment

log = logging.getLogger(__name__)

# Full large-v3 (not -turbo): turbo is faster but less accurate and was producing
# "close-but-wrong" transcripts ("texto parecido"). On Groq's LPU the latency
# difference is marginal, so accuracy wins. Override with JARVIS_GROQ_STT_MODEL.
_DEFAULT_MODEL = "whisper-large-v3"

# Biasing prompt: nudges Whisper toward our vocabulary (the assistant's name,
# bilingual ES/EN) which materially reduces errors on names/short utterances.
# Whisper only reads the *style/vocabulary* of this text, not instructions.
_DEFAULT_PROMPT = "Conversación con Jarvis, un asistente personal. Español y English."


class GroqSTTEngine(STTEngine):
    """STT engine backed by Groq's Whisper (``whisper-large-v3`` by default).

    Requires ``groq>=0.9`` and a valid GROQ_API_KEY.  The client is lazy-loaded
    on first use so the engine can be constructed without importing groq at
    module level (keeps startup fast when the dep is absent).

    Accuracy knobs (fix for "texto parecido"): full ``large-v3`` instead of
    ``-turbo``, a vocabulary-biasing ``prompt``, and ``temperature=0`` to stop
    the decoder from inventing words. Model/prompt overridable via env.
    """

    def __init__(
        self,
        api_key: str,
        model: str | None = None,
        prompt: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model or os.getenv("JARVIS_GROQ_STT_MODEL") or _DEFAULT_MODEL
        # Allow disabling the prompt with an explicit empty env value.
        if prompt is not None:
            self._prompt = prompt
        else:
            env_prompt = os.getenv("JARVIS_GROQ_STT_PROMPT")
            self._prompt = env_prompt if env_prompt is not None else _DEFAULT_PROMPT
        self._client: object | None = None

    def _get_client(self) -> object:
        if self._client is None:
            from groq import AsyncGroq

            self._client = AsyncGroq(api_key=self._api_key)
        return self._client

    async def transcribe(self, audio: bytes, language: str | None = None) -> Transcription:
        from groq import AsyncGroq

        client: AsyncGroq = self._get_client()

        kwargs: dict[str, object] = {
            "model": self._model,
            "file": ("audio.wav", io.BytesIO(audio), "audio/wav"),
            # temperature=0: deterministic decoding, no "creative" guesses.
            "temperature": 0,
            # Use plain "json" — verbose_json returns a raw dict in groq SDK 1.x
            # and the typed TranscriptionVerbose is not reliably populated.
        }
        if language:
            kwargs["language"] = language
        if self._prompt:
            kwargs["prompt"] = self._prompt

        resp = await client.audio.transcriptions.create(**kwargs)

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
