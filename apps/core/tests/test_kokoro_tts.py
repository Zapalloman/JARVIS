"""Tests for the Kokoro TTS engine (Phase A — voice-stack-2026).

The kokoro_onnx backend is mocked, so no 310 MB model download is needed.
"""

from __future__ import annotations

import sys
import wave
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from jarvis_core.tts.kokoro_engine import KokoroTTSEngine


def _make_engine(tmp_path: Path, **kwargs: Any) -> KokoroTTSEngine:
    """Engine pointing at fake model files that exist on disk."""
    (tmp_path / "kokoro-v1.0.onnx").write_bytes(b"fake")
    (tmp_path / "voices-v1.0.bin").write_bytes(b"fake")
    return KokoroTTSEngine(models_dir=tmp_path, **kwargs)


def _install_fake_kokoro(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Patch kokoro_onnx.Kokoro; return a dict capturing create() calls."""
    captured: dict[str, Any] = {}

    def _create(text: str, voice: str, speed: float, lang: str) -> tuple[np.ndarray, int]:
        captured["text"] = text
        captured["voice"] = voice
        captured["lang"] = lang
        captured["speed"] = speed
        # 0.1s of quiet float audio at 24kHz
        return np.zeros(2400, dtype=np.float32), 24000

    fake_instance = MagicMock()
    fake_instance.create.side_effect = _create
    fake_kokoro_cls = MagicMock(return_value=fake_instance)
    fake_module = MagicMock()
    fake_module.Kokoro = fake_kokoro_cls
    monkeypatch.setitem(sys.modules, "kokoro_onnx", fake_module)
    captured["_cls"] = fake_kokoro_cls
    return captured


def test_is_available_false_when_models_missing(tmp_path: Path) -> None:
    engine = KokoroTTSEngine(models_dir=tmp_path)  # no model files written
    assert engine.is_available is False


def test_is_available_true_with_models_and_lib(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_kokoro(monkeypatch)
    engine = _make_engine(tmp_path)
    assert engine.is_available is True


@pytest.mark.asyncio
async def test_synthesize_returns_valid_wav(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _install_fake_kokoro(monkeypatch)
    engine = _make_engine(tmp_path)

    wav = await engine.synthesize("hola", language="es")

    with wave.open(BytesIO(wav), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == 24000
        assert wf.getnframes() == 2400
    assert captured["voice"] == "em_alex"  # default ES male
    assert captured["lang"] == "es"


@pytest.mark.asyncio
async def test_english_uses_english_voice_and_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured = _install_fake_kokoro(monkeypatch)
    engine = _make_engine(tmp_path)

    await engine.synthesize("hello", language="en")

    assert captured["voice"] == "bm_daniel"  # default EN (British male, Javier's pick)
    assert captured["lang"] == "en-us"


@pytest.mark.asyncio
async def test_voice_overridable_via_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_KOKORO_VOICE_ES", "em_santa")
    captured = _install_fake_kokoro(monkeypatch)
    engine = _make_engine(tmp_path)

    await engine.synthesize("hola", language="es_ES")  # long code normalised

    assert captured["voice"] == "em_santa"
    assert captured["lang"] == "es"


@pytest.mark.asyncio
async def test_empty_text_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_kokoro(monkeypatch)
    engine = _make_engine(tmp_path)
    with pytest.raises(ValueError, match="empty"):
        await engine.synthesize("   ", language="es")


@pytest.mark.asyncio
async def test_model_loaded_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _install_fake_kokoro(monkeypatch)
    engine = _make_engine(tmp_path)

    await engine.prewarm()
    await engine.synthesize("hola")
    await engine.synthesize("otra vez")

    assert captured["_cls"].call_count == 1  # lazy-loaded exactly once


@pytest.mark.asyncio
async def test_synthesize_serialized_under_concurrency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """kokoro-onnx's phonemizer is not thread-safe (4.2.1): concurrent
    synthesize() calls must never overlap inside create()."""
    import asyncio
    import threading
    import time

    counter_lock = threading.Lock()
    state = {"active": 0, "max_active": 0}

    def _create(text: str, voice: str, speed: float, lang: str) -> tuple[np.ndarray, int]:
        with counter_lock:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
        time.sleep(0.01)
        with counter_lock:
            state["active"] -= 1
        return np.zeros(2400, dtype=np.float32), 24000

    fake_instance = MagicMock()
    fake_instance.create.side_effect = _create
    fake_module = MagicMock()
    fake_module.Kokoro = MagicMock(return_value=fake_instance)
    monkeypatch.setitem(sys.modules, "kokoro_onnx", fake_module)

    engine = _make_engine(tmp_path)
    await asyncio.gather(*(engine.synthesize(f"frase {i}") for i in range(6)))
    assert state["max_active"] == 1
