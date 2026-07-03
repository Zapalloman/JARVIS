"""Smart Turn v3 — semantic end-of-turn detection via onnxruntime (KI-34 Fase C.2).

Silero VAD (``vad.py``) knows *whether* someone is speaking; it cannot tell a
thinking pause ("quiero que… ehm") from an actual end of turn, so the loop
still waits a fixed ``silence_seconds`` before closing every utterance. Smart
Turn v3 (pipecat-ai, BSD-2) analyses the waveform itself — prosody, not
transcript — and predicts whether the speaker is done, letting the loop close
most turns after a much shorter pause and keep the fixed wait only as
fallback.

Model: Whisper-tiny encoder + linear head, int8 ONNX ~8 MB, ~10-20 ms per
inference on CPU. Input is the last 8 s of the utterance as Whisper log-mel
features (computed by the vendored ``_whisper_features`` module — no
``transformers`` dependency). Output is a logit; sigmoid > threshold means
"turn complete".

Model file (gitignored under ``data/``):
https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/main/smart-turn-v3.2-cpu.onnx
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

from ._whisper_features import compute_whisper_log_mel_features

log = logging.getLogger(__name__)

_SAMPLE_RATE = 16_000
_MAX_SAMPLES = 8 * _SAMPLE_RATE  # model window: 8 s


class SmartTurnDetector:
    """Predicts end-of-turn probability from raw utterance audio.

    Feed :meth:`probability` the full utterance so far (int16 mono 16 kHz
    PCM); it returns P(turn complete). Stateless between calls — safe to
    invoke on every pause without resets.

    The onnxruntime session is lazy-loaded on first use; call :meth:`load`
    (e.g. via ``asyncio.to_thread``) to pay that cost off the hot path.
    """

    def __init__(self, model_path: Path) -> None:
        self._model_path = model_path
        self._session: Any = None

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
        """Build the onnxruntime session (idempotent)."""
        if self._session is not None:
            return
        import onnxruntime as ort

        opts = ort.SessionOptions()
        # Inference runs inline on the asyncio thread once per pause; the
        # graph is tiny, so thread pools only add overhead.
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self._session = ort.InferenceSession(
            str(self._model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        log.info("Smart Turn detector loaded (%s)", self._model_path.name)

    def probability(self, pcm: bytes) -> float:
        """P(turn complete) in [0, 1] for *pcm* (int16 mono 16 kHz).

        Uses the last 8 s of audio; shorter utterances are zero-padded at the
        beginning, per the model contract (the decisive prosody lives at the
        end of the window).
        """
        self.load()

        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32_768.0
        if len(samples) > _MAX_SAMPLES:
            samples = samples[-_MAX_SAMPLES:]
        elif len(samples) < _MAX_SAMPLES:
            samples = np.pad(samples, (_MAX_SAMPLES - len(samples), 0))

        features = compute_whisper_log_mel_features(samples)
        outputs = self._session.run(None, {"input_features": features[np.newaxis, ...]})[0]
        # The output tensor is named "logits" but the graph already applies
        # the sigmoid — it IS the probability (verified against pipecat's
        # reference implementation; adding sigmoid on top compresses the
        # range to ~[0.5, 0.73] and every pause reads as "turn complete").
        return float(outputs[0][0])
