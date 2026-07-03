"""Tests for the vendored numpy Whisper log-mel feature extractor.

Pure numpy — no onnxruntime or the real model needed, so these run anywhere
(incl. the notebook). They pin the output *shape* and *range* the Smart Turn v3
ONNX model expects; the exact numerical fidelity vs transformers is validated on
the Hub against the real model.
"""

from __future__ import annotations

import numpy as np
import pytest

from jarvis_host._whisper_features import (
    _CHUNK_SAMPLES,
    _N_MELS,
    compute_whisper_log_mel_features,
)


def _tone(n_samples: int, freq: float = 220.0, rate: int = 16_000) -> np.ndarray:
    t = np.arange(n_samples, dtype=np.float32) / rate
    return 0.5 * np.sin(2.0 * np.pi * freq * t).astype(np.float32)


class TestShape:
    def test_exact_8s_gives_80x800(self) -> None:
        feats = compute_whisper_log_mel_features(_tone(_CHUNK_SAMPLES))
        assert feats.shape == (_N_MELS, 800)
        assert feats.dtype == np.float32

    def test_short_audio_is_padded_to_80x800(self) -> None:
        feats = compute_whisper_log_mel_features(_tone(16_000))  # 1 s
        assert feats.shape == (_N_MELS, 800)

    def test_long_audio_is_truncated_to_80x800(self) -> None:
        feats = compute_whisper_log_mel_features(_tone(_CHUNK_SAMPLES * 2))  # 16 s
        assert feats.shape == (_N_MELS, 800)


class TestRange:
    def test_values_roughly_normalized(self) -> None:
        feats = compute_whisper_log_mel_features(_tone(_CHUNK_SAMPLES))
        assert np.isfinite(feats).all()
        # Whisper log-mel normalizes into a small band around zero. A pure tone
        # concentrates energy in one mel bin so the peak runs a bit above 1;
        # the point of the bound is to catch a missing log/normalize step (which
        # would blow the scale into the hundreds), not to pin exact values.
        assert feats.min() >= -2.0
        assert feats.max() <= 2.5

    def test_silence_is_finite_and_constant(self) -> None:
        feats = compute_whisper_log_mel_features(np.zeros(_CHUNK_SAMPLES, dtype=np.float32))
        assert np.isfinite(feats).all()
        # Pure silence collapses to a single floor value across the whole frame.
        assert feats.max() - feats.min() == pytest.approx(0.0, abs=1e-5)


class TestDeterminism:
    def test_same_input_same_output(self) -> None:
        audio = _tone(_CHUNK_SAMPLES)
        a = compute_whisper_log_mel_features(audio)
        b = compute_whisper_log_mel_features(audio)
        assert np.array_equal(a, b)

    def test_do_normalize_changes_output(self) -> None:
        audio = _tone(_CHUNK_SAMPLES) + 0.3  # DC offset that normalization removes
        norm = compute_whisper_log_mel_features(audio, do_normalize=True)
        raw = compute_whisper_log_mel_features(audio, do_normalize=False)
        assert not np.allclose(norm, raw)


class TestValidation:
    def test_rejects_2d_input(self) -> None:
        with pytest.raises(ValueError, match="1-D audio"):
            compute_whisper_log_mel_features(np.zeros((2, 16_000), dtype=np.float32))
