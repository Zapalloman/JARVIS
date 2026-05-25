"""faster-whisper STT engine implementation."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path
from typing import Any

from .base import STTEngine, Transcription, TranscriptionSegment

log = logging.getLogger(__name__)


class WhisperSTTEngine(STTEngine):
    """STT engine backed by faster-whisper (CTranslate2 + Whisper).

    The model is lazy-loaded on first use so startup is instant.
    Transcription runs in a thread pool to keep the event loop unblocked.
    """

    def __init__(
        self,
        model_size: str = "small",
        device: str = "cuda",
        compute_type: str = "int8_float16",
    ) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._model: Any = None

    # ── internal ──────────────────────────────────────────────────────────────

    def _get_model(self) -> Any:
        if self._model is None:
            import faster_whisper

            log.info(
                "Loading faster-whisper model '%s' on %s (%s)",
                self._model_size,
                self._device,
                self._compute_type,
            )
            self._model = faster_whisper.WhisperModel(
                self._model_size,
                device=self._device,
                compute_type=self._compute_type,
            )
        return self._model

    def _transcribe_sync(self, audio: bytes, language: str | None) -> Transcription:
        model = self._get_model()

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(audio)
            tmp_path = tmp.name

        try:
            segments_iter, info = model.transcribe(
                tmp_path,
                language=language,
                beam_size=5,
                vad_filter=True,
                # Anti-hallucination: don't feed prior text back in (stops the
                # model spiralling into stock YouTube/credit phrases over
                # silence), and let faster-whisper skip silent stretches it
                # flags as likely hallucinations.
                condition_on_previous_text=False,
                hallucination_silence_threshold=2.0,
            )
            segments = [
                TranscriptionSegment(
                    text=seg.text.strip(),
                    start=seg.start,
                    end=seg.end,
                    language=info.language,
                    no_speech_prob=seg.no_speech_prob,
                    avg_logprob=seg.avg_logprob,
                )
                for seg in segments_iter
            ]
            return Transcription(
                text=" ".join(s.text for s in segments),
                segments=segments,
                language=info.language,
                duration=info.duration,
            )
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    # ── STTEngine interface ────────────────────────────────────────────────────

    async def transcribe(
        self,
        audio: bytes,
        language: str | None = None,
    ) -> Transcription:
        return await asyncio.to_thread(self._transcribe_sync, audio, language)

    @property
    def is_available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401

            return True
        except ImportError:
            return False
