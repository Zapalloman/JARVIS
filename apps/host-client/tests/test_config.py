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


def test_audio_devices_accept_names_and_indices(monkeypatch) -> None:
    """ALSA indices shift when USB devices (dis)connect — a stale index points
    at an output-only device and crashes the voice loop on start. Names are
    stable, so the config must accept both (and coerce digit strings, since
    env values always arrive as strings)."""
    monkeypatch.setenv("JARVIS_MIC_DEVICE", "pipewire")
    monkeypatch.setenv("JARVIS_SPEAKER_DEVICE", "13")
    cfg = HostConfig(_env_file=None)
    assert cfg.mic_device == "pipewire"
    assert cfg.speaker_device == 13


def test_audio_device_empty_env_means_default(monkeypatch) -> None:
    monkeypatch.setenv("JARVIS_MIC_DEVICE", "")
    cfg = HostConfig(_env_file=None)
    assert cfg.mic_device is None
