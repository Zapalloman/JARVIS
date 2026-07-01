"""Smart Turn v3 (onnxruntime) — semantic end-of-turn detection from audio.

Paso 2 of Fase C (turn-taking) in ``docs/research/voice-stack-2026.md``. Silero
VAD (``vad.py``, paso 1) endpoints on *acoustic* silence: it can't tell a
finished sentence from a mid-thought pause, so it either cuts pensive pauses or
waits a fixed silence window on every turn. Smart Turn v3 is a *semantic* VAD —
a Whisper-tiny encoder (8 M params, int8) that reads the utterance audio and
predicts whether the speaker has actually finished. Layered on top of Silero it
lets the loop end early when the turn is clearly complete and hold longer
through hesitation pauses.

Design mirrors ``vad.py``: dependency-light (onnxruntime + numpy, no torch /
transformers — the Whisper log-mel is vendored in ``_whisper_features.py``),
with graceful degradation to the silence-window endpointer when the model or
onnxruntime is missing. Unlike Silero, v3 is **stateless** (it re-reads the
whole 8 s window each call), so there is no per-utterance ``reset``.

Model: ``pipecat-ai/smart-turn-v3`` (``smart-turn-v3.*-cpu.onnx``, ~8.7 MB).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

from ._whisper_features import _CHUNK_SAMPLES, compute_whisper_log_mel_features

log = logging.getLogger(__name__)


class SmartTurnV3:
    """Stateless wrapper around the Smart Turn v3 ONNX model.

    Args:
        model_path:  Path to the ``smart-turn-v3*.onnx`` file.
        sample_rate: Audio sample rate; only 16 kHz is supported.

    Usage:
        p = turn.completion_probability(pcm)  # raw int16 PCM → [0.0, 1.0]
        # p >= threshold  ⇒ the speaker has finished their turn.
    """

    def __init__(self, model_path: str | Path, *, sample_rate: int = 16_000) -> None:
        if sample_rate != 16_000:
            raise ValueError("SmartTurnV3 supports 16 kHz audio only")
        self._model_path = Path(model_path)
        self._sample_rate = sample_rate
        self._session: Any = None
        # ONNX input name — stable ("input_features") but resolved on load().
        self._input_name = "input_features"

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
            raise FileNotFoundError(f"Smart Turn v3 model not found: {self._model_path}")

        opts = ort.SessionOptions()
        # Single-threaded: inference is tiny (~12 ms) and runs on the audio path.
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        self._session = ort.InferenceSession(
            str(self._model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        # Resolve the input name defensively (stable, but detect anyway so a
        # minor model revision doesn't silently break the feed).
        inputs = self._session.get_inputs()
        if inputs:
            self._input_name = inputs[0].name
        log.info("Smart Turn v3 loaded (%s)", self._model_path)

    def completion_probability(self, pcm: bytes) -> float:
        """Return P(turn complete) in [0, 1] for the utterance so far.

        *pcm* is raw 16 kHz mono int16 PCM (no WAV header). Only the last 8 s
        are used (front-padded with zeros if shorter) — matching how the model
        was trained (``smart-turn-v3`` keeps the trailing 8 s of context).
        """
        if self._session is None:
            self.load()

        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32_768.0
        if samples.size >= _CHUNK_SAMPLES:
            samples = samples[-_CHUNK_SAMPLES:]
        else:
            samples = np.pad(samples, (_CHUNK_SAMPLES - samples.size, 0), mode="constant")

        log_mel = compute_whisper_log_mel_features(samples, do_normalize=True)
        input_features = np.expand_dims(log_mel, axis=0).astype(np.float32)
        outputs = self._session.run(None, {self._input_name: input_features})
        # Single sigmoid output; read defensively regardless of exact shape.
        return float(np.asarray(outputs[0]).reshape(-1)[0])


def make_smart_turn(model_path: str | Path, *, sample_rate: int = 16_000) -> SmartTurnV3 | None:
    """Build a ready-to-use :class:`SmartTurnV3`, or ``None`` if unavailable.

    Degrades gracefully: returns ``None`` (caller falls back to the
    silence-window endpointer) when onnxruntime is missing, the model file is
    absent, or loading fails.
    """
    turn = SmartTurnV3(model_path, sample_rate=sample_rate)
    if not turn.is_available:
        log.info(
            "Smart Turn v3 unavailable (onnxruntime or model missing at %s) — "
            "using silence-window endpointing",
            model_path,
        )
        return None
    try:
        turn.load()
    except Exception:
        log.warning(
            "Smart Turn v3 failed to load — using silence-window endpointing", exc_info=True
        )
        return None
    return turn
