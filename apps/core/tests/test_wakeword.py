"""Tests for Phase 2.3 — Wake word detection.

All tests mock openwakeword so no binary or model download is required.
Audio format: 16-bit signed mono PCM at 16 kHz (1280 samples = 80 ms chunks).
"""

from __future__ import annotations

import sys
from collections import deque
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from jarvis_core.wakeword.base import WakeWordDetector
from jarvis_core.wakeword.openwakeword import OpenWakeWordDetector

# ── helpers ───────────────────────────────────────────────────────────────────

_CHUNK_BYTES = np.zeros(1280, dtype=np.int16).tobytes()  # 80 ms silence


def _make_oww_module(predictions: dict[str, float] | None = None) -> MagicMock:
    """Build a mock openwakeword module."""
    if predictions is None:
        predictions = {"hey_jarvis_v0.1": 0.0}

    mock_model = MagicMock()
    mock_model.predict.return_value = predictions
    # prediction_buffer mirrors oww's internal deque-per-model structure
    mock_model.prediction_buffer = {k: deque() for k in predictions}

    mock_module = MagicMock()
    mock_module_model = MagicMock()
    mock_module_model.Model.return_value = mock_model
    mock_module.model = mock_module_model

    return mock_module, mock_model  # type: ignore[return-value]


def _patch_oww(predictions: dict[str, float] | None = None) -> tuple[MagicMock, MagicMock]:
    mock_module, mock_model = _make_oww_module(predictions)
    patches = {
        "openwakeword": mock_module,
        "openwakeword.model": mock_module.model,
    }
    return patches, mock_model  # type: ignore[return-value]


@pytest.fixture
def detector() -> OpenWakeWordDetector:
    return OpenWakeWordDetector(
        model_name="hey_jarvis_v0.1",
        threshold=0.5,
        inference_framework="onnx",
    )


# ── WakeWordDetector ABC ──────────────────────────────────────────────────────


def test_wakeword_detector_is_abstract() -> None:
    with pytest.raises(TypeError):
        WakeWordDetector()  # type: ignore[abstract]


# ── OpenWakeWordDetector — construction ───────────────────────────────────────


def test_model_not_loaded_at_construction(detector: OpenWakeWordDetector) -> None:
    assert detector._model is None


def test_default_parameters() -> None:
    d = OpenWakeWordDetector()
    assert d._model_name == "hey_jarvis_v0.1"
    assert d._threshold == 0.5
    assert d._inference_framework == "onnx"


# ── OpenWakeWordDetector — process_chunk ─────────────────────────────────────


def test_process_chunk_returns_false_below_threshold(detector: OpenWakeWordDetector) -> None:
    patches, _ = _patch_oww({"hey_jarvis_v0.1": 0.3})
    with patch.dict(sys.modules, patches):
        result = detector.process_chunk(_CHUNK_BYTES)
    assert result is False


def test_process_chunk_returns_true_at_threshold(detector: OpenWakeWordDetector) -> None:
    patches, _ = _patch_oww({"hey_jarvis_v0.1": 0.5})
    with patch.dict(sys.modules, patches):
        result = detector.process_chunk(_CHUNK_BYTES)
    assert result is True


def test_process_chunk_returns_true_above_threshold(detector: OpenWakeWordDetector) -> None:
    patches, _ = _patch_oww({"hey_jarvis_v0.1": 0.99})
    with patch.dict(sys.modules, patches):
        result = detector.process_chunk(_CHUNK_BYTES)
    assert result is True


def test_process_chunk_passes_int16_array_to_model(detector: OpenWakeWordDetector) -> None:
    patches, mock_model = _patch_oww()
    with patch.dict(sys.modules, patches):
        detector.process_chunk(_CHUNK_BYTES)

    call_array = mock_model.predict.call_args[0][0]
    assert call_array.dtype == np.int16
    assert len(call_array) == 1280


def test_process_chunk_multiple_models_any_fires(detector: OpenWakeWordDetector) -> None:
    """If any model prediction is above threshold, True is returned."""
    patches, _ = _patch_oww({"model_a": 0.1, "model_b": 0.8})
    with patch.dict(sys.modules, patches):
        result = detector.process_chunk(_CHUNK_BYTES)
    assert result is True


def test_process_chunk_multiple_models_none_fires(detector: OpenWakeWordDetector) -> None:
    patches, _ = _patch_oww({"model_a": 0.1, "model_b": 0.2})
    with patch.dict(sys.modules, patches):
        result = detector.process_chunk(_CHUNK_BYTES)
    assert result is False


def test_model_lazy_loaded_on_first_chunk(detector: OpenWakeWordDetector) -> None:
    patches, _mock_model = _patch_oww()
    assert detector._model is None
    with patch.dict(sys.modules, patches):
        detector.process_chunk(_CHUNK_BYTES)
    assert detector._model is not None


# ── OpenWakeWordDetector — reset ─────────────────────────────────────────────


def test_reset_clears_prediction_buffers(detector: OpenWakeWordDetector) -> None:
    buf: deque[float] = deque([0.9, 0.8, 0.7])
    patches, mock_model = _patch_oww({"hey_jarvis_v0.1": 0.0})
    mock_model.prediction_buffer = {"hey_jarvis_v0.1": buf}

    with patch.dict(sys.modules, patches):
        detector.process_chunk(_CHUNK_BYTES)  # triggers lazy load
        detector.reset()

    assert len(buf) == 0


def test_reset_before_model_load_is_noop(detector: OpenWakeWordDetector) -> None:
    detector.reset()  # model is None — should not raise


# ── OpenWakeWordDetector — is_available ──────────────────────────────────────


def test_is_available_true_when_installed(detector: OpenWakeWordDetector) -> None:
    with patch.dict(sys.modules, {"openwakeword": MagicMock()}):
        assert detector.is_available is True


def test_is_available_false_when_not_installed(detector: OpenWakeWordDetector) -> None:
    saved = sys.modules.pop("openwakeword", None)
    try:
        with patch.dict(sys.modules, {"openwakeword": None}):
            assert detector.is_available is False
    finally:
        if saved is not None:
            sys.modules["openwakeword"] = saved
