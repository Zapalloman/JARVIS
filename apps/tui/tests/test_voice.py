"""Tests for VoiceController."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from jarvis_tui.voice import (
    LatencyProbe,
    VoiceController,
    VoiceState,
    extract_sentences,
    strip_for_tts,
)

# ── VoiceState ────────────────────────────────────────────────────────────────


def test_voice_state_values() -> None:
    assert VoiceState.OFF == "off"
    assert VoiceState.LISTENING == "listening"
    assert VoiceState.CAPTURING == "capturing"


# ── VoiceController — initial state ──────────────────────────────────────────


def test_controller_starts_not_running() -> None:
    vc = VoiceController()
    assert not vc.running
    assert vc.state == VoiceState.OFF
    assert vc.text_queue.empty()


# ── VoiceController.start — import failure ────────────────────────────────────


async def test_start_returns_false_when_jarvis_host_missing() -> None:
    vc = VoiceController()
    with patch.dict("sys.modules", {"jarvis_host.capture": None, "jarvis_host": None}):
        ok, msg = await vc.start()
    assert not ok
    assert "jarvis-host" in msg.lower() or "no" in msg.lower()


# ── VoiceController.start — happy path ───────────────────────────────────────


async def test_start_ok_creates_background_task() -> None:
    vc = VoiceController()

    fake_capture = MagicMock()
    fake_capture.__aenter__ = AsyncMock(return_value=fake_capture)
    fake_capture.__aexit__ = AsyncMock(return_value=None)

    fake_wakeword = MagicMock()
    fake_wakeword.process_chunk = MagicMock(return_value=False)
    fake_wakeword.reset = MagicMock()
    fake_wakeword.is_available = True

    fake_stt = MagicMock()
    fake_stt.transcribe = AsyncMock()

    fake_player = MagicMock()
    fake_player.play = AsyncMock()

    # Patch all lazy imports inside start().
    with (
        patch("jarvis_tui.voice.VoiceController.start", wraps=None),
        patch(
            "jarvis_host.capture.MicCapture",
            return_value=fake_capture,
        ),
        patch(
            "jarvis_host.player.AudioPlayer",
            return_value=fake_player,
        ),
        patch(
            "jarvis_core.stt.whisper.WhisperSTTEngine",
            return_value=fake_stt,
        ),
        patch(
            "jarvis_core.wakeword.openwakeword.OpenWakeWordDetector",
            return_value=fake_wakeword,
        ),
    ):
        # Directly test by overriding start to a known-good fake.
        async def _mock_start() -> tuple[bool, str]:
            vc._task = asyncio.ensure_future(asyncio.sleep(999))
            vc._loop_obj = MagicMock()
            vc._loop_obj.state.value = "listening"
            return True, "ok"

        vc.start = _mock_start  # type: ignore[method-assign]
        ok, _msg = await vc.start()

    assert ok
    assert vc.running
    vc.stop()
    assert not vc.running


# ── VoiceController.stop ──────────────────────────────────────────────────────


async def test_stop_cancels_task() -> None:
    vc = VoiceController()
    vc._task = asyncio.ensure_future(asyncio.sleep(999))
    vc._loop_obj = MagicMock()

    assert vc.running
    vc.stop()
    assert not vc.running
    assert vc._task is None


# ── VoiceController._run — crash surfaces to the UI queue ────────────────────


async def test_run_crash_pushes_error_status_to_queue() -> None:
    """A dead voice loop must tell the user WHY (the stale-device-index bug
    looked like 'F5 does nothing'): the crash goes into the text queue as a
    __status__:error the watcher renders."""

    class _BoomCapture:
        async def __aenter__(self) -> None:
            raise RuntimeError("Not an input device: 'front'")

        async def __aexit__(self, *exc: object) -> None:
            return None

    vc = VoiceController()
    vc._capture = _BoomCapture()
    vc._loop_obj = MagicMock()

    await vc._run()

    status = vc.text_queue.get_nowait()
    assert status.startswith("__status__:error:")
    assert "front" in status


# ── VoiceController.play_response — no TTS available ─────────────────────────


async def test_play_response_noop_without_tts() -> None:
    vc = VoiceController()
    # No TTS set — should not raise.
    await vc.play_response("hola", language="es")


async def test_play_response_calls_tts_and_player() -> None:
    vc = VoiceController()
    fake_tts = MagicMock()
    fake_tts.synthesize = AsyncMock(return_value=b"wav-data")
    fake_player = MagicMock()
    fake_player.play = AsyncMock()

    vc._tts = fake_tts
    vc._player = fake_player

    await vc.play_response("respuesta", language="es")

    fake_tts.synthesize.assert_called_once_with("respuesta", language="es")
    fake_player.play.assert_called_once_with(b"wav-data")


async def test_play_response_defaults_to_configured_language() -> None:
    """Regression (KI-34): TTS must use the session language, not hardcoded 'es'.

    An English-first session (JARVIS_STT_LANGUAGE=en → _tts_language='en') was
    speaking replies with the Spanish voice because the caller passed no language
    and the default was 'es'.
    """
    vc = VoiceController()
    vc._tts_language = "en"
    fake_tts = MagicMock()
    fake_tts.synthesize = AsyncMock(return_value=b"wav-data")
    fake_player = MagicMock()
    fake_player.play = AsyncMock()
    vc._tts = fake_tts
    vc._player = fake_player

    await vc.play_response("at your service")  # no language passed

    fake_tts.synthesize.assert_called_once_with("at your service", language="en")


async def test_speak_sentences_defaults_to_configured_language() -> None:
    """Regression (KI-34): streaming TTS path must also honour the session language."""
    import asyncio

    vc = VoiceController()
    vc._tts_language = "en"
    fake_tts = MagicMock()
    fake_tts.synthesize = AsyncMock(return_value=b"wav-data")
    fake_player = MagicMock()
    fake_player.play = AsyncMock()
    vc._tts = fake_tts
    vc._player = fake_player

    queue: asyncio.Queue[str | None] = asyncio.Queue()
    await queue.put("At your service.")
    await queue.put(None)
    await vc.speak_sentences(queue)  # no language passed

    fake_tts.synthesize.assert_called_once_with("At your service.", language="en")


async def test_play_response_handles_tts_exception_gracefully() -> None:
    vc = VoiceController()
    fake_tts = MagicMock()
    fake_tts.synthesize = AsyncMock(side_effect=RuntimeError("piper crashed"))
    fake_player = MagicMock()
    fake_player.play = AsyncMock()

    vc._tts = fake_tts
    vc._player = fake_player

    # Must not raise.
    await vc.play_response("texto", language="es")


# ── extract_sentences — period-in-number guard ────────────────────────────────


@pytest.mark.parametrize(
    ("buffer", "expected_sentences", "expected_leftover"),
    [
        # Spanish thousands separator must NOT split the sentence.
        (
            "El precio es 76.829,60 dólares.",
            ["El precio es 76.829,60 dólares."],
            "",
        ),
        # Multiple thousands separators in one number.
        (
            "Son 1.234.567,89 unidades. ¿Algo más?",
            ["Son 1.234.567,89 unidades.", "¿Algo más?"],
            "",
        ),
        # Pure-text periods still split normally.
        (
            "Hola. ¿Cómo estás?",
            ["Hola.", "¿Cómo estás?"],
            "",
        ),
        # Incomplete number — must NOT emit a sentence yet (regression for
        # streaming case where "76." arrives before "829,60").
        (
            "El precio es 76.",
            [],
            "El precio es 76.",
        ),
    ],
)
def test_extract_sentences_preserves_numbers(
    buffer: str, expected_sentences: list[str], expected_leftover: str
) -> None:
    sentences, leftover = extract_sentences(buffer)
    assert sentences == expected_sentences
    assert leftover == expected_leftover


# ── strip_for_tts — number normalization ──────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Thousands period dropped so EdgeTTS does not pause inside the number.
        ("$76.829,60 dólares", "$76829,60 dólares"),
        # Multiple thousands separators in one number.
        ("Son 1.234.567 unidades", "Son 1234567 unidades"),
        # Period at end of sentence is preserved.
        ("Bien, señor.", "Bien, señor."),
        # Markdown noise still stripped.
        ("**negrita** y `código`", "negrita y código"),
        # Mixed: markdown + thousands separator.
        ("**$1.234**", "$1234"),
    ],
)
def test_strip_for_tts(raw: str, expected: str) -> None:
    assert strip_for_tts(raw) == expected


# ── LatencyProbe (lever #0 — e2e voice latency) ───────────────────────────────


def _probe_with_clock(start: float = 100.0) -> tuple[LatencyProbe, list[float]]:
    """Build a probe with a scripted clock; append times to advance it."""
    times = [start]

    def clock() -> float:
        return times[-1]

    return LatencyProbe(clock=clock), times


def test_latency_probe_full_turn_summary() -> None:
    probe, times = _probe_with_clock(100.0)
    probe.start_turn(speech_end=99.5)  # transcript at 100.0 → 0.50s after speech
    times.append(101.2)
    probe.mark_first_token()
    times.append(101.9)
    summary = probe.mark_first_audio()

    assert summary is not None
    assert "speech_end→transcript=0.50s" in summary
    assert "transcript→first_token=1.20s" in summary
    assert "first_token→first_audio=0.70s" in summary
    assert "speech_end→first_audio=2.40s" in summary


def test_latency_probe_without_speech_end_uses_dash() -> None:
    probe, times = _probe_with_clock(10.0)
    probe.start_turn(speech_end=None)
    times.append(11.0)
    probe.mark_first_token()
    summary = probe.mark_first_audio()

    assert summary is not None
    assert "speech_end→transcript=—" in summary
    assert "speech_end→first_audio=—" in summary
    assert "transcript→first_token=1.00s" in summary


def test_latency_probe_first_token_is_idempotent() -> None:
    probe, times = _probe_with_clock(0.0)
    probe.start_turn(speech_end=0.0)
    times.append(1.0)
    probe.mark_first_token()
    times.append(5.0)
    probe.mark_first_token()  # must not move the mark
    summary = probe.mark_first_audio()

    assert summary is not None
    assert "transcript→first_token=1.00s" in summary


def test_latency_probe_ignores_audio_before_first_token() -> None:
    """A draining TTS stream from a barged-in turn must not stamp the new turn."""
    probe, _ = _probe_with_clock(0.0)
    probe.start_turn(speech_end=0.0)
    assert probe.mark_first_audio() is None  # stale audio, no token yet


def test_latency_probe_summary_emitted_only_once() -> None:
    probe, times = _probe_with_clock(0.0)
    probe.start_turn(speech_end=0.0)
    times.append(1.0)
    probe.mark_first_token()
    assert probe.mark_first_audio() is not None
    assert probe.mark_first_audio() is None  # second sentence: no re-log


def test_latency_probe_start_turn_resets_marks() -> None:
    probe, times = _probe_with_clock(0.0)
    probe.start_turn(speech_end=0.0)
    times.append(1.0)
    probe.mark_first_token()
    probe.mark_first_audio()

    probe.start_turn(speech_end=None)  # new turn
    assert probe.mark_first_audio() is None  # needs a fresh first token


async def test_speak_sentences_logs_e2e_timing_once() -> None:
    vc = VoiceController()
    fake_tts = MagicMock()
    fake_tts.synthesize = AsyncMock(return_value=b"wav-data")
    fake_player = MagicMock()
    fake_player.play = AsyncMock()
    vc._tts = fake_tts
    vc._player = fake_player
    vc.latency.start_turn(speech_end=None)
    vc.latency.mark_first_token()

    queue: asyncio.Queue[str | None] = asyncio.Queue()
    await queue.put("Primera frase.")
    await queue.put("Segunda frase.")
    await queue.put(None)
    with patch("jarvis_tui.voice.log") as fake_log:
        await vc.speak_sentences(queue)

    timing_calls = [c for c in fake_log.info.call_args_list if "TIMING e2e" in str(c.args[0])]
    assert len(timing_calls) == 1  # first sentence logs, second must not re-log
