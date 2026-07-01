"""Hub-only integration test for Smart Turn v3 against the REAL ONNX model.

The unit tests (``test_turn_detector.py``, ``test_whisper_features.py``) fake the
onnxruntime session, so they can't confirm the assumed ONNX interface (input
name ``input_features`` of shape ``(1, 80, 800)``, single sigmoid output). This
test loads the actual model and runs inference — it is the gate that de-risks
that interface.

It **skips automatically** when the model or onnxruntime is absent (e.g. the
notebook), and runs for real on the Hub once the model is downloaded to
``data/turn_models/smart-turn-v3.onnx`` (see ``.env.example``). To run it:

    cd apps/host-client && uv run pytest tests/test_turn_detector_integration.py -v
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

import pytest

from jarvis_host._whisper_features import _CHUNK_SAMPLES
from jarvis_host.turn_detector import make_smart_turn


def _model_path() -> Path | None:
    """Resolve the Smart Turn model path (env override or repo default)."""
    env = os.environ.get("JARVIS_TURN_MODEL_PATH")
    if env:
        p = Path(env)
        return p if p.exists() else None
    # apps/host-client/tests/<file> → repo root is parents[3].
    repo_root = Path(__file__).resolve().parents[3]
    p = repo_root / "data" / "turn_models" / "smart-turn-v3.onnx"
    return p if p.exists() else None


def _onnxruntime_available() -> bool:
    try:
        import onnxruntime  # noqa: F401
    except Exception:
        return False
    return True


_MODEL = _model_path()

pytestmark = pytest.mark.skipif(
    _MODEL is None or not _onnxruntime_available(),
    reason="Smart Turn v3 model or onnxruntime not present — Hub-only integration test",
)


def _pcm(n_samples: int, amplitude: int = 6_000) -> bytes:
    return struct.pack(f"<{n_samples}h", *([amplitude] * n_samples))


def test_real_model_loads_and_resolves_input_name() -> None:
    assert _MODEL is not None
    turn = make_smart_turn(_MODEL)
    assert turn is not None, "make_smart_turn returned None despite model + onnxruntime present"
    # load() ran inside make_smart_turn; the input name must have resolved.
    assert isinstance(turn._input_name, str)
    assert turn._input_name


def test_real_model_infers_probability_in_range() -> None:
    assert _MODEL is not None
    turn = make_smart_turn(_MODEL)
    assert turn is not None
    prob = turn.completion_probability(_pcm(_CHUNK_SAMPLES))  # full 8 s window
    assert isinstance(prob, float)
    assert 0.0 <= prob <= 1.0


def test_real_model_handles_short_and_long_inputs() -> None:
    assert _MODEL is not None
    turn = make_smart_turn(_MODEL)
    assert turn is not None
    for n_samples in (4_000, _CHUNK_SAMPLES, _CHUNK_SAMPLES * 3):  # 0.25 s, 8 s, 24 s
        prob = turn.completion_probability(_pcm(n_samples))
        assert 0.0 <= prob <= 1.0
