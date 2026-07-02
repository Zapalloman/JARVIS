"""Silero VAD — speech-probability endpointing via onnxruntime.

Replaces the fixed RMS threshold for end-of-utterance detection (KI-34 Fase C):
RMS confuses soft speech with silence (cutting words) and background noise with
speech (never ending the turn). Silero v5 outputs a per-window speech
probability that is robust to both.

The model processes exactly 512-sample windows at 16 kHz and carries recurrent
state plus a 64-sample audio context between windows. Capture chunks are
1280 samples (80 ms), so this wrapper buffers samples internally and feeds the
model as many full windows as available per chunk.

Model file (~2.3 MB, gitignored under ``data/``):
https://github.com/snakers4/silero-vad/raw/v5.1.2/src/silero_vad/data/silero_vad.onnx
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

_SAMPLE_RATE = 16_000
_WINDOW_SAMPLES = 512  # Silero v5 requirement at 16 kHz
_CONTEXT_SAMPLES = 64  # trailing samples of the previous window, prepended


class SileroVAD:
    """Streaming speech-probability detector around the Silero v5 ONNX model.

    Feed int16 mono 16 kHz PCM chunks of any size to :meth:`probability`; it
    returns the speech probability observed in that chunk. Call :meth:`reset`
    at the start of each utterance so state from the previous turn doesn't
    leak in.

    The onnxruntime session is lazy-loaded on first use; call :meth:`load`
    (e.g. via ``asyncio.to_thread``) to pay that cost off the hot path.
    """

    def __init__(self, model_path: Path) -> None:
        self._model_path = model_path
        self._session: Any = None
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, _CONTEXT_SAMPLES), dtype=np.float32)
        self._pending = np.empty(0, dtype=np.float32)
        self._last_prob = 0.0

    @property
    def is_available(self) -> bool:
        """True if the model file exists and onnxruntime is importable."""
        if not self._model_path.is_file():
            return False
        try:
            import onnxruntime  # noqa: F401
        except ImportError:
            return False
        return True

    def load(self) -> None:
        """Build the onnxruntime session (idempotent, ~50-100 ms)."""
        if self._session is not None:
            return
        import onnxruntime as ort

        opts = ort.SessionOptions()
        # Single-threaded: windows are tiny (512 samples) and inference runs
        # inline on the asyncio thread — thread pools only add overhead.
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        self._session = ort.InferenceSession(
            str(self._model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        log.info("Silero VAD loaded (%s)", self._model_path.name)

    def reset(self) -> None:
        """Clear recurrent state, context, and buffered samples."""
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, _CONTEXT_SAMPLES), dtype=np.float32)
        self._pending = np.empty(0, dtype=np.float32)
        self._last_prob = 0.0

    def probability(self, chunk: bytes) -> float:
        """Speech probability [0, 1] for *chunk* (int16 mono 16 kHz PCM).

        Returns the max probability across the full 512-sample windows the
        chunk completes; if the chunk is too small to complete a window, the
        previous window's probability is returned.
        """
        self.load()

        samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32_768.0
        self._pending = np.concatenate([self._pending, samples])

        probs: list[float] = []
        while len(self._pending) >= _WINDOW_SAMPLES:
            window = self._pending[:_WINDOW_SAMPLES].reshape(1, -1)
            self._pending = self._pending[_WINDOW_SAMPLES:]
            probs.append(self._run_window(window))

        if probs:
            self._last_prob = max(probs)
        return self._last_prob

    def _run_window(self, window: np.ndarray) -> float:
        """Run one 512-sample window through the model, carrying state."""
        x = np.concatenate([self._context, window], axis=1)
        out, self._state = self._session.run(
            None,
            {
                "input": x.astype(np.float32),
                "state": self._state,
                "sr": np.array(_SAMPLE_RATE, dtype=np.int64),
            },
        )
        self._context = window[:, -_CONTEXT_SAMPLES:]
        return float(out[0][0])
