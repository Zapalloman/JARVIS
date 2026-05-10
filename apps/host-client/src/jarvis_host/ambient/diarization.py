"""Lightweight speaker diarization — classifies each audio segment as owner or other.

Reuses the SpeakerVerifier from Phase 2.4 to answer the one question that
matters for ambient mode: "is this segment the enrolled owner speaking?"

Not a full multi-speaker diarization system — no clustering, no speaker tracking
across turns. The result is binary: owner vs other. That is sufficient to enforce
the anti-injection gate (ADR 0011) while still summarising everyone else's speech.
"""

from __future__ import annotations

import logging

from jarvis_core.speaker.base import SpeakerVerifier

log = logging.getLogger(__name__)


class Diarizer:
    """Classifies audio segments as owner vs other using ECAPA embeddings.

    Args:
        verifier:           SpeakerVerifier instance from Phase 2.4.
        threshold_override: Cosine similarity threshold override.
                            None = use the value reported by the verifier itself.
    """

    def __init__(
        self,
        *,
        verifier: SpeakerVerifier,
        threshold_override: float | None = None,
    ) -> None:
        self._verifier = verifier
        self._threshold_override = threshold_override

    async def is_owner(self, wav: bytes) -> bool:
        """Return True if *wav* sounds like the enrolled owner.

        Conservative: returns False when no voiceprint is enrolled, when the
        verifier is unavailable, or when any exception occurs.
        """
        if not self._verifier.is_enrolled:
            return False

        try:
            result = await self._verifier.verify(wav)
            threshold = (
                self._threshold_override
                if self._threshold_override is not None
                else result.threshold
            )
            return result.score >= threshold
        except Exception:
            log.exception("Speaker verification failed during diarization — treating as other")
            return False
