"""Tests for VoiceLoop state machine."""

from __future__ import annotations

import asyncio
import contextlib
import io
import struct
import time
import wave
from unittest.mock import AsyncMock, MagicMock

import pytest

from jarvis_host.loop import LoopState, VoiceLoop, _rms

# ── helpers ────────────────────────────────────────────────────────────────────


def _make_wav(samples: list[int] | None = None, *, silence_frames: int = 100) -> bytes:
    if samples is None:
        samples = [0] * silence_frames
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16_000)
        wf.writeframes(pcm)
    return buf.getvalue()


def _silence_chunk(n: int = 1_280) -> bytes:
    return struct.pack(f"<{n}h", *([0] * n))


def _loud_chunk(n: int = 1_280) -> bytes:
    return struct.pack(f"<{n}h", *([16_000] * n))


def _make_capture(chunks: list[bytes]) -> MagicMock:
    """MicCapture that yields chunks on-demand (no pre-loaded queue).

    drain() is a no-op so it does not consume the chunk sequence.
    pop_buffered() returns whatever is in ``_queue`` at that moment.
    Once all chunks are exhausted, read_chunk() suspends indefinitely
    (the test task will be cancelled before that matters).
    """
    cap = MagicMock()
    cap.sample_rate = 16_000
    cap.chunk_samples = 1_280
    cap._queue: asyncio.Queue[bytes] = asyncio.Queue()

    it = iter(chunks)

    async def _read() -> bytes:
        # Prefer pre-loaded queue entries (used by test_ptt_pressed_during_processing).
        if not cap._queue.empty():
            try:
                return cap._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            return next(it)
        except StopIteration:
            await asyncio.Event().wait()  # block until cancelled
            return b""

    async def _drain() -> None:
        pass  # intentional no-op in tests

    def _pop_buffered() -> list[bytes]:
        result = []
        while not cap._queue.empty():
            try:
                result.append(cap._queue.get_nowait())
            except asyncio.QueueEmpty:
                break
        return result

    cap.read_chunk = _read
    cap.drain = _drain
    cap.pop_buffered = _pop_buffered
    return cap


def _make_verifier(*, accepted: bool = True, enrolled: bool = True) -> MagicMock:
    from jarvis_core.speaker.base import VerificationResult

    v = MagicMock()
    v.is_enrolled = enrolled
    v.consecutive_failures = 0 if accepted else 1
    result = VerificationResult(accepted=accepted, score=0.9 if accepted else 0.3, threshold=0.75)
    v.verify = AsyncMock(return_value=result)
    return v


def _make_orchestrator(reply: str = "Hola") -> MagicMock:
    resp = MagicMock()
    resp.immediate = reply
    resp.session_id = "test-session-id"
    orch = MagicMock()
    orch.process_text = AsyncMock(return_value=resp)
    return orch


def _make_loop(
    chunks: list[bytes],
    *,
    wake_fires_on: int = 0,
    verifier: MagicMock | None = None,
    orchestrator: MagicMock | None = None,
    ptt_events: asyncio.Queue[str] | None = None,
    tts_wav: bytes | None = None,
) -> VoiceLoop:
    """Build a VoiceLoop with the given chunks pre-loaded in a fake capture."""
    wakeword = MagicMock()
    call_count = [0]

    def _process_chunk(chunk: bytes) -> bool:
        result = call_count[0] == wake_fires_on
        call_count[0] += 1
        return result

    wakeword.process_chunk = _process_chunk
    wakeword.reset = MagicMock()

    stt = MagicMock()
    from jarvis_core.stt.base import Transcription, TranscriptionSegment

    transcription = Transcription(
        text="hola jarvis",
        segments=[TranscriptionSegment(text="hola jarvis", start=0.0, end=1.0, language="es")],
        language="es",
        duration=1.0,
    )
    stt.transcribe = AsyncMock(return_value=transcription)

    tts = MagicMock()
    tts.synthesize = AsyncMock(return_value=tts_wav or _make_wav())

    player = MagicMock()
    player.play = AsyncMock()

    capture = _make_capture(chunks)

    return VoiceLoop(
        wakeword=wakeword,
        stt=stt,
        tts=tts,
        verifier=verifier or _make_verifier(),
        orchestrator=orchestrator or _make_orchestrator(),
        capture=capture,
        player=player,
        silence_threshold=0.01,
        silence_seconds=0.08,  # 0.08 s / (1280/16000 = 0.08 s per chunk) = 1 chunk
        max_capture_seconds=2.0,
        ptt_events=ptt_events,
    )


# ── _rms ──────────────────────────────────────────────────────────────────────


class TestRms:
    def test_silence_is_zero(self) -> None:
        assert _rms(_silence_chunk()) == pytest.approx(0.0)

    def test_loud_chunk_above_threshold(self) -> None:
        assert _rms(_loud_chunk()) > 0.3

    def test_empty_chunk(self) -> None:
        assert _rms(b"") == 0.0


# ── VoiceLoop state machine ───────────────────────────────────────────────────


class TestVoiceLoopStateTransitions:
    async def test_starts_in_listening(self) -> None:
        loop = _make_loop([_silence_chunk()] * 5, wake_fires_on=0)
        assert loop.state == LoopState.LISTENING

    async def test_wake_word_triggers_full_pipeline(self) -> None:
        """Wake word fires → wakeword.reset() called + orchestrator runs."""
        n_silence = 25
        chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence
        orch = _make_orchestrator()
        loop = _make_loop(chunks, wake_fires_on=0, orchestrator=orch)

        task = asyncio.create_task(loop.run())
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        loop._wakeword.reset.assert_called_once()
        orch.process_text.assert_called_once()

    async def test_full_happy_path(self) -> None:
        """Wake → capture (one loud + silence) → STT → orchestrator → TTS → player."""
        # Build chunk sequence:
        # [0] wake fires
        # [1] loud (voice)
        # [2..] silence x N to trigger VAD
        n_silence = 25  # > silence_seconds / chunk_dur
        chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence

        orchestrator = _make_orchestrator(reply="Hola mundo")
        loop = _make_loop(chunks, wake_fires_on=0, orchestrator=orchestrator)

        task = asyncio.create_task(loop.run())
        # Give enough event-loop iterations for the full pipeline.
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        orchestrator.process_text.assert_called_once()
        loop._tts.synthesize.assert_called_once()
        loop._player.play.assert_called_once()

    async def test_speaker_rejected_drops_utterance(self) -> None:
        verifier = _make_verifier(accepted=False, enrolled=True)
        verifier.consecutive_failures = 1  # first rejection

        n_silence = 25
        chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence
        orch = _make_orchestrator()
        loop = _make_loop(chunks, wake_fires_on=0, verifier=verifier, orchestrator=orch)

        task = asyncio.create_task(loop.run())
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        orch.process_text.assert_not_called()

    async def test_speaker_two_failures_drops_utterance(self) -> None:
        verifier = _make_verifier(accepted=False, enrolled=True)
        verifier.consecutive_failures = 2  # at the limit

        n_silence = 25
        chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence
        orch = _make_orchestrator()
        loop = _make_loop(chunks, wake_fires_on=0, verifier=verifier, orchestrator=orch)

        task = asyncio.create_task(loop.run())
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        orch.process_text.assert_not_called()

    async def test_unenrolled_speaker_skips_verification(self) -> None:
        verifier = _make_verifier(enrolled=False)
        n_silence = 25
        chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence
        orch = _make_orchestrator()
        loop = _make_loop(chunks, wake_fires_on=0, verifier=verifier, orchestrator=orch)

        task = asyncio.create_task(loop.run())
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        verifier.verify.assert_not_called()
        orch.process_text.assert_called_once()

    async def test_stt_failure_drops_utterance(self) -> None:
        orch = _make_orchestrator()
        n_silence = 25
        chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence
        loop = _make_loop(chunks, wake_fires_on=0, orchestrator=orch)
        loop._stt.transcribe = AsyncMock(side_effect=RuntimeError("STT boom"))

        task = asyncio.create_task(loop.run())
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        orch.process_text.assert_not_called()

    async def test_orchestrator_failure_skips_tts(self) -> None:
        orch = _make_orchestrator()
        orch.process_text = AsyncMock(side_effect=RuntimeError("orch boom"))
        n_silence = 25
        chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence
        loop = _make_loop(chunks, wake_fires_on=0, orchestrator=orch)

        task = asyncio.create_task(loop.run())
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        loop._player.play.assert_not_called()

    async def test_ptt_triggers_without_wake_word(self) -> None:
        from jarvis_core.stt.base import Transcription

        ptt_events: asyncio.Queue[str] = asyncio.Queue()
        ptt_events.put_nowait("press")  # simulate key already held

        orch = _make_orchestrator()
        n_silence = 25
        chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence

        wakeword = MagicMock()
        wakeword.process_chunk = MagicMock(return_value=False)  # never fires
        wakeword.reset = MagicMock()

        loop = VoiceLoop(
            wakeword=wakeword,
            stt=MagicMock(
                transcribe=AsyncMock(
                    return_value=Transcription(
                        text="hola",
                        segments=[],
                        language="es",
                        duration=1.0,
                    )
                )
            ),
            tts=MagicMock(synthesize=AsyncMock(return_value=_make_wav())),
            verifier=_make_verifier(enrolled=False),
            orchestrator=orch,
            capture=_make_capture(chunks),
            player=MagicMock(play=AsyncMock()),
            silence_threshold=0.01,
            silence_seconds=0.08,
            max_capture_seconds=2.0,
            ptt_events=ptt_events,
        )

        task = asyncio.create_task(loop.run())
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        orch.process_text.assert_called_once()

    async def test_ptt_released_ends_capture_early(self) -> None:
        """PTT release stops capture as soon as VoiceLoop enters CAPTURING state
        (hold-to-talk: user pressed + released before loop detected the press)."""
        from jarvis_core.stt.base import Transcription

        ptt_events: asyncio.Queue[str] = asyncio.Queue()
        ptt_events.put_nowait("press")
        ptt_events.put_nowait("release")  # already released — capture stops after 1st chunk

        orch = _make_orchestrator()
        chunks = [_silence_chunk()] + [_loud_chunk()] * 100

        wakeword = MagicMock()
        wakeword.process_chunk = MagicMock(return_value=False)
        wakeword.reset = MagicMock()

        loop = VoiceLoop(
            wakeword=wakeword,
            stt=MagicMock(
                transcribe=AsyncMock(
                    return_value=Transcription(text="ok", segments=[], language="es", duration=1.0)
                )
            ),
            tts=MagicMock(synthesize=AsyncMock(return_value=_make_wav())),
            verifier=_make_verifier(enrolled=False),
            orchestrator=orch,
            capture=_make_capture(chunks),
            player=MagicMock(play=AsyncMock()),
            silence_threshold=0.01,
            silence_seconds=5.0,
            max_capture_seconds=100.0,
            ptt_events=ptt_events,
        )

        task = asyncio.create_task(loop.run())
        for _ in range(100):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        orch.process_text.assert_called_once()

    async def test_ptt_hold_to_talk_transcribes(self) -> None:
        """Normal hold-to-talk: press in queue, no release → ends via max_capture_seconds."""
        from jarvis_core.stt.base import Transcription

        ptt_events: asyncio.Queue[str] = asyncio.Queue()
        ptt_events.put_nowait("press")
        # no "release" queued — capture ends via max_capture_seconds

        orch = _make_orchestrator()
        # silence chunk for drain/listen, then loud chunks for capture.
        # max_capture_seconds=0.08 → 1 chunk limit → capture ends immediately.
        chunks = [_silence_chunk()] + [_loud_chunk()] * 50

        wakeword = MagicMock()
        wakeword.process_chunk = MagicMock(return_value=False)
        wakeword.reset = MagicMock()

        loop = VoiceLoop(
            wakeword=wakeword,
            stt=MagicMock(
                transcribe=AsyncMock(
                    return_value=Transcription(text="ok", segments=[], language="es", duration=1.0)
                )
            ),
            tts=MagicMock(synthesize=AsyncMock(return_value=_make_wav())),
            verifier=_make_verifier(enrolled=False),
            orchestrator=orch,
            capture=_make_capture(chunks),
            player=MagicMock(play=AsyncMock()),
            silence_threshold=0.01,
            silence_seconds=5.0,
            max_capture_seconds=0.08,  # 1 chunk → ends via duration limit
            ptt_events=ptt_events,
        )

        task = asyncio.create_task(loop.run())
        for _ in range(100):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        orch.process_text.assert_called_once()

    async def test_max_capture_duration_ends_capture(self) -> None:
        orch = _make_orchestrator()
        # All loud — VAD never fires, must hit max_capture_seconds limit.
        # max = 0.08 s → 1 chunk at 1280/16000 = 0.08 s per chunk
        loud_chunks = [_loud_chunk()] * 50
        chunks = [_silence_chunk(), *loud_chunks]

        loop = _make_loop(
            chunks,
            wake_fires_on=0,
            orchestrator=orch,
        )
        loop._max_capture_seconds = 0.08  # 1 chunk
        loop._silence_seconds = 100.0  # VAD disabled

        task = asyncio.create_task(loop.run())
        for _ in range(100):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        orch.process_text.assert_called_once()

    async def test_ptt_pressed_during_processing_captured(self) -> None:
        """PTT pressed while previous utterance is processing must not be lost.

        The VoiceLoop should detect the queued 'press' before draining and
        include the buffered audio as prefix — not return silence.
        """
        from jarvis_core.stt.base import Transcription

        ptt_events: asyncio.Queue[str] = asyncio.Queue()
        # Simulate: press queued (user pressed while loop was processing).
        ptt_events.put_nowait("press")
        ptt_events.put_nowait("release")  # also released (quick tap)

        orch = _make_orchestrator()

        # Build a capture whose _queue already contains loud chunks
        # (audio accumulated while processing was happening).
        cap = _make_capture([])  # no new chunks after the buffer
        # Pre-load the internal buffer with loud audio.
        for _ in range(5):
            cap._queue.put_nowait(_loud_chunk())

        wakeword = MagicMock()
        wakeword.process_chunk = MagicMock(return_value=False)
        wakeword.reset = MagicMock()

        loop = VoiceLoop(
            wakeword=wakeword,
            stt=MagicMock(
                transcribe=AsyncMock(
                    return_value=Transcription(
                        text="hola", segments=[], language="es", duration=1.0
                    )
                )
            ),
            tts=MagicMock(synthesize=AsyncMock(return_value=_make_wav())),
            verifier=_make_verifier(enrolled=False),
            orchestrator=orch,
            capture=cap,
            player=MagicMock(play=AsyncMock()),
            silence_threshold=0.01,
            silence_seconds=5.0,
            max_capture_seconds=10.0,
            ptt_events=ptt_events,
        )

        task = asyncio.create_task(loop.run())
        for _ in range(100):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        # Should have transcribed (not skipped due to silence).
        orch.process_text.assert_called_once()

    async def test_session_id_persisted_across_turns(self) -> None:
        orch = _make_orchestrator()
        orch.process_text.return_value.session_id = "session-xyz"

        n_silence = 25
        chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence
        loop = _make_loop(chunks, wake_fires_on=0, orchestrator=orch)

        assert loop._session_id is None

        task = asyncio.create_task(loop.run())
        for _ in range(50):
            await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

        assert loop._session_id == "session-xyz"


# ── text_sink mode ────────────────────────────────────────────────────────────


async def test_text_sink_receives_transcript_and_skips_orchestrator() -> None:
    """When text_sink is set, transcription is forwarded there; orchestrator is not called."""
    received: list[str] = []

    async def _sink(text: str) -> None:
        received.append(text)

    orch = _make_orchestrator()
    n_silence = 25
    chunks = [_silence_chunk()] + [_loud_chunk()] + [_silence_chunk()] * n_silence

    wakeword = MagicMock()
    call_count = [0]

    def _process_chunk(chunk: bytes) -> bool:
        result = call_count[0] == 0
        call_count[0] += 1
        return result

    wakeword.process_chunk = _process_chunk
    wakeword.reset = MagicMock()

    from jarvis_core.stt.base import Transcription, TranscriptionSegment

    stt = MagicMock()
    stt.transcribe = AsyncMock(
        return_value=Transcription(
            text="prueba de texto",
            segments=[
                TranscriptionSegment(text="prueba de texto", start=0.0, end=1.0, language="es")
            ],
            language="es",
            duration=1.0,
        )
    )
    player = MagicMock()
    player.play = AsyncMock()
    capture = _make_capture(chunks)

    loop = VoiceLoop(
        wakeword=wakeword,
        stt=stt,
        capture=capture,
        player=player,
        text_sink=_sink,
        silence_threshold=0.01,
        silence_seconds=0.08,
        max_capture_seconds=2.0,
    )

    task = asyncio.create_task(loop.run())
    for _ in range(100):
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert received == ["prueba de texto"]
    orch.process_text.assert_not_called()


# ── inhibit_listening ─────────────────────────────────────────────────────────


async def test_inhibit_raises_threshold_but_loud_speech_barges_in() -> None:
    """When inhibit_listening is set (TTS playing), the VAD threshold is
    raised 3x so quiet leakage cannot trigger — but deliberate, loud user
    speech still does (barge-in semantics).
    """
    received: list[str] = []

    async def _sink(text: str) -> None:
        received.append(text)

    inhibit = asyncio.Event()
    inhibit.set()

    wakeword = MagicMock()
    wakeword.process_chunk = MagicMock(return_value=False)
    wakeword.reset = MagicMock()

    from jarvis_core.stt.base import Transcription

    stt = MagicMock()
    stt.transcribe = AsyncMock(
        return_value=Transcription(text="barge-in", segments=[], language="es", duration=1.0)
    )
    player = MagicMock()
    player.play = AsyncMock()

    chunks = [_loud_chunk()] * 30  # RMS ≈ 0.49 — easily above 3x threshold.
    capture = _make_capture(chunks)

    loop = VoiceLoop(
        wakeword=wakeword,
        stt=stt,
        capture=capture,
        player=player,
        text_sink=_sink,
        silence_threshold=0.01,
        silence_seconds=0.08,
        max_capture_seconds=2.0,
        vad_trigger=True,
        vad_threshold=0.02,
        inhibit_listening=inhibit,
    )

    task = asyncio.create_task(loop.run())
    for _ in range(100):
        await asyncio.sleep(0)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task

    # Loud speech during inhibit still reaches the sink (barge-in).
    assert received == ["barge-in"]


async def test_inhibit_blocks_quiet_leakage() -> None:
    """Quiet audio just above the normal threshold (but below 3x) should NOT
    trigger while inhibit_listening is set — that is the acoustic-feedback
    rejection.
    """
    received: list[str] = []

    async def _sink(text: str) -> None:
        received.append(text)

    inhibit = asyncio.Event()
    inhibit.set()

    wakeword = MagicMock()
    wakeword.process_chunk = MagicMock(return_value=False)
    wakeword.reset = MagicMock()

    stt = MagicMock()
    stt.transcribe = AsyncMock()
    player = MagicMock()
    player.play = AsyncMock()

    # Amplitude 1000 → RMS ≈ 0.031: above normal 0.02 threshold, below the
    # raised 0.06 barge-in threshold. Simulates TTS leaking back into the mic.
    n = 1_280
    leaky = struct.pack(f"<{n}h", *([1000] * n))
    chunks = [leaky] * 50
    capture = _make_capture(chunks)

    loop = VoiceLoop(
        wakeword=wakeword,
        stt=stt,
        capture=capture,
        player=player,
        text_sink=_sink,
        silence_threshold=0.01,
        silence_seconds=0.08,
        max_capture_seconds=2.0,
        vad_trigger=True,
        vad_threshold=0.02,
        inhibit_listening=inhibit,
    )

    task = asyncio.create_task(loop.run())
    for _ in range(150):
        await asyncio.sleep(0)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task

    assert received == []


async def test_inhibit_not_set_does_not_block_trigger() -> None:
    """An inhibit_listening event that is NOT set has zero effect on normal triggering."""
    received: list[str] = []

    async def _sink(text: str) -> None:
        received.append(text)

    inhibit = asyncio.Event()
    # inhibit is NOT set — should behave exactly like no inhibit

    wakeword = MagicMock()
    wakeword.process_chunk = MagicMock(return_value=False)
    wakeword.reset = MagicMock()

    from jarvis_core.stt.base import Transcription

    stt = MagicMock()
    stt.transcribe = AsyncMock(
        return_value=Transcription(text="hola", segments=[], language="es", duration=1.0)
    )
    player = MagicMock()
    player.play = AsyncMock()

    n_silence = 25
    chunks = [_loud_chunk()] * 10 + [_silence_chunk()] * n_silence
    capture = _make_capture(chunks)

    loop = VoiceLoop(
        wakeword=wakeword,
        stt=stt,
        capture=capture,
        player=player,
        text_sink=_sink,
        silence_threshold=0.01,
        silence_seconds=0.08,
        max_capture_seconds=2.0,
        vad_trigger=True,
        vad_threshold=0.02,
        inhibit_listening=inhibit,
    )

    task = asyncio.create_task(loop.run())
    for _ in range(100):
        await asyncio.sleep(0)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task

    # VAD should have fired since inhibit was never set.
    assert received == ["hola"]


# ── Silero VAD endpointing (KI-34 Fase C) ─────────────────────────────────────


class TestSileroEndpointing:
    def _make_vad(self, probs: list[float]) -> MagicMock:
        vad = MagicMock()
        it = iter(probs)
        vad.probability = MagicMock(side_effect=lambda _c: next(it, 0.0))
        vad.reset = MagicMock()
        return vad

    def test_chunk_is_silent_uses_vad_probability(self) -> None:
        loop = _make_loop([])
        loop._vad = self._make_vad([0.9, 0.1])
        loop._vad_speech_threshold = 0.5
        # A silent chunk with high speech prob is NOT silent (RMS would say it is)…
        assert not loop._chunk_is_silent(_silence_chunk())
        # …and a loud chunk with low speech prob IS silent (e.g. steady noise).
        assert loop._chunk_is_silent(_loud_chunk())

    def test_vad_error_falls_back_to_rms_permanently(self) -> None:
        loop = _make_loop([])
        vad = MagicMock()
        vad.probability = MagicMock(side_effect=RuntimeError("onnx exploded"))
        loop._vad = vad
        # RMS takes over for this chunk and the VAD is disabled for the rest.
        assert loop._chunk_is_silent(_silence_chunk())
        assert loop._vad is None
        assert not loop._chunk_is_silent(_loud_chunk())

    async def test_capture_ends_on_vad_silence_and_resets_per_utterance(self) -> None:
        # All chunks are loud (RMS would never close the turn); Silero says
        # speech for 3 chunks then silence — the capture must end via VAD.
        loop = _make_loop([_loud_chunk()] * 30)
        vad = self._make_vad([0.9, 0.9, 0.9] + [0.05] * 30)
        loop._vad = vad
        loop._vad_speech_threshold = 0.5

        audio = await loop._capture_utterance()

        vad.reset.assert_called_once()
        # 4 chunks captured: 3 speech + 1 silent (silence_needed = 1).
        assert len(audio) == 44 + 4 * 1_280 * 2

    async def test_capture_primes_vad_with_prefix_chunks(self) -> None:
        loop = _make_loop([_loud_chunk()] * 30)
        vad = self._make_vad([0.9, 0.05, 0.05])
        loop._vad = vad
        loop._vad_speech_threshold = 0.5

        await loop._capture_utterance(prefix_chunks=[_loud_chunk()])

        # First probability() call was the prefix chunk (priming), before any
        # in-loop read.
        assert vad.probability.call_count >= 2


# ── Smart Turn early endpointing (KI-34 Fase C.2) ─────────────────────────────


class TestSmartTurnEndpointing:
    """probe fires after turn_probe_seconds of silence; silence_seconds stays
    as fallback when the model says the speaker is still mid-thought."""

    def _configure(self, loop: VoiceLoop, probs: list[float]) -> MagicMock:
        turn = MagicMock()
        it = iter(probs)
        turn.probability = MagicMock(side_effect=lambda _pcm: next(it, 0.0))
        loop._turn = turn
        loop._turn_probe_seconds = 0.16  # 2 chunks of 80 ms
        loop._turn_threshold = 0.5
        loop._turn_min_audio = 0.0  # guard off — tests below enable it explicitly
        loop._silence_seconds = 0.4  # fallback: 5 chunks
        return turn

    async def test_turn_complete_closes_early(self) -> None:
        loop = _make_loop([_loud_chunk()] * 3 + [_silence_chunk()] * 30)
        turn = self._configure(loop, probs=[0.9])

        audio = await loop._capture_utterance()

        turn.probability.assert_called_once()
        # 3 speech + 2 silent chunks (probe point) — not 3 + 5 (fallback).
        assert len(audio) == 44 + 5 * 1_280 * 2

    async def test_turn_incomplete_waits_for_fallback(self) -> None:
        loop = _make_loop([_loud_chunk()] * 3 + [_silence_chunk()] * 30)
        turn = self._configure(loop, probs=[0.1])

        audio = await loop._capture_utterance()

        turn.probability.assert_called_once()  # probe fires once per pause
        # Fallback: 3 speech + 5 silent chunks.
        assert len(audio) == 44 + 8 * 1_280 * 2

    async def test_probe_refires_after_speech_resumes(self) -> None:
        # speech, pause (incomplete), speech again, pause (complete).
        chunks = (
            [_loud_chunk()] * 3
            + [_silence_chunk()] * 3
            + [_loud_chunk()] * 2
            + [_silence_chunk()] * 30
        )
        loop = _make_loop(chunks)
        turn = self._configure(loop, probs=[0.1, 0.9])
        loop._silence_seconds = 0.4

        await loop._capture_utterance()

        assert turn.probability.call_count == 2

    async def test_turn_error_disables_detector_and_falls_back(self) -> None:
        loop = _make_loop([_loud_chunk()] * 3 + [_silence_chunk()] * 30)
        turn = MagicMock()
        turn.probability = MagicMock(side_effect=RuntimeError("onnx exploded"))
        loop._turn = turn
        loop._turn_probe_seconds = 0.16
        loop._silence_seconds = 0.4

        audio = await loop._capture_utterance()

        assert loop._turn is None
        # Capture still ends via the fallback silence window.
        assert len(audio) == 44 + 8 * 1_280 * 2

    async def test_short_audio_does_not_close_early_even_if_p_high(self) -> None:
        """Guard: the prosody model gives P=0.9+ on 0.5-1.0s utterances where
        the speaker hasn't finished (live: half of early closes clipped speech).
        Audio shorter than turn_min_audio must wait the fallback silence,
        not close early — even when the model is "confident"."""
        # 3 loud chunks = 0.24s of speech — well under the 1.5s guard.
        loop = _make_loop([_loud_chunk()] * 3 + [_silence_chunk()] * 30)
        turn = self._configure(loop, probs=[0.98])
        loop._turn_min_audio = 1.5

        audio = await loop._capture_utterance()

        turn.probability.assert_called_once()  # probe fired
        # Did NOT close early — waited the full fallback: 3 speech + 5 silent.
        assert len(audio) == 44 + 8 * 1_280 * 2

    async def test_long_audio_closes_early_when_p_high(self) -> None:
        """Above the turn_min_audio guard, a confident P still closes early —
        the guard only protects short utterances, not all early closes."""
        # 20 loud chunks = 1.6s of speech — above the 1.5s guard.
        loop = _make_loop([_loud_chunk()] * 20 + [_silence_chunk()] * 30)
        turn = self._configure(loop, probs=[0.95])
        loop._turn_min_audio = 1.5

        audio = await loop._capture_utterance()

        turn.probability.assert_called_once()
        # Closed early: 20 speech + 2 silent (probe point), not 20 + 5.
        assert len(audio) == 44 + 22 * 1_280 * 2

    async def test_min_audio_zero_disables_guard(self) -> None:
        """turn_min_audio=0 turns the guard off — short audio closes early
        again (back to the pre-guard behaviour)."""
        loop = _make_loop([_loud_chunk()] * 3 + [_silence_chunk()] * 30)
        self._configure(loop, probs=[0.9])
        loop._turn_min_audio = 0.0

        audio = await loop._capture_utterance()

        # Guard off → closed early: 3 speech + 2 silent (probe point).
        assert len(audio) == 44 + 5 * 1_280 * 2


async def test_last_speech_end_recorded_for_e2e_probe() -> None:
    """After a capture, last_speech_end holds a monotonic stamp ≈ capture end
    minus the trailing silence — the anchor the TUI's e2e latency probe
    (lever #0) reads through the text_sink boundary."""
    loop = _make_loop([_loud_chunk()] * 3 + [_silence_chunk()] * 30)

    assert loop.last_speech_end is None  # untouched before the first capture
    before = time.monotonic()
    await loop._capture_utterance()
    after = time.monotonic()

    assert loop.last_speech_end is not None
    assert loop.last_speech_end <= after
    # The stamp backdates capture-end by the trailing silence, so it may
    # precede `before` by at most the silence window (plus scheduling slack).
    assert loop.last_speech_end >= before - loop._silence_seconds - 0.05
