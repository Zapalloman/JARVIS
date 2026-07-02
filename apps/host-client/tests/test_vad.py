"""Tests for the Silero VAD wrapper (fake onnxruntime session — no model file)."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from jarvis_host.vad import SileroVAD


def _chunk(n: int, value: int = 1_000) -> bytes:
    return struct.pack(f"<{n}h", *([value] * n))


class _FakeSession:
    """Stands in for the ONNX InferenceSession; records every input fed."""

    def __init__(self, probs: list[float] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._probs = probs or []

    def run(self, _outputs: None, inputs: dict[str, Any]) -> tuple[Any, Any]:
        self.calls.append(inputs)
        prob = self._probs.pop(0) if self._probs else 0.0
        state = np.ones((2, 1, 128), dtype=np.float32) * len(self.calls)
        return np.array([[prob]], dtype=np.float32), state


def _make_vad(probs: list[float] | None = None) -> tuple[SileroVAD, _FakeSession]:
    vad = SileroVAD(Path("/nonexistent/silero_vad.onnx"))
    fake = _FakeSession(probs)
    vad._session = fake  # pre-seeded so load() is a no-op
    return vad, fake


class TestBuffering:
    def test_1280_chunk_runs_two_windows_and_keeps_remainder(self) -> None:
        vad, fake = _make_vad()
        vad.probability(_chunk(1_280))
        assert len(fake.calls) == 2
        assert len(vad._pending) == 256  # 1280 - 2*512

    def test_second_chunk_flushes_remainder_into_three_windows(self) -> None:
        vad, fake = _make_vad()
        vad.probability(_chunk(1_280))
        vad.probability(_chunk(1_280))
        assert len(fake.calls) == 5  # 256 + 1280 = 1536 → 3 more windows
        assert len(vad._pending) == 0

    def test_window_input_is_context_plus_512(self) -> None:
        vad, fake = _make_vad()
        vad.probability(_chunk(1_280))
        assert fake.calls[0]["input"].shape == (1, 576)  # 64 context + 512

    def test_context_carries_last_64_samples_between_windows(self) -> None:
        vad, fake = _make_vad()
        vad.probability(_chunk(1_280))
        first_window = fake.calls[0]["input"][:, 64:]
        second_context = fake.calls[1]["input"][:, :64]
        np.testing.assert_array_equal(second_context, first_window[:, -64:])

    def test_state_is_carried_between_windows(self) -> None:
        vad, fake = _make_vad()
        vad.probability(_chunk(1_280))
        # Second window must receive the state returned by the first run.
        np.testing.assert_array_equal(
            fake.calls[1]["state"], np.ones((2, 1, 128), dtype=np.float32)
        )


class TestProbability:
    def test_returns_max_prob_across_windows_in_chunk(self) -> None:
        vad, _ = _make_vad(probs=[0.2, 0.9])
        assert vad.probability(_chunk(1_280)) == pytest.approx(0.9)

    def test_small_chunk_returns_previous_prob_without_running(self) -> None:
        vad, fake = _make_vad(probs=[0.2, 0.7])
        vad.probability(_chunk(1_280))
        calls_before = len(fake.calls)
        assert vad.probability(_chunk(100)) == pytest.approx(0.7)  # no full window yet
        assert len(fake.calls) == calls_before


class TestReset:
    def test_reset_clears_state_context_pending_and_prob(self) -> None:
        vad, _ = _make_vad(probs=[0.8, 0.8])
        vad.probability(_chunk(1_280))
        vad.reset()
        assert len(vad._pending) == 0
        assert vad._last_prob == 0.0
        assert not vad._state.any()
        assert not vad._context.any()


class TestAvailability:
    def test_unavailable_when_model_file_missing(self) -> None:
        assert not SileroVAD(Path("/nonexistent/silero_vad.onnx")).is_available
