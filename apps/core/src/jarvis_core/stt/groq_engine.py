"""Groq Whisper STT engine — fast cloud transcription via Groq's LPU API."""

from __future__ import annotations

import io
import logging
import os
from typing import Any

from .base import STTEngine, Transcription, TranscriptionSegment

log = logging.getLogger(__name__)

# Full large-v3 (not -turbo): turbo is faster but less accurate and was producing
# "close-but-wrong" transcripts ("texto parecido"). On Groq's LPU the latency
# difference is marginal, so accuracy wins. Override with JARVIS_GROQ_STT_MODEL.
_DEFAULT_MODEL = "whisper-large-v3"

# Biasing prompts (KI-39): Whisper reads the *style/vocabulary* of the prompt,
# not instructions — and crucially the prompt's LANGUAGE biases the output
# language. A bilingual ES/EN prompt was pushing large-v3 to emit Spanish even
# with language="en" (English speech came back translated). So: when the caller
# forces a language, bias with a prompt written entirely in that language; the
# bilingual prompt is only for auto-detect. JARVIS_GROQ_STT_PROMPT overrides all.
_MONOLINGUAL_PROMPTS: dict[str, str] = {
    "en": "Conversation with Jarvis, a personal assistant.",
    "es": "Conversación con Jarvis, un asistente personal.",
}
_DEFAULT_PROMPT = "Conversación con Jarvis, un asistente personal. Español y English."

# verbose_json reports the detected language as a full English name
# ("english"), not an ISO code. Map the ones we route on; anything else is
# passed through lowercased.
_LANG_NAME_TO_CODE: dict[str, str] = {
    "english": "en",
    "spanish": "es",
    "portuguese": "pt",
    "french": "fr",
    "german": "de",
    "italian": "it",
}


def _field(obj: Any, key: str) -> Any:
    """Read `key` from a dict or an attribute — verbose_json responses come
    back as raw dicts in groq SDK 1.x, but typed objects elsewhere."""
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _normalize_language(raw: Any) -> str | None:
    """'English' / 'en' → 'en'; unknown names pass through lowercased."""
    if not raw or not isinstance(raw, str):
        return None
    name: str = raw.strip().lower()
    if len(name) == 2:
        return name
    return _LANG_NAME_TO_CODE.get(name, name)


class GroqSTTEngine(STTEngine):
    """STT engine backed by Groq's Whisper (``whisper-large-v3`` by default).

    Requires ``groq>=0.9`` and a valid GROQ_API_KEY.  The client is lazy-loaded
    on first use so the engine can be constructed without importing groq at
    module level (keeps startup fast when the dep is absent).

    Accuracy knobs (fix for "texto parecido"): full ``large-v3`` instead of
    ``-turbo``, a vocabulary-biasing ``prompt``, and ``temperature=0`` to stop
    the decoder from inventing words. Model/prompt overridable via env.

    KI-39 knobs: the biasing prompt is monolingual when ``language`` is forced
    (a bilingual prompt biases Whisper to translate), and ``verbose_json``
    exposes the model's detected language (WARN on mismatch) plus per-segment
    ``no_speech_prob``/``avg_logprob`` so the host's hallucination gate works
    with this engine too.
    """

    def __init__(
        self,
        api_key: str,
        model: str | None = None,
        prompt: str | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model or os.getenv("JARVIS_GROQ_STT_MODEL") or _DEFAULT_MODEL
        # Explicit prompt (arg or env, empty string = disabled) always wins;
        # None = pick per-call based on the forced language.
        if prompt is not None:
            self._prompt_override: str | None = prompt
        else:
            self._prompt_override = os.getenv("JARVIS_GROQ_STT_PROMPT")
        self._client: object | None = None

    def _get_client(self) -> object:
        if self._client is None:
            from groq import AsyncGroq

            self._client = AsyncGroq(api_key=self._api_key)
        return self._client

    def _prompt_for(self, language: str | None) -> str:
        if self._prompt_override is not None:
            return self._prompt_override
        if language:
            # Unknown forced language → no prompt: biasing in the wrong
            # language is worse than no bias at all.
            return _MONOLINGUAL_PROMPTS.get(language.lower(), "")
        return _DEFAULT_PROMPT

    async def transcribe(self, audio: bytes, language: str | None = None) -> Transcription:
        from groq import AsyncGroq

        client: AsyncGroq = self._get_client()

        kwargs: dict[str, object] = {
            "model": self._model,
            "file": ("audio.wav", io.BytesIO(audio), "audio/wav"),
            # temperature=0: deterministic decoding, no "creative" guesses.
            "temperature": 0,
            # verbose_json: detected language + per-segment confidence
            # (no_speech_prob / avg_logprob) for the hallucination gate.
            # Comes back as a raw dict in groq SDK 1.x — parsed defensively.
            "response_format": "verbose_json",
        }
        if language:
            kwargs["language"] = language
        prompt = self._prompt_for(language)
        if prompt:
            kwargs["prompt"] = prompt

        resp = await client.audio.transcriptions.create(**kwargs)

        text = str(_field(resp, "text") or "").strip()
        detected = _normalize_language(_field(resp, "language"))
        try:
            duration = float(_field(resp, "duration") or 0.0)
        except (TypeError, ValueError):
            duration = 0.0

        # When the caller forces a language, keep reporting it (downstream
        # picks the TTS voice from this) — the detected value is
        # instrumentation for KI-39, not routing.
        lang = language or detected or "es"
        if language and detected and detected != language.lower():
            log.warning(
                "STT language mismatch (KI-39): forced=%r but Whisper detected=%r text=%r",
                language,
                detected,
                text[:60],
            )

        segments = []
        for raw_seg in _field(resp, "segments") or []:
            seg_text = str(_field(raw_seg, "text") or "").strip()
            try:
                start = float(_field(raw_seg, "start") or 0.0)
                end = float(_field(raw_seg, "end") or 0.0)
            except (TypeError, ValueError):
                start = end = 0.0

            def _prob(value: Any) -> float | None:
                try:
                    return None if value is None else float(value)
                except (TypeError, ValueError):
                    return None

            segments.append(
                TranscriptionSegment(
                    text=seg_text,
                    start=start,
                    end=end,
                    language=lang,
                    no_speech_prob=_prob(_field(raw_seg, "no_speech_prob")),
                    avg_logprob=_prob(_field(raw_seg, "avg_logprob")),
                )
            )
        if not segments:
            segments = [TranscriptionSegment(text=text, start=0.0, end=duration, language=lang)]

        return Transcription(text=text, segments=segments, language=lang, duration=duration)

    @property
    def is_available(self) -> bool:
        try:
            import groq  # noqa: F401

            return bool(self._api_key)
        except ImportError:
            return False
