"""Silero VAD (onnxruntime) — speech probability per audio chunk.

Replaces the fixed RMS energy threshold for utterance endpointing (Fase C of the
voice-stack plan — see ``docs/research/voice-stack-2026.md``). RMS cuts words on
soft consonants and pauses; Silero VAD is a tiny (~2 MB) recurrent speech
detector that tracks *speech* rather than *loudness*, so it endpoints on real
end-of-turn instead of a fixed silence window.

Silero VAD v5 constraints:
    * 16 kHz mono only, fed in **fixed 512-sample windows** (32 ms).
    * Recurrent: it carries LSTM state across windows, so one utterance is a
      single continuous stream. Call :meth:`reset` between utterances.

The rest of the pipeline speaks 16 kHz int16 mono PCM in 1280-sample (80 ms)
chunks; each chunk is 2.5 Silero windows, so leftover samples are buffered
across calls. Kept dependency-light (onnxruntime only, no torch) to match the
ONNX pattern already used by Kokoro TTS.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

_WINDOW_SAMPLES = 512  # Silero v5 requires exactly 512 samples @ 16 kHz.
_STATE_SHAPE = (2, 1, 128)  # combined LSTM (h, c) state for v5.


class SileroVAD:
    """Stateful wrapper around the Silero VAD v5 ONNX model.

    Args:
        model_path:  Path to ``silero_vad.onnx``.
        sample_rate: Audio sample rate; only 16 kHz is supported.

    Usage:
        vad.reset()                       # start of an utterance
        p = vad.speech_probability(chunk) # per 80 ms PCM chunk → [0.0, 1.0]
    """

    def __init__(self, model_path: str | Path, *, sample_rate: int = 16_000) -> None:
        if sample_rate != 16_000:
            raise ValueError("SileroVAD supports 16 kHz audio only")
        self._model_path = Path(model_path)
        self._sample_rate = sample_rate
        self._session: Any = None
        # ONNX I/O names — stable in v5, but resolved from the model on load().
        self._input_name = "input"
        self._state_name = "state"
        self._sr_name = "sr"
        self._sr_value = np.array(sample_rate, dtype=np.int64)
        self._buffer = np.empty(0, dtype=np.float32)
        self._state = np.zeros(_STATE_SHAPE, dtype=np.float32)
        self._last_prob = 0.0

    @property
    def is_available(self) -> bool:
        """True if onnxruntime is importable and the model file exists."""
        try:
            import onnxruntime  # noqa: F401
        except Exception:
            return False
        return self._model_path.exists()

    def load(self) -> None:
        """Build the onnxruntime session (idempotent). Raises if unavailable."""
        if self._session is not None:
            return
        import onnxruntime as ort

        if not self._model_path.exists():
            raise FileNotFoundError(f"Silero VAD model not found: {self._model_path}")

        opts = ort.SessionOptions()
        # Single-threaded: inference is tiny and we call it on the hot audio path.
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        self._session = ort.InferenceSession(
            str(self._model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        # Resolve input names defensively (names are stable in v5, but detect
        # anyway so a minor model revision doesn't silently break the feeds).
        for meta in self._session.get_inputs():
            low = meta.name.lower()
            if "state" in low:
                self._state_name = meta.name
            elif low == "sr" or "sample" in low:
                self._sr_name = meta.name
            else:
                self._input_name = meta.name
        log.info("Silero VAD loaded (%s)", self._model_path)

    def reset(self) -> None:
        """Clear recurrent state and sample buffer — call between utterances."""
        self._buffer = np.empty(0, dtype=np.float32)
        self._state = np.zeros(_STATE_SHAPE, dtype=np.float32)
        self._last_prob = 0.0

    def speech_probability(self, chunk: bytes) -> float:
        """Return the max speech probability across the windows in *chunk*.

        Buffers samples across calls so partial windows carry over. If the chunk
        does not complete a new window, the previous probability is returned.
        """
        if self._session is None:
            self.load()
        if not chunk:
            return self._last_prob

        samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32_768.0
        self._buffer = np.concatenate((self._buffer, samples))

        probs: list[float] = []
        while self._buffer.shape[0] >= _WINDOW_SAMPLES:
            window = self._buffer[:_WINDOW_SAMPLES]
            self._buffer = self._buffer[_WINDOW_SAMPLES:]
            probs.append(self._infer(window))

        if probs:
            # Any window with speech marks the whole chunk as non-silent — this
            # is what stops the endpointer from cutting inside a word.
            self._last_prob = max(probs)
        return self._last_prob

    def _infer(self, window: np.ndarray) -> float:
        inp = window.reshape(1, _WINDOW_SAMPLES).astype(np.float32)
        outputs = self._session.run(
            None,
            {
                self._input_name: inp,
                self._state_name: self._state,
                self._sr_name: self._sr_value,
            },
        )
        # v5 outputs: [probability (1, 1), new_state (2, 1, 128)].
        self._state = outputs[1]
        return float(np.asarray(outputs[0]).reshape(-1)[0])


def make_silero_vad(model_path: str | Path, *, sample_rate: int = 16_000) -> SileroVAD | None:
    """Build a ready-to-use :class:`SileroVAD`, or ``None`` if unavailable.

    Degrades gracefully: returns ``None`` (caller falls back to RMS endpointing)
    when onnxruntime is missing, the model file is absent, or loading fails.
    """
    vad = SileroVAD(model_path, sample_rate=sample_rate)
    if not vad.is_available:
        log.info(
            "Silero VAD unavailable (onnxruntime or model missing at %s) — using RMS endpointing",
            model_path,
        )
        return None
    try:
        vad.load()
    except Exception:
        log.warning("Silero VAD failed to load — using RMS endpointing", exc_info=True)
        return None
    return vad
