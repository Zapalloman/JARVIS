"""openWakeWord detector implementation."""

from __future__ import annotations

import logging
from typing import Any

from .base import WakeWordDetector

log = logging.getLogger(__name__)

_CHUNK_SAMPLES = 1280  # 80 ms at 16 kHz — native openWakeWord frame size


class OpenWakeWordDetector(WakeWordDetector):
    """Wake-word detector backed by openWakeWord (CPU, ONNX or TFLite).

    The model is lazy-loaded on the first call to ``process_chunk`` so
    startup cost is zero. After the wake word fires, call ``reset()`` to
    clear the score history before the next utterance.

    Default model: ``"hey_jarvis_v0.1"`` (bundled with the package).
    Custom models: pass the path to a ``.onnx`` or ``.tflite`` file.
    """

    def __init__(
        self,
        model_name: str = "hey_jarvis_v0.1",
        threshold: float = 0.5,
        inference_framework: str = "onnx",
    ) -> None:
        self._model_name = model_name
        self._threshold = threshold
        self._inference_framework = inference_framework
        self._model: Any = None

    # ── internal ──────────────────────────────────────────────────────────────

    def _get_model(self) -> Any:
        if self._model is None:
            import openwakeword  # noqa: F401
            from openwakeword.model import Model

            log.info(
                "Loading openWakeWord model '%s' (%s)",
                self._model_name,
                self._inference_framework,
            )
            # v0.4+ renamed `wakeword_models` → `wakeword_model_paths`.
            try:
                self._model = Model(
                    wakeword_model_paths=[self._model_name],
                    inference_framework=self._inference_framework,
                )
            except TypeError:
                self._model = Model(
                    wakeword_models=[self._model_name],
                    inference_framework=self._inference_framework,
                )
        return self._model

    # ── WakeWordDetector interface ────────────────────────────────────────────

    def process_chunk(self, audio_chunk: bytes) -> bool:
        """Process one PCM chunk. Returns True if wake word detected."""
        import numpy as np

        model = self._get_model()
        audio_array = np.frombuffer(audio_chunk, dtype=np.int16)
        predictions: dict[str, float] = model.predict(audio_array)
        detected = any(score >= self._threshold for score in predictions.values())
        if detected:
            log.debug(
                "Wake word detected: %s",
                {k: f"{v:.3f}" for k, v in predictions.items()},
            )
        return detected

    def reset(self) -> None:
        """Reset score history so the detector does not re-fire immediately."""
        if self._model is not None:
            # openWakeWord stores a prediction buffer per model; clear it.
            for buf in self._model.prediction_buffer.values():
                buf.clear()

    @property
    def is_available(self) -> bool:
        try:
            import openwakeword  # noqa: F401

            return True
        except ImportError:
            return False
