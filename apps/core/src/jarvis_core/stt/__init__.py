"""STT (speech-to-text) package."""

from .base import STTEngine, Transcription, TranscriptionSegment
from .whisper import WhisperSTTEngine

__all__ = ["STTEngine", "Transcription", "TranscriptionSegment", "WhisperSTTEngine"]
