"""TTS engine interface."""

from __future__ import annotations

from abc import ABC, abstractmethod


class TTSEngine(ABC):
    """Abstract text-to-speech engine.

    Implementations are swappable: Piper (local, CPU) for Phase 2,
    Coqui XTTS (voice cloning) or cloud providers later.
    """

    @abstractmethod
    async def synthesize(self, text: str, language: str = "es") -> bytes:
        """Synthesize *text* to WAV audio bytes.

        Args:
            text: Plain text to speak. Must not be empty.
            language: BCP-47 language code used to select the voice model
                      (e.g. ``"es"``, ``"en"``). Implementations may accept
                      longer codes like ``"es_ES"`` and normalise internally.

        Returns:
            Raw WAV file bytes (RIFF/PCM, mono, model-native sample rate).

        Raises:
            ValueError: If *text* is empty.
            RuntimeError: If the engine or voice model is unavailable.
        """

    @property
    @abstractmethod
    def is_available(self) -> bool:
        """True if the underlying binary/library is installed and ready."""
