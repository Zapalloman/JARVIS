"""STT engine interface and result models."""

from __future__ import annotations

from abc import ABC, abstractmethod

from pydantic import BaseModel, Field


class TranscriptionSegment(BaseModel):
    """A single timed segment from an STT transcription."""

    text: str
    start: float
    end: float
    language: str | None = None
    # Confidence signals (when the engine exposes them) used to reject
    # Whisper hallucinations over silence/noise. None = engine didn't report.
    no_speech_prob: float | None = None
    avg_logprob: float | None = None


class Transcription(BaseModel):
    """Full transcription result."""

    text: str = Field(description="Full concatenated text of all segments.")
    segments: list[TranscriptionSegment]
    language: str = Field(description="Detected or specified BCP-47 language code.")
    duration: float = Field(description="Audio duration in seconds.")


class STTEngine(ABC):
    """Abstract speech-to-text engine."""

    @abstractmethod
    async def transcribe(
        self,
        audio: bytes,
        language: str | None = None,
    ) -> Transcription:
        """Transcribe raw audio bytes.

        Args:
            audio: Raw audio data (WAV/PCM/any format faster-whisper can decode).
            language: BCP-47 code (e.g. 'es', 'en'). None = auto-detect.

        Returns:
            Transcription with full text, per-segment timestamps, and detected language.
        """

    @property
    @abstractmethod
    def is_available(self) -> bool:
        """True if the underlying model/library is installed and ready."""
