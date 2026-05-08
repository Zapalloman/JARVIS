"""Tests for Phase 2.2 — TTS integration.

All tests mock the piper subprocess so no binary or model download is needed.
"""

from __future__ import annotations

import io
import json
import subprocess
import wave
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from jarvis_core.tts.base import TTSEngine
from jarvis_core.tts.piper import PiperTTSEngine

# ── helpers ───────────────────────────────────────────────────────────────────

_MODELS_DIR = Path("/fake/models/tts")
_SILENCE_PCM = b"\x00" * 4410  # 0.1s of 16-bit mono silence at 22050 Hz


def _make_mock_engine() -> MagicMock:
    engine = MagicMock(spec=PiperTTSEngine)
    engine.synthesize = AsyncMock(return_value=_fake_wav())
    engine.is_available = True
    return engine


def _fake_wav(sample_rate: int = 22050) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(_SILENCE_PCM)
    return buf.getvalue()


def _mock_subprocess_run(pcm: bytes = _SILENCE_PCM) -> MagicMock:
    result = MagicMock()
    result.stdout = pcm
    return MagicMock(return_value=result)


@pytest.fixture
def tts_client(client: TestClient) -> Iterator[TestClient]:
    mock_engine = _make_mock_engine()
    with patch("jarvis_core.tts.api.get_tts_engine", return_value=mock_engine):
        yield client


@pytest.fixture
def engine() -> PiperTTSEngine:
    return PiperTTSEngine(
        models_dir=_MODELS_DIR,
        voice_es="es_ES-davefx-medium",
        voice_en="en_US-lessac-medium",
    )


# ── TTSEngine ABC ─────────────────────────────────────────────────────────────


def test_tts_engine_is_abstract() -> None:
    with pytest.raises(TypeError):
        TTSEngine()  # type: ignore[abstract]


# ── PiperTTSEngine — voice selection ─────────────────────────────────────────


def test_voice_for_spanish(engine: PiperTTSEngine) -> None:
    assert engine._voice_for("es") == "es_ES-davefx-medium"


def test_voice_for_english(engine: PiperTTSEngine) -> None:
    assert engine._voice_for("en") == "en_US-lessac-medium"


def test_voice_for_long_code_es(engine: PiperTTSEngine) -> None:
    assert engine._voice_for("es_ES") == "es_ES-davefx-medium"


def test_voice_for_long_code_en(engine: PiperTTSEngine) -> None:
    assert engine._voice_for("en_US") == "en_US-lessac-medium"


def test_voice_for_unknown_falls_back_to_es(engine: PiperTTSEngine) -> None:
    assert engine._voice_for("fr") == "es_ES-davefx-medium"


def test_resolve_model_path_es(engine: PiperTTSEngine) -> None:
    path = engine._resolve_model_path("es")
    assert path == _MODELS_DIR / "es_ES-davefx-medium.onnx"


def test_resolve_model_path_en(engine: PiperTTSEngine) -> None:
    path = engine._resolve_model_path("en")
    assert path == _MODELS_DIR / "en_US-lessac-medium.onnx"


# ── PiperTTSEngine — sample rate reading ─────────────────────────────────────


def test_read_sample_rate_from_config(engine: PiperTTSEngine, tmp_path: Path) -> None:
    cfg = tmp_path / "voice.onnx.json"
    cfg.write_text(json.dumps({"audio": {"sample_rate": 16000}}))
    assert engine._read_sample_rate(cfg) == 16000


def test_read_sample_rate_default_when_missing(engine: PiperTTSEngine, tmp_path: Path) -> None:
    assert engine._read_sample_rate(tmp_path / "nonexistent.json") == 22050


def test_read_sample_rate_default_on_malformed_json(engine: PiperTTSEngine, tmp_path: Path) -> None:
    cfg = tmp_path / "bad.json"
    cfg.write_text("not json{{{")
    assert engine._read_sample_rate(cfg) == 22050


# ── PiperTTSEngine — WAV wrapping ─────────────────────────────────────────────


def test_build_wav_valid_header(engine: PiperTTSEngine) -> None:
    wav = engine._build_wav(_SILENCE_PCM, 22050)
    buf = io.BytesIO(wav)
    with wave.open(buf) as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 22050


def test_build_wav_custom_sample_rate(engine: PiperTTSEngine) -> None:
    wav = engine._build_wav(_SILENCE_PCM, 16000)
    buf = io.BytesIO(wav)
    with wave.open(buf) as wf:
        assert wf.getframerate() == 16000


# ── PiperTTSEngine — subprocess call ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_synthesize_calls_piper_with_model_path(engine: PiperTTSEngine) -> None:
    mock_run = _mock_subprocess_run()
    with (
        patch("jarvis_core.tts.piper.subprocess.run", mock_run),
        patch("jarvis_core.tts.piper.shutil.which", return_value="/usr/bin/piper"),
    ):
        await engine.synthesize("hola mundo", language="es")

    args = mock_run.call_args[0][0]
    assert args[0] == "/usr/bin/piper"
    assert "--model" in args
    assert "es_ES-davefx-medium.onnx" in args[args.index("--model") + 1]
    assert "--output_raw" in args


@pytest.mark.asyncio
async def test_synthesize_sends_text_to_stdin(engine: PiperTTSEngine) -> None:
    mock_run = _mock_subprocess_run()
    with (
        patch("jarvis_core.tts.piper.subprocess.run", mock_run),
        patch("jarvis_core.tts.piper.shutil.which", return_value="/usr/bin/piper"),
    ):
        await engine.synthesize("hello world", language="en")

    assert mock_run.call_args[1]["input"] == b"hello world"


@pytest.mark.asyncio
async def test_synthesize_returns_wav_bytes(engine: PiperTTSEngine) -> None:
    mock_run = _mock_subprocess_run()
    with (
        patch("jarvis_core.tts.piper.subprocess.run", mock_run),
        patch("jarvis_core.tts.piper.shutil.which", return_value="/usr/bin/piper"),
    ):
        result = await engine.synthesize("hola", language="es")

    assert result[:4] == b"RIFF"


@pytest.mark.asyncio
async def test_synthesize_raises_on_empty_text(engine: PiperTTSEngine) -> None:
    with pytest.raises(ValueError, match="empty"):
        await engine.synthesize("   ")


# ── PiperTTSEngine — availability ────────────────────────────────────────────


def test_is_available_true_when_piper_in_path(engine: PiperTTSEngine) -> None:
    with patch("jarvis_core.tts.piper.shutil.which", return_value="/usr/bin/piper"):
        assert engine.is_available is True


def test_is_available_false_when_piper_missing(engine: PiperTTSEngine) -> None:
    with patch("jarvis_core.tts.piper.shutil.which", return_value=None):
        assert engine.is_available is False


# ── REST endpoint — POST /v1/tts/synthesize ───────────────────────────────────


def test_synthesize_endpoint_returns_wav(tts_client: TestClient) -> None:
    resp = tts_client.post("/v1/tts/synthesize", json={"text": "hola mundo"})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "audio/wav"
    assert resp.content[:4] == b"RIFF"


def test_synthesize_endpoint_with_language(tts_client: TestClient) -> None:
    resp = tts_client.post("/v1/tts/synthesize", json={"text": "hello", "language": "en"})
    assert resp.status_code == 200


def test_synthesize_endpoint_empty_text_returns_400(tts_client: TestClient) -> None:
    resp = tts_client.post("/v1/tts/synthesize", json={"text": "   "})
    assert resp.status_code == 400


def test_synthesize_endpoint_unavailable_engine_returns_503(client: TestClient) -> None:
    unavailable = MagicMock(spec=PiperTTSEngine)
    unavailable.is_available = False
    with patch("jarvis_core.tts.api.get_tts_engine", return_value=unavailable):
        resp = client.post("/v1/tts/synthesize", json={"text": "hola"})
    assert resp.status_code == 503


def test_synthesize_endpoint_subprocess_error_returns_500(client: TestClient) -> None:
    failing_engine = MagicMock(spec=PiperTTSEngine)
    failing_engine.is_available = True
    failing_engine.synthesize = AsyncMock(side_effect=subprocess.CalledProcessError(1, "piper"))
    with patch("jarvis_core.tts.api.get_tts_engine", return_value=failing_engine):
        resp = client.post("/v1/tts/synthesize", json={"text": "hola"})
    assert resp.status_code == 500
