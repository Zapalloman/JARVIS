"""Tests for the Smart Turn v3 wrapper.

The onnxruntime session is faked (injected) so these run without the real model
or the onnxruntime package — they exercise the PCM→features plumbing, the 8 s
trim/pad, the probability parsing, and graceful degradation, not the neural net.
"""

from __future__ import annotations

import struct

import numpy as np
import pytest

from jarvis_host._whisper_features import _CHUNK_SAMPLES, _N_MELS
from jarvis_host.turn_detector import SmartTurnV3, make_smart_turn


class _FakeSession:
    """Stands in for an onnxruntime InferenceSession.

    Records every feed dict and returns a single sigmoid probability, so tests
    can assert the fed features and the parsed output.
    """

    def __init__(self, prob: float) -> None:
        self.feeds: list[dict[str, np.ndarray]] = []
        self._prob = prob

    def run(self, _outputs: object, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.feeds.append(feeds)
        return [np.array([[self._prob]], dtype=np.float32)]


def _pcm(n_samples: int, amplitude: int = 8_000) -> bytes:
    return struct.pack(f"<{n_samples}h", *([amplitude] * n_samples))


def _turn_with(session: _FakeSession) -> SmartTurnV3:
    turn = SmartTurnV3("/nonexistent/smart-turn-v3.onnx")
    turn._session = session  # inject → load() is skipped
    return turn


# ── feature plumbing ────────────────────────────────────────────────────────────


class TestFeatures:
    def test_feeds_input_features_1x80x800_float32(self) -> None:
        session = _FakeSession(0.5)
        turn = _turn_with(session)
        turn.completion_probability(_pcm(_CHUNK_SAMPLES))
        feats = session.feeds[0]["input_features"]
        assert feats.shape == (1, _N_MELS, 800)
        assert feats.dtype == np.float32

    def test_short_pcm_still_produces_full_window(self) -> None:
        """A sub-8s utterance is front-padded, not rejected."""
        session = _FakeSession(0.5)
        turn = _turn_with(session)
        turn.completion_probability(_pcm(4_000))  # 0.25 s
        assert session.feeds[0]["input_features"].shape == (1, _N_MELS, 800)

    def test_long_pcm_uses_last_8s(self) -> None:
        """More than 8 s of audio keeps the trailing window (recent context)."""
        session = _FakeSession(0.5)
        turn = _turn_with(session)
        turn.completion_probability(_pcm(_CHUNK_SAMPLES * 3))  # 24 s
        assert session.feeds[0]["input_features"].shape == (1, _N_MELS, 800)

    def test_empty_pcm_does_not_crash(self) -> None:
        session = _FakeSession(0.3)
        turn = _turn_with(session)
        assert turn.completion_probability(b"") == pytest.approx(0.3, abs=1e-6)


# ── probability parsing ─────────────────────────────────────────────────────────


class TestProbability:
    def test_returns_scalar_probability(self) -> None:
        session = _FakeSession(0.87)
        turn = _turn_with(session)
        assert turn.completion_probability(_pcm(16_000)) == pytest.approx(0.87, abs=1e-6)

    def test_parses_regardless_of_output_shape(self) -> None:
        """Output read defensively via reshape(-1)[0]."""

        class _WeirdShapeSession:
            def run(self, _o: object, _f: dict[str, np.ndarray]) -> list[np.ndarray]:
                return [np.array([0.42], dtype=np.float32)]  # (1,) not (1,1)

        turn = SmartTurnV3("/x.onnx")
        turn._session = _WeirdShapeSession()
        assert turn.completion_probability(_pcm(16_000)) == pytest.approx(0.42, abs=1e-6)


# ── graceful degradation ────────────────────────────────────────────────────────


class TestAvailability:
    def test_is_available_false_when_model_missing(self) -> None:
        assert SmartTurnV3("/nonexistent/smart-turn-v3.onnx").is_available is False

    def test_make_smart_turn_returns_none_when_unavailable(self) -> None:
        assert make_smart_turn("/nonexistent/smart-turn-v3.onnx") is None

    def test_rejects_non_16k_sample_rate(self) -> None:
        with pytest.raises(ValueError, match="16 kHz"):
            SmartTurnV3("/x.onnx", sample_rate=8_000)
