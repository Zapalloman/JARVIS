"""Unit tests for the Parakeet-TDT STT engine (Fase B — sherpa-onnx).

The sherpa-onnx recognizer is injected as a fake, so these run without the
library or the ~640 MB model — the real interface is validated by the Hub-only
``test_stt_parakeet_integration.py``.
"""

from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np
import pytest

from jarvis_core.stt.parakeet import ParakeetSTTEngine, make_parakeet_stt

# ── helpers ───────────────────────────────────────────────────────────────────


def _wav_bytes(samples: np.ndarray, rate: int = 16_000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(samples.astype("<i2").tobytes())
    return buf.getvalue()


def _tone(n_samples: int, amplitude: int = 8_000) -> np.ndarray:
    t = np.arange(n_samples, dtype=np.float64)
    return (amplitude * np.sin(2 * np.pi * 440 * t / 16_000)).astype(np.int16)


class _FakeResult:
    def __init__(self, text: str, lang: str) -> None:
        self.text = text
        self.lang = lang


class _FakeStream:
    def __init__(self, result: _FakeResult) -> None:
        self.result = result
        self.waveforms: list[tuple[int, np.ndarray]] = []

    def accept_waveform(self, sample_rate: int, samples: np.ndarray) -> None:
        self.waveforms.append((sample_rate, samples))


class _FakeRecognizer:
    """Mimics sherpa_onnx.OfflineRecognizer: create_stream → accept → decode."""

    def __init__(self, text: str = "hola mundo", lang: str = "") -> None:
        self._result = _FakeResult(text, lang)
        self.streams: list[_FakeStream] = []

    def create_stream(self) -> _FakeStream:
        stream = _FakeStream(self._result)
        self.streams.append(stream)
        return stream

    def decode_stream(self, stream: _FakeStream) -> None:
        assert stream.waveforms, "decode_stream called before accept_waveform"


def _engine(recognizer: _FakeRecognizer | None = None) -> ParakeetSTTEngine:
    return ParakeetSTTEngine("/nonexistent", recognizer=recognizer or _FakeRecognizer())


# ── transcribe ────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_transcribe_returns_text_language_and_duration() -> None:
    engine = _engine(_FakeRecognizer(text=" hola mundo "))
    result = await engine.transcribe(_wav_bytes(_tone(16_000)), language="es")

    assert result.text == "hola mundo"
    assert result.language == "es"
    assert result.duration == pytest.approx(1.0)
    assert len(result.segments) == 1
    assert result.segments[0].end == pytest.approx(1.0)
    # Transducers emit no confidence signals — must stay None (gate ignores them).
    assert result.segments[0].no_speech_prob is None
    assert result.segments[0].avg_logprob is None


@pytest.mark.asyncio
async def test_transcribe_defaults_language_to_spanish() -> None:
    engine = _engine()
    result = await engine.transcribe(_wav_bytes(_tone(8_000)), language=None)
    assert result.language == "es"


@pytest.mark.asyncio
async def test_transcribe_guesses_language_from_text_without_hint() -> None:
    # 4.2.1 #1: no recognizer tag + no caller hint → stopword guess over the
    # transcript, so the PWA gets the real language for TTS voice parity.
    engine = _engine(_FakeRecognizer(text="Please tell me three facts about Mars"))
    result = await engine.transcribe(_wav_bytes(_tone(8_000)), language=None)
    assert result.language == "en"


@pytest.mark.asyncio
async def test_transcribe_hint_beats_text_guess() -> None:
    engine = _engine(_FakeRecognizer(text="Please tell me three facts about Mars"))
    result = await engine.transcribe(_wav_bytes(_tone(8_000)), language="es")
    assert result.language == "es"


@pytest.mark.asyncio
async def test_transcribe_prefers_detected_language_tag() -> None:
    # A recognizer-reported tag ("<|en|>" style or plain) beats the caller hint.
    engine = _engine(_FakeRecognizer(lang="<|en|>"))
    result = await engine.transcribe(_wav_bytes(_tone(8_000)), language="es")
    assert result.language == "en"


@pytest.mark.asyncio
async def test_transcribe_feeds_normalized_float32_and_rate() -> None:
    rec = _FakeRecognizer()
    engine = _engine(rec)
    await engine.transcribe(_wav_bytes(_tone(4_000), rate=8_000))

    (rate, samples), *_ = rec.streams[0].waveforms
    assert rate == 8_000  # actual WAV rate passes through (sherpa resamples)
    assert samples.dtype == np.float32
    assert float(np.abs(samples).max()) <= 1.0


@pytest.mark.asyncio
async def test_transcribe_downmixes_stereo() -> None:
    rec = _FakeRecognizer()
    engine = _engine(rec)
    stereo = np.repeat(_tone(1_000), 2)  # L/R interleaved, 1000 frames
    await engine.transcribe(_wav_bytes(stereo, channels=2))

    (_, samples), *_ = rec.streams[0].waveforms
    assert samples.shape == (1_000,)


@pytest.mark.asyncio
async def test_transcribe_rejects_non_16bit_wav() -> None:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(1)  # 8-bit
        wf.setframerate(16_000)
        wf.writeframes(b"\x80" * 1_000)

    engine = _engine()
    with pytest.raises(ValueError, match="16-bit"):
        await engine.transcribe(buf.getvalue())


@pytest.mark.asyncio
async def test_transcribe_empty_text_passes_through() -> None:
    # The voice loop drops empty transcriptions upstream; the engine must not invent.
    engine = _engine(_FakeRecognizer(text="  "))
    result = await engine.transcribe(_wav_bytes(_tone(8_000)))
    assert result.text == ""


# ── availability / degradation ────────────────────────────────────────────────


def test_is_available_with_injected_recognizer() -> None:
    assert _engine().is_available is True


def test_is_available_false_without_model(tmp_path: Path) -> None:
    # Empty dir: False whether sherpa-onnx is installed (no files) or not (no lib).
    assert ParakeetSTTEngine(tmp_path).is_available is False


def test_load_is_noop_with_injected_recognizer() -> None:
    engine = _engine()
    engine.load()  # must not import sherpa_onnx nor touch the filesystem


def test_make_parakeet_stt_none_when_unavailable(tmp_path: Path) -> None:
    assert make_parakeet_stt(tmp_path) is None


# ── model file resolution ─────────────────────────────────────────────────────


def _touch_model_files(model_dir: Path, suffix: str = ".int8.onnx") -> None:
    for stem in ("encoder", "decoder", "joiner"):
        (model_dir / f"{stem}{suffix}").touch()
    (model_dir / "tokens.txt").touch()


def test_model_paths_prefers_int8(tmp_path: Path) -> None:
    _touch_model_files(tmp_path, ".int8.onnx")
    _touch_model_files(tmp_path, ".onnx")
    paths = ParakeetSTTEngine(tmp_path)._model_paths()
    assert paths is not None
    assert paths["encoder"].name == "encoder.int8.onnx"


def test_model_paths_accepts_fp32(tmp_path: Path) -> None:
    _touch_model_files(tmp_path, ".onnx")
    paths = ParakeetSTTEngine(tmp_path)._model_paths()
    assert paths is not None
    assert paths["joiner"].name == "joiner.onnx"


def test_model_paths_none_when_tokens_missing(tmp_path: Path) -> None:
    for stem in ("encoder", "decoder", "joiner"):
        (tmp_path / f"{stem}.int8.onnx").touch()
    assert ParakeetSTTEngine(tmp_path)._model_paths() is None
