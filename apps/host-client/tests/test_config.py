"""Host config defaults — pin decisions that affect voice latency."""

from __future__ import annotations

from jarvis_host.config import HostConfig


def test_silence_seconds_default_is_fast() -> None:
    """KI-34: endpointing is the #1 voice-latency lever.

    The default sustained-silence window that ends an utterance must stay low
    (≤1.0s) so the STT fires quickly after the owner stops talking. Read the
    field default directly (not an instance) so a user .env cannot mask it.
    """
    default = HostConfig.model_fields["silence_seconds"].default
    assert default <= 1.0
    assert default == 0.8
