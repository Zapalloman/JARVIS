"""Wake-word detector interface."""

from __future__ import annotations

from abc import ABC, abstractmethod


class WakeWordDetector(ABC):
    """Abstract wake-word detector.

    Designed for swap: openWakeWord (default) can be replaced by
    Picovoice Porcupine, Rhasspy snowboy, or a custom ONNX model later.

    Callers feed raw audio chunks synchronously (audio capture callbacks
    are typically synchronous). The async voice-loop wrapper lives in
    Phase 2.5 (``apps/host-client``).

    Expected audio format: 16-bit signed little-endian PCM, mono, 16 kHz.
    Recommended chunk size: 1280 samples (80 ms) — the native frame size
    for openWakeWord. Smaller/larger chunks are accepted but may affect
    accuracy or latency.
    """

    @abstractmethod
    def process_chunk(self, audio_chunk: bytes) -> bool:
        """Feed one audio chunk to the detector.

        Returns:
            True if the wake word was detected above the configured threshold.
        """

    @abstractmethod
    def reset(self) -> None:
        """Reset internal state after a wake-word fires.

        Call this once after receiving True from process_chunk so the
        detector does not re-fire on the tail of the same utterance.
        """

    @property
    @abstractmethod
    def is_available(self) -> bool:
        """True if the underlying library is installed and ready."""
