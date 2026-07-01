"""Tests for the Silero VAD wrapper.

The onnxruntime session is faked (injected) so these run without the real model
or the onnxruntime package — they exercise the buffering, windowing, state
threading, and graceful-degradation logic, not the neural net itself.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator

import numpy as np
import pytest

from jarvis_host.vad import _WINDOW_SAMPLES, SileroVAD, make_silero_vad


class _FakeSession:
    """Stands in for an onnxruntime InferenceSession.

    Records every feed dict and returns ``[probability, new_state]`` where the
    probability is pulled from *probs* (one per inference call). The state is
    incremented each call so we can assert it is threaded back in.
    """

    def __init__(self, probs: list[float]) -> None:
        self.feeds: list[dict[str, np.ndarray]] = []
        self._probs: Iterator[float] = iter(probs)

    def run(self, _outputs: object, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.feeds.append(feeds)
        prob = next(self._probs)
        new_state = feeds["state"] + 1.0
        return [np.array([[prob]], dtype=np.float32), new_state]


def _pcm(n_samples: int, amplitude: int = 16_000) -> bytes:
    return struct.pack(f"<{n_samples}h", *([amplitude] * n_samples))


def _vad_with(session: _FakeSession) -> SileroVAD:
    vad = SileroVAD("/nonexistent/silero_vad.onnx")
    vad._session = session  # inject → load() is skipped
    return vad


# ── windowing / buffering ──────────────────────────────────────────────────────


class TestWindowing:
    def test_1280_chunk_yields_two_windows(self) -> None:
        """A 1280-sample chunk = 2 full 512-windows + 256 buffered remainder."""
        session = _FakeSession([0.2, 0.8])
        vad = _vad_with(session)
        vad.speech_probability(_pcm(1_280))
        assert len(session.feeds) == 2

    def test_remainder_carries_across_chunks(self) -> None:
        """256 leftover + next 1280 = 1536 = 3 windows on the second chunk."""
        session = _FakeSession([0.1, 0.1, 0.1, 0.1, 0.1])
        vad = _vad_with(session)
        vad.speech_probability(_pcm(1_280))  # 2 windows, 256 remainder
        vad.speech_probability(_pcm(1_280))  # 256+1280=1536 → 3 windows
        assert len(session.feeds) == 5

    def test_partial_window_returns_last_prob_without_inference(self) -> None:
        """A sub-window chunk (< 512 samples) runs no inference."""
        session = _FakeSession([])
        vad = _vad_with(session)
        prob = vad.speech_probability(_pcm(256))
        assert session.feeds == []
        assert prob == 0.0

    def test_window_fed_as_float32_512(self) -> None:
        session = _FakeSession([0.5, 0.5])
        vad = _vad_with(session)
        vad.speech_probability(_pcm(1_280))
        window = session.feeds[0]["input"]
        assert window.shape == (1, _WINDOW_SAMPLES)
        assert window.dtype == np.float32
        # int16 16000 normalised by 32768 ≈ 0.488
        assert abs(float(window[0][0]) - (16_000 / 32_768)) < 1e-4


# ── probability aggregation ─────────────────────────────────────────────────────


class TestProbability:
    def test_returns_max_across_windows(self) -> None:
        """Any speech-window marks the whole chunk non-silent → return the max."""
        session = _FakeSession([0.1, 0.95])
        vad = _vad_with(session)
        assert vad.speech_probability(_pcm(1_280)) == pytest.approx(0.95, abs=1e-6)

    def test_empty_chunk_returns_last_prob(self) -> None:
        session = _FakeSession([0.7, 0.7])
        vad = _vad_with(session)
        vad.speech_probability(_pcm(1_280))
        assert vad.speech_probability(b"") == pytest.approx(0.7, abs=1e-6)


# ── state threading ─────────────────────────────────────────────────────────────


class TestState:
    def test_state_is_threaded_between_calls(self) -> None:
        session = _FakeSession([0.5, 0.5, 0.5, 0.5])
        vad = _vad_with(session)
        vad.speech_probability(_pcm(1_280))  # 2 inferences: state 0→1→2
        vad.speech_probability(_pcm(512))  # 1 inference: state 2→3
        # 3rd inference should have seen state filled with 2.0.
        third_state = session.feeds[2]["state"]
        assert float(third_state.flat[0]) == 2.0

    def test_reset_clears_state_and_buffer(self) -> None:
        session = _FakeSession([0.9, 0.9])
        vad = _vad_with(session)
        vad.speech_probability(_pcm(1_280))
        vad.reset()
        assert vad._buffer.shape[0] == 0
        assert float(vad._state.flat[0]) == 0.0
        assert vad.speech_probability(b"") == 0.0


# ── graceful degradation ────────────────────────────────────────────────────────


class TestAvailability:
    def test_is_available_false_when_model_missing(self) -> None:
        assert SileroVAD("/nonexistent/silero_vad.onnx").is_available is False

    def test_make_silero_vad_returns_none_when_unavailable(self) -> None:
        assert make_silero_vad("/nonexistent/silero_vad.onnx") is None

    def test_rejects_non_16k_sample_rate(self) -> None:
        with pytest.raises(ValueError, match="16 kHz"):
            SileroVAD("/x.onnx", sample_rate=8_000)
