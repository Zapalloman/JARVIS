"""Tests for Phase 2.1 — STT integration.

All tests mock faster_whisper so no GPU or model download is required.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from jarvis_core.stt.base import (
    STTEngine,
    Transcription,
    TranscriptionSegment,
)

# ── helpers ───────────────────────────────────────────────────────────────────


def _make_fw_segment(
    text: str = " Hello world",
    start: float = 0.0,
    end: float = 1.5,
    no_speech_prob: float = 0.1,
    avg_logprob: float = -0.3,
) -> MagicMock:
    seg = MagicMock()
    seg.text = text
    seg.start = start
    seg.end = end
    seg.no_speech_prob = no_speech_prob
    seg.avg_logprob = avg_logprob
    return seg


def _make_fw_info(language: str = "en", duration: float = 1.5) -> MagicMock:
    info = MagicMock()
    info.language = language
    info.duration = duration
    return info


def _mock_faster_whisper(
    segments: list[MagicMock] | None = None,
    info: MagicMock | None = None,
) -> MagicMock:
    """Return a mock faster_whisper module whose WhisperModel yields given segments."""
    if segments is None:
        segments = [_make_fw_segment()]
    if info is None:
        info = _make_fw_info()

    mock_module = MagicMock()
    mock_model = MagicMock()
    mock_model.transcribe.return_value = (iter(segments), info)
    mock_module.WhisperModel.return_value = mock_model
    return mock_module


def _patched_fw(
    segments: list[MagicMock] | None = None,
    info: MagicMock | None = None,
) -> Any:
    return patch.dict(sys.modules, {"faster_whisper": _mock_faster_whisper(segments, info)})


def _make_mock_transcription() -> Transcription:
    return Transcription(
        text="hello world",
        segments=[TranscriptionSegment(text="hello world", start=0.0, end=1.5, language="en")],
        language="en",
        duration=1.5,
    )


def _make_mock_engine() -> MagicMock:
    engine = MagicMock()
    engine.transcribe = AsyncMock(return_value=_make_mock_transcription())
    engine.is_available = True
    return engine


@pytest.fixture
def stt_client(client: TestClient) -> Iterator[TestClient]:
    mock_engine = _make_mock_engine()
    with patch("jarvis_core.stt.api.get_stt_engine", return_value=mock_engine):
        yield client


# ── STTEngine ABC ─────────────────────────────────────────────────────────────


def test_stt_engine_is_abstract() -> None:
    with pytest.raises(TypeError):
        STTEngine()  # type: ignore[abstract]


# ── TranscriptionSegment / Transcription models ───────────────────────────────


def test_transcription_segment_fields() -> None:
    seg = TranscriptionSegment(text="hola", start=0.0, end=0.5, language="es")
    assert seg.text == "hola"
    assert seg.language == "es"


def test_transcription_segment_language_optional() -> None:
    seg = TranscriptionSegment(text="hi", start=0.0, end=1.0)
    assert seg.language is None


def test_transcription_full_text() -> None:
    t = Transcription(
        text="one two",
        segments=[
            TranscriptionSegment(text="one", start=0.0, end=0.5),
            TranscriptionSegment(text="two", start=0.5, end=1.0),
        ],
        language="en",
        duration=1.0,
    )
    assert t.text == "one two"
    assert len(t.segments) == 2


# ── WhisperSTTEngine unit tests ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_whisper_transcribe_basic() -> None:
    from jarvis_core.stt.whisper import WhisperSTTEngine

    with _patched_fw():
        engine = WhisperSTTEngine(device="cpu", compute_type="int8")
        result = await engine.transcribe(b"fake audio bytes")

    assert result.text == "Hello world"
    assert result.language == "en"
    assert result.duration == 1.5
    assert len(result.segments) == 1
    assert result.segments[0].start == 0.0
    assert result.segments[0].end == 1.5
    # Confidence signals must propagate for the host-side hallucination gate.
    assert result.segments[0].no_speech_prob == 0.1
    assert result.segments[0].avg_logprob == -0.3


@pytest.mark.asyncio
async def test_whisper_transcribe_strips_leading_space() -> None:
    from jarvis_core.stt.whisper import WhisperSTTEngine

    segs = [_make_fw_segment(text="  leading spaces  ")]
    with _patched_fw(segments=segs):
        engine = WhisperSTTEngine(device="cpu", compute_type="int8")
        result = await engine.transcribe(b"audio")

    assert result.segments[0].text == "leading spaces"


@pytest.mark.asyncio
async def test_whisper_transcribe_multi_segment() -> None:
    from jarvis_core.stt.whisper import WhisperSTTEngine

    segs = [
        _make_fw_segment(text=" Hola mundo", start=0.0, end=1.0),
        _make_fw_segment(text=" cómo estás", start=1.0, end=2.5),
    ]
    info = _make_fw_info(language="es", duration=2.5)
    with _patched_fw(segments=segs, info=info):
        engine = WhisperSTTEngine(device="cpu", compute_type="int8")
        result = await engine.transcribe(b"audio", language="es")

    assert result.text == "Hola mundo cómo estás"
    assert result.language == "es"
    assert len(result.segments) == 2


@pytest.mark.asyncio
async def test_whisper_passes_language_to_model() -> None:
    from jarvis_core.stt.whisper import WhisperSTTEngine

    mock_fw = _mock_faster_whisper()
    with patch.dict(sys.modules, {"faster_whisper": mock_fw}):
        engine = WhisperSTTEngine(device="cpu", compute_type="int8")
        await engine.transcribe(b"audio", language="es")

    call_kwargs = mock_fw.WhisperModel.return_value.transcribe.call_args[1]
    assert call_kwargs["language"] == "es"


@pytest.mark.asyncio
async def test_whisper_auto_language_detection() -> None:
    """Passing language=None lets faster-whisper detect the language."""
    from jarvis_core.stt.whisper import WhisperSTTEngine

    mock_fw = _mock_faster_whisper()
    with patch.dict(sys.modules, {"faster_whisper": mock_fw}):
        engine = WhisperSTTEngine(device="cpu", compute_type="int8")
        await engine.transcribe(b"audio", language=None)

    call_kwargs = mock_fw.WhisperModel.return_value.transcribe.call_args[1]
    assert call_kwargs["language"] is None


def test_whisper_is_available_true() -> None:
    from jarvis_core.stt.whisper import WhisperSTTEngine

    mock_fw = MagicMock()
    with patch.dict(sys.modules, {"faster_whisper": mock_fw}):
        engine = WhisperSTTEngine()
        assert engine.is_available is True


def test_whisper_is_available_false() -> None:
    from jarvis_core.stt.whisper import WhisperSTTEngine

    saved = sys.modules.pop("faster_whisper", None)
    try:
        engine = WhisperSTTEngine()
        # Simulate ImportError by making the module absent
        with patch.dict(sys.modules, {"faster_whisper": None}):
            assert engine.is_available is False
    finally:
        if saved is not None:
            sys.modules["faster_whisper"] = saved


def test_whisper_model_lazy_loaded() -> None:
    """Model must not be loaded at construction time."""
    from jarvis_core.stt.whisper import WhisperSTTEngine

    mock_fw = _mock_faster_whisper()
    with patch.dict(sys.modules, {"faster_whisper": mock_fw}):
        engine = WhisperSTTEngine()
        mock_fw.WhisperModel.assert_not_called()
        assert engine._model is None


# ── REST endpoint — POST /v1/stt/transcribe ───────────────────────────────────


def test_batch_transcribe_returns_transcription(stt_client: TestClient) -> None:
    resp = stt_client.post(
        "/v1/stt/transcribe",
        files={"audio": ("test.wav", b"fake wav bytes", "audio/wav")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["text"] == "hello world"
    assert body["language"] == "en"
    assert len(body["segments"]) == 1


def test_batch_transcribe_with_language(stt_client: TestClient) -> None:
    resp = stt_client.post(
        "/v1/stt/transcribe",
        files={"audio": ("test.wav", b"fake wav bytes", "audio/wav")},
        data={"language": "es"},
    )
    assert resp.status_code == 200


def test_batch_transcribe_empty_audio_returns_400(stt_client: TestClient) -> None:
    resp = stt_client.post(
        "/v1/stt/transcribe",
        files={"audio": ("test.wav", b"", "audio/wav")},
    )
    assert resp.status_code == 400


# ── WebSocket — /v1/stt/stream ────────────────────────────────────────────────


def test_ws_stream_full_flow(stt_client: TestClient) -> None:
    with stt_client.websocket_connect("/v1/stt/stream") as ws:
        ws.send_bytes(b"chunk1")
        ws.send_bytes(b"chunk2")
        ws.send_text(json.dumps({"done": True}))

        seg_raw = ws.receive_text()
        seg = json.loads(seg_raw)
        assert seg["text"] == "hello world"

        done_raw = ws.receive_text()
        assert json.loads(done_raw) == {"done": True}


def test_ws_stream_with_language_header(stt_client: TestClient) -> None:
    with stt_client.websocket_connect("/v1/stt/stream") as ws:
        ws.send_text(json.dumps({"language": "es"}))
        ws.send_bytes(b"audio bytes")
        ws.send_text(json.dumps({"done": True}))

        ws.receive_text()  # segment
        done = json.loads(ws.receive_text())
        assert done == {"done": True}


def test_ws_stream_no_audio_returns_error(stt_client: TestClient) -> None:
    with stt_client.websocket_connect("/v1/stt/stream") as ws:
        ws.send_text(json.dumps({"done": True}))

        err = json.loads(ws.receive_text())
        assert "error" in err

        done = json.loads(ws.receive_text())
        assert done == {"done": True}


def test_ws_stream_invalid_json_returns_error(stt_client: TestClient) -> None:
    with stt_client.websocket_connect("/v1/stt/stream") as ws:
        ws.send_text("not json {{{")
        ws.send_bytes(b"audio")
        ws.send_text(json.dumps({"done": True}))

        # First message should be an error response for the invalid JSON
        first = json.loads(ws.receive_text())
        assert "error" in first


# ── GroqSTTEngine accuracy knobs (fix for "texto parecido") ───────────────────


def _make_groq_engine(
    monkeypatch: pytest.MonkeyPatch,
    response: dict[str, Any] | None = None,
    **kwargs: Any,
) -> Any:
    """Build a GroqSTTEngine with a mocked AsyncGroq client; return (engine, captured).

    The mocked API returns `response` as a raw dict — that is what groq SDK 1.x
    hands back for verbose_json.
    """
    from jarvis_core.stt.groq_engine import GroqSTTEngine

    captured: dict[str, Any] = {}
    resp = response if response is not None else {"text": "hola jarvis"}

    async def _create(**call_kwargs: Any) -> Any:
        captured.update(call_kwargs)
        return resp

    fake_client = MagicMock()
    fake_client.audio.transcriptions.create = AsyncMock(side_effect=_create)
    fake_groq = MagicMock()
    fake_groq.AsyncGroq.return_value = fake_client
    monkeypatch.setitem(sys.modules, "groq", fake_groq)

    engine = GroqSTTEngine(api_key="k", **kwargs)
    return engine, captured


@pytest.mark.asyncio
async def test_groq_defaults_to_full_large_v3_with_prompt_and_temp0(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("JARVIS_GROQ_STT_MODEL", raising=False)
    monkeypatch.delenv("JARVIS_GROQ_STT_PROMPT", raising=False)
    engine, captured = _make_groq_engine(monkeypatch)

    result = await engine.transcribe(b"wav", language="es")

    assert captured["model"] == "whisper-large-v3"  # NOT -turbo
    assert captured["temperature"] == 0
    assert captured["response_format"] == "verbose_json"
    assert "Jarvis" in captured["prompt"]
    assert captured["language"] == "es"
    assert result.text == "hola jarvis"


@pytest.mark.asyncio
async def test_groq_model_and_prompt_overridable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_GROQ_STT_MODEL", "whisper-large-v3-turbo")
    monkeypatch.setenv("JARVIS_GROQ_STT_PROMPT", "custom bias")
    engine, captured = _make_groq_engine(monkeypatch)

    await engine.transcribe(b"wav")

    assert captured["model"] == "whisper-large-v3-turbo"
    assert captured["prompt"] == "custom bias"


@pytest.mark.asyncio
async def test_groq_empty_prompt_env_disables_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_GROQ_STT_PROMPT", "")
    engine, captured = _make_groq_engine(monkeypatch)

    await engine.transcribe(b"wav")

    assert "prompt" not in captured


# ── GroqSTTEngine language handling (KI-39: EN→ES translation bug) ────────────


@pytest.mark.asyncio
async def test_groq_forced_language_uses_monolingual_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A bilingual prompt biases Whisper to translate; forced 'en' must get an
    English-only prompt (no Spanish words in it)."""
    monkeypatch.delenv("JARVIS_GROQ_STT_PROMPT", raising=False)
    engine, captured = _make_groq_engine(monkeypatch)

    await engine.transcribe(b"wav", language="en")

    assert "Jarvis" in captured["prompt"]
    assert "Español" not in captured["prompt"]
    assert "Conversación" not in captured["prompt"]


@pytest.mark.asyncio
async def test_groq_autodetect_keeps_bilingual_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JARVIS_GROQ_STT_PROMPT", raising=False)
    engine, captured = _make_groq_engine(monkeypatch)

    await engine.transcribe(b"wav")  # language=None → auto-detect

    assert "Español" in captured["prompt"]
    assert "English" in captured["prompt"]


@pytest.mark.asyncio
async def test_groq_unknown_forced_language_sends_no_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("JARVIS_GROQ_STT_PROMPT", raising=False)
    engine, captured = _make_groq_engine(monkeypatch)

    await engine.transcribe(b"wav", language="ja")

    assert "prompt" not in captured


@pytest.mark.asyncio
async def test_groq_env_prompt_wins_over_language_selection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JARVIS_GROQ_STT_PROMPT", "custom bias")
    engine, captured = _make_groq_engine(monkeypatch)

    await engine.transcribe(b"wav", language="en")

    assert captured["prompt"] == "custom bias"


@pytest.mark.asyncio
async def test_groq_parses_verbose_json_segments_and_confidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """verbose_json dict → real segments with no_speech_prob/avg_logprob so the
    host hallucination gate stops being a no-op with the groq backend."""
    response = {
        "text": " Hello Jarvis ",
        "language": "English",
        "duration": 2.5,
        "segments": [
            {
                "text": " Hello Jarvis",
                "start": 0.0,
                "end": 1.2,
                "no_speech_prob": 0.03,
                "avg_logprob": -0.21,
            },
            {
                "text": " how are you",
                "start": 1.2,
                "end": 2.5,
                "no_speech_prob": 0.7,
                "avg_logprob": -1.4,
            },
        ],
    }
    engine, _ = _make_groq_engine(monkeypatch, response=response)

    result = await engine.transcribe(b"wav", language="en")

    assert result.text == "Hello Jarvis"
    assert result.language == "en"
    assert result.duration == 2.5
    assert len(result.segments) == 2
    assert result.segments[0].no_speech_prob == 0.03
    assert result.segments[0].avg_logprob == -0.21
    assert result.segments[1].no_speech_prob == 0.7
    assert result.segments[1].end == 2.5


@pytest.mark.asyncio
async def test_groq_warns_on_language_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Forced 'en' but Whisper answered in Spanish → WARN (KI-39 instrumentation)
    and the reported language stays the forced one (drives the TTS voice)."""
    response = {"text": "hola jarvis", "language": "Spanish", "duration": 1.0}
    engine, _ = _make_groq_engine(monkeypatch, response=response)

    with caplog.at_level("WARNING", logger="jarvis_core.stt.groq_engine"):
        result = await engine.transcribe(b"wav", language="en")

    assert result.language == "en"  # forced wins for routing/TTS
    assert any("KI-39" in rec.getMessage() for rec in caplog.records)


@pytest.mark.asyncio
async def test_groq_autodetect_reports_detected_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = {"text": "hello", "language": "english", "duration": 0.8}
    engine, _ = _make_groq_engine(monkeypatch, response=response)

    result = await engine.transcribe(b"wav")

    assert result.language == "en"


@pytest.mark.asyncio
async def test_groq_no_segments_falls_back_to_single_segment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    response = {"text": "hola", "language": "Spanish", "duration": 0.5}
    engine, _ = _make_groq_engine(monkeypatch, response=response)

    result = await engine.transcribe(b"wav", language="es")

    assert len(result.segments) == 1
    assert result.segments[0].text == "hola"
    assert result.segments[0].no_speech_prob is None
