"""Tests for the Smart Turn v3 wrapper (fake onnxruntime session — no model file)."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import pytest

from jarvis_host.turn import _MAX_SAMPLES, SmartTurnDetector


class _FakeSession:
    def __init__(self, logit: float = 0.0) -> None:
        self.calls: list[dict[str, Any]] = []
        self._logit = logit

    def run(self, _outputs: None, inputs: dict[str, Any]) -> list[Any]:
        self.calls.append(inputs)
        return [np.array([[self._logit]], dtype=np.float32)]


def _make_detector(logit: float = 0.0) -> tuple[SmartTurnDetector, _FakeSession]:
    det = SmartTurnDetector(Path("/nonexistent/smart-turn.onnx"))
    fake = _FakeSession(logit)
    det._session = fake  # pre-seeded so load() is a no-op
    return det, fake


def _pcm(n: int, value: int = 1_000) -> bytes:
    return struct.pack(f"<{n}h", *([value] * n))


class TestProbability:
    def test_sigmoid_of_logit(self) -> None:
        det, _ = _make_detector(logit=0.0)
        assert det.probability(_pcm(16_000)) == pytest.approx(0.5)

    def test_high_logit_means_turn_complete(self) -> None:
        det, _ = _make_detector(logit=4.0)
        assert det.probability(_pcm(16_000)) > 0.9

    def test_input_features_shape(self) -> None:
        det, fake = _make_detector()
        det.probability(_pcm(16_000))
        assert fake.calls[0]["input_features"].shape == (1, 80, 800)


class TestWindowing:
    def test_short_audio_padded_at_beginning(self) -> None:
        det, _ = _make_detector()
        with patch("jarvis_host.turn.compute_whisper_log_mel_features") as mock_feats:
            mock_feats.return_value = np.zeros((80, 800), dtype=np.float32)
            det.probability(_pcm(16_000))  # 1 s of non-zero samples
        waveform = mock_feats.call_args[0][0]
        assert len(waveform) == _MAX_SAMPLES
        # Padding is leading zeros; the real audio sits at the end of the window.
        assert not waveform[: _MAX_SAMPLES - 16_000].any()
        assert waveform[-16_000:].all()

    def test_long_audio_keeps_the_end(self) -> None:
        det, _ = _make_detector()
        # 10 s: first 9 s zeros, last second non-zero — the end must survive.
        pcm = _pcm(9 * 16_000, value=0) + _pcm(16_000, value=1_000)
        with patch("jarvis_host.turn.compute_whisper_log_mel_features") as mock_feats:
            mock_feats.return_value = np.zeros((80, 800), dtype=np.float32)
            det.probability(pcm)
        waveform = mock_feats.call_args[0][0]
        assert len(waveform) == _MAX_SAMPLES
        assert waveform[-16_000:].all()


class TestAvailability:
    def test_unavailable_when_model_file_missing(self) -> None:
        assert not SmartTurnDetector(Path("/nonexistent/smart-turn.onnx")).is_available
