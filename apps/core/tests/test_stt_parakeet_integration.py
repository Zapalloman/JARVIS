"""Hub-only integration test for Parakeet-TDT against the REAL sherpa-onnx model.

The unit tests (``test_stt_parakeet.py``) fake the recognizer, so they can't
confirm the assumed sherpa-onnx interface (``OfflineRecognizer.from_transducer``
with ``model_type="nemo_transducer"``, stream decode, ``result.text``). This
test loads the actual model and transcribes one of the ``test_wavs`` bundled in
the model tarball — it is the gate that de-risks that interface.

It **skips automatically** when the model or sherpa-onnx is absent (e.g. the
notebook), and runs for real on the Hub once the model is downloaded to
``data/stt_models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8`` (see
``.env.example``). To run it:

    cd apps/core && uv run pytest tests/test_stt_parakeet_integration.py -v
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from jarvis_core.stt.parakeet import make_parakeet_stt


def _model_dir() -> Path | None:
    """Resolve the Parakeet model dir (env override or repo default)."""
    env = os.environ.get("JARVIS_PARAKEET_MODEL_DIR")
    if env:
        p = Path(env)
        return p if p.is_dir() else None
    # apps/core/tests/<file> → repo root is parents[3].
    repo_root = Path(__file__).resolve().parents[3]
    p = repo_root / "data" / "stt_models" / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
    return p if p.is_dir() else None


def _sherpa_available() -> bool:
    try:
        import sherpa_onnx  # noqa: F401
    except Exception:
        return False
    return True


_MODEL_DIR = _model_dir()

pytestmark = pytest.mark.skipif(
    _MODEL_DIR is None or not _sherpa_available(),
    reason="Parakeet model or sherpa-onnx not present — Hub-only integration test",
)


def test_real_model_loads() -> None:
    assert _MODEL_DIR is not None
    engine = make_parakeet_stt(_MODEL_DIR)
    assert engine is not None, "make_parakeet_stt returned None despite model + sherpa present"
    engine.load()  # must build the recognizer without raising


@pytest.mark.asyncio
async def test_real_model_transcribes_bundled_wav() -> None:
    assert _MODEL_DIR is not None
    wavs = sorted((_MODEL_DIR / "test_wavs").glob("*.wav"))
    if not wavs:
        pytest.skip("model tarball has no test_wavs/ — download the full archive")

    engine = make_parakeet_stt(_MODEL_DIR)
    assert engine is not None
    result = await engine.transcribe(wavs[0].read_bytes(), language=None)

    assert result.text, "real model returned an empty transcription for bundled speech"
    assert result.duration > 0.0
    assert result.segments[0].end == pytest.approx(result.duration)
