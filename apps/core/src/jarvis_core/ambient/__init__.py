"""Ambient / meeting mode — rolling transcript, trigger detection, privacy policy."""

from .policy_hook import apply_ambient_policy
from .session import AmbientSession, TranscriptSegment
from .triggers import AmbientTriggerEvent, AmbientTriggers

__all__ = [
    "AmbientSession",
    "AmbientTriggerEvent",
    "AmbientTriggers",
    "TranscriptSegment",
    "apply_ambient_policy",
]
