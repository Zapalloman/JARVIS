"""Shared test fixtures and module-level mocks for audio dependencies."""

from __future__ import annotations

import sys
from types import ModuleType
from unittest.mock import MagicMock

# sounddevice and pynput are not installed in CI / test environments.
# Stub them before any import of jarvis_host so all tests can run without
# real audio hardware or system libraries.

def _stub(name: str) -> MagicMock:
    m = MagicMock()  # no spec — allows any attribute access
    m.__name__ = name
    return m


for _mod in ("sounddevice", "pynput", "pynput.keyboard"):
    if _mod not in sys.modules:
        sys.modules[_mod] = _stub(_mod)

import pytest  # noqa: E402 — must come after sys.modules patching


@pytest.fixture()
def wav_silence() -> bytes:
    """Return 0.5 s of WAV silence (16 kHz, mono, int16)."""
    import io
    import wave

    pcm = bytes(16_000)  # 0.5 s at 16 kHz, int16 = 16000 bytes
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16_000)
        wf.writeframes(pcm)
    return buf.getvalue()
