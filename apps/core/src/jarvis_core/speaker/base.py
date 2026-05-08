"""Speaker verifier interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from pydantic import BaseModel, Field


class VerificationResult(BaseModel):
    """Result of a speaker verification attempt."""

    accepted: bool = Field(description="True if the speaker matches the enrolled owner.")
    score: float = Field(description="Cosine similarity vs stored embedding (0.0-1.0).")
    threshold: float = Field(description="Threshold used for the decision.")


class SpeakerVerifier(ABC):
    """Abstract speaker verifier.

    Implementations are swappable: SpeechBrain ECAPA-TDNN (Phase 2.4),
    NIM TitaNet self-hosted (future), etc.

    Privacy contract (ADR 0004 + 0005):
    - Voiceprints are **biometric** data: they never leave the host.
    - Stored encrypted at rest; key is ``JARVIS_MASTER_KEY``.
    - Never logged, never transmitted.
    - After two consecutive failures the caller should fall back to text
      confirmation rather than locking the user out.
    """

    @abstractmethod
    async def enroll(self, audio: bytes) -> None:
        """Compute and persist an encrypted embedding from *audio*.

        *audio* should be ~30 s of clean speech (WAV/PCM bytes, 16 kHz mono).
        Raises ``ValueError`` if ``JARVIS_MASTER_KEY`` is not set.
        """

    @abstractmethod
    async def verify(self, audio: bytes) -> VerificationResult:
        """Verify whether *audio* matches the enrolled owner.

        Raises ``RuntimeError`` if no voiceprint is enrolled yet.
        """

    @property
    @abstractmethod
    def is_enrolled(self) -> bool:
        """True if an encrypted voiceprint is present on disk."""

    @property
    @abstractmethod
    def is_available(self) -> bool:
        """True if the underlying library is installed and ready."""

    @property
    @abstractmethod
    def consecutive_failures(self) -> int:
        """Number of consecutive verification failures since the last accept.

        Callers should fall back to text confirmation when this reaches 2.
        """
