"""Speaker verification package."""

from .base import SpeakerVerifier, VerificationResult
from .speechbrain import SpeechBrainVerifier

__all__ = ["SpeakerVerifier", "SpeechBrainVerifier", "VerificationResult"]
