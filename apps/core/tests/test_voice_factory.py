"""Tests for the shared STT/TTS engine factories and audio ingestion helpers."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from jarvis_core.config import Settings
from jarvis_core.stt.audio import TranscodeError, ensure_wav
from jarvis_core.stt.factory import make_stt_engine
from jarvis_core.tts.factory import make_tts_engine

# ── helpers ───────────────────────────────────────────────────────────────────


def _settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    """Build Settings isolated from the developer's real .env."""
    for var in (
        "JARVIS_STT_BACKEND",
        "GROQ_API_KEY",
        "JARVIS_TTS_MODELS_DIR",
        "JARVIS_DATA_DIR",
    ):
        monkeypatch.delenv(var, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


class _FakeEngine:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


# ── STT factory ───────────────────────────────────────────────────────────────


def test_stt_factory_prefers_parakeet(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _settings(monkeypatch, JARVIS_STT_BACKEND="parakeet")
    parakeet = MagicMock(name="parakeet-engine")
    monkeypatch.setattr("jarvis_core.stt.parakeet.make_parakeet_stt", lambda *a, **k: parakeet)
    assert make_stt_engine(cfg) is parakeet


def test_stt_factory_falls_back_to_groq(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _settings(monkeypatch, JARVIS_STT_BACKEND="parakeet", GROQ_API_KEY="gsk-test")
    monkeypatch.setattr("jarvis_core.stt.parakeet.make_parakeet_stt", lambda *a, **k: None)
    monkeypatch.setattr("jarvis_core.stt.groq_engine.GroqSTTEngine", _FakeEngine)
    engine = make_stt_engine(cfg)
    assert isinstance(engine, _FakeEngine)
    assert engine.kwargs["api_key"] == "gsk-test"


def test_stt_factory_last_resort_whisper(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _settings(monkeypatch, JARVIS_STT_BACKEND="parakeet")
    monkeypatch.setattr("jarvis_core.stt.parakeet.make_parakeet_stt", lambda *a, **k: None)
    monkeypatch.setattr("jarvis_core.stt.whisper.WhisperSTTEngine", _FakeEngine)
    engine = make_stt_engine(cfg)
    assert isinstance(engine, _FakeEngine)
    assert engine.kwargs["model_size"] == cfg.stt_model_size


def test_stt_factory_explicit_whisper_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _settings(monkeypatch, JARVIS_STT_BACKEND="whisper", GROQ_API_KEY="gsk-test")
    monkeypatch.setattr("jarvis_core.stt.whisper.WhisperSTTEngine", _FakeEngine)
    engine = make_stt_engine(cfg)
    assert isinstance(engine, _FakeEngine)


# ── TTS factory ───────────────────────────────────────────────────────────────


class _FakeTTS(_FakeEngine):
    is_available = True


class _UnavailableTTS(_FakeEngine):
    is_available = False


def test_tts_factory_prefers_kokoro(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cfg = _settings(monkeypatch, JARVIS_TTS_MODELS_DIR=str(tmp_path))
    monkeypatch.setattr("jarvis_core.tts.kokoro_engine.KokoroTTSEngine", _FakeTTS)
    engine = make_tts_engine(cfg)
    assert isinstance(engine, _FakeTTS)
    assert engine.kwargs["models_dir"] == tmp_path / "kokoro"


def test_tts_factory_falls_back_to_piper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "voice.onnx").write_bytes(b"onnx")
    cfg = _settings(monkeypatch, JARVIS_TTS_MODELS_DIR=str(tmp_path))
    monkeypatch.setattr("jarvis_core.tts.kokoro_engine.KokoroTTSEngine", _UnavailableTTS)
    monkeypatch.setattr("jarvis_core.tts.piper.PiperTTSEngine", _FakeTTS)
    engine = make_tts_engine(cfg)
    assert isinstance(engine, _FakeTTS)
    assert engine.kwargs["models_dir"] == tmp_path


def test_tts_factory_returns_unavailable_last_resort(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cfg = _settings(monkeypatch, JARVIS_TTS_MODELS_DIR=str(tmp_path))
    monkeypatch.setattr("jarvis_core.tts.kokoro_engine.KokoroTTSEngine", _UnavailableTTS)
    monkeypatch.setattr("jarvis_core.tts.piper.PiperTTSEngine", _UnavailableTTS)
    monkeypatch.setattr("jarvis_core.tts.edge_tts_engine.EdgeTTSEngine", _UnavailableTTS)
    engine = make_tts_engine(cfg)
    assert engine.is_available is False


# ── ensure_wav ────────────────────────────────────────────────────────────────

_HAS_FFMPEG = shutil.which("ffmpeg") is not None


@pytest.mark.asyncio
async def test_ensure_wav_passes_wav_through() -> None:
    wav = b"RIFF\x24\x00\x00\x00WAVEfmt "
    assert await ensure_wav(wav) is wav


@pytest.mark.asyncio
async def test_ensure_wav_passes_unknown_bytes_through() -> None:
    blob = b"dummy audio bytes"
    assert await ensure_wav(blob) is blob


@pytest.fixture(params=["mp4", "webm"])
def browser_sample(request: pytest.FixtureRequest, tmp_path: Path) -> bytes:
    """A short sine tone in a browser-style container (needs ffmpeg)."""
    sample = tmp_path / f"sample.{request.param}"
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.3",
            str(sample),
        ],
        check=True,
    )
    return sample.read_bytes()


@pytest.mark.skipif(not _HAS_FFMPEG, reason="ffmpeg not installed")
@pytest.mark.asyncio
async def test_ensure_wav_transcodes_browser_containers(browser_sample: bytes) -> None:
    out = await ensure_wav(browser_sample)
    assert out[:4] == b"RIFF"
    assert out[8:12] == b"WAVE"


@pytest.mark.skipif(not _HAS_FFMPEG, reason="ffmpeg not installed")
@pytest.mark.asyncio
async def test_ensure_wav_rejects_corrupt_container() -> None:
    corrupt = b"\x1a\x45\xdf\xa3" + b"\x00" * 64  # WebM magic + garbage
    with pytest.raises(TranscodeError):
        await ensure_wav(corrupt)


# ── endpoint integration ──────────────────────────────────────────────────────


def test_transcribe_endpoint_400_on_transcode_error(client: Any) -> None:
    failing = AsyncMock(side_effect=TranscodeError("bad container"))
    with patch("jarvis_core.stt.api.ensure_wav", failing):
        resp = client.post(
            "/v1/stt/transcribe",
            files={"audio": ("clip.webm", b"\x1a\x45\xdf\xa3junk", "audio/webm")},
        )
    assert resp.status_code == 400
    assert "Could not decode audio" in resp.json()["detail"]
