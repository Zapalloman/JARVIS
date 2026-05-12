"""Voice loop — the main state machine connecting all Phase 2 components.

States:
    LISTENING  → watching for wake word or PTT press.
    CAPTURING  → accumulating utterance audio until silence or PTT release.
    PROCESSING → STT → speaker verification → orchestrator.
    SPEAKING   → TTS synthesis + playback.

The loop runs until cancelled (e.g. SIGINT). Each state transition is
explicit so tests can inspect ``VoiceLoop.state`` directly.
"""

from __future__ import annotations

import asyncio
import enum
import logging
from collections.abc import Awaitable, Callable

import numpy as np
from jarvis_core.orchestrator import Orchestrator
from jarvis_core.speaker.base import SpeakerVerifier
from jarvis_core.stt.base import STTEngine
from jarvis_core.tts.base import TTSEngine
from jarvis_core.wakeword.base import WakeWordDetector

from .capture import MicCapture, pcm_to_wav
from .player import AudioPlayer

log = logging.getLogger(__name__)

_MAX_FAILURES_BEFORE_DROP = 2


class LoopState(str, enum.Enum):
    LISTENING = "listening"
    CAPTURING = "capturing"
    PROCESSING = "processing"
    SPEAKING = "speaking"


def _rms(chunk: bytes) -> float:
    """Root-mean-square energy of an int16 PCM chunk, normalised to [0, 1]."""
    if not chunk:
        return 0.0
    arr = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32_768.0
    return float(np.sqrt(np.mean(arr**2)))


class VoiceLoop:
    """Wires wake-word → STT → speaker ID → orchestrator → TTS in a loop.

    Args:
        wakeword:          Wake-word detector (Phase 2.3).
        stt:               Speech-to-text engine (Phase 2.1).
        tts:               Text-to-speech engine (Phase 2.2).
        verifier:          Speaker verifier (Phase 2.4).
        orchestrator:      Brain orchestrator (Phase 1.6).
        capture:           Mic capture (this phase).
        player:            Audio player (this phase).
        silence_threshold: RMS below which a chunk counts as silent.
        silence_seconds:   Sustained silence seconds to end an utterance.
        max_capture_seconds: Hard cap on utterance length.
        ptt_pressed:       Optional asyncio.Event set when PTT key is held.
        ptt_released:      Optional asyncio.Event set when PTT key is released.
        session_id:        Resume a prior memory session; None = create new.
    """

    def __init__(
        self,
        *,
        wakeword: WakeWordDetector,
        stt: STTEngine,
        tts: TTSEngine | None = None,
        verifier: SpeakerVerifier | None = None,
        orchestrator: Orchestrator | None = None,
        capture: MicCapture,
        player: AudioPlayer,
        silence_threshold: float = 0.01,
        silence_seconds: float = 1.5,
        max_capture_seconds: float = 30.0,
        ptt_pressed: asyncio.Event | None = None,
        ptt_released: asyncio.Event | None = None,
        session_id: str | None = None,
        text_sink: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self._wakeword = wakeword
        self._stt = stt
        self._tts = tts
        self._verifier = verifier
        self._orchestrator = orchestrator
        self._capture = capture
        self._player = player
        self._silence_threshold = silence_threshold
        self._silence_seconds = silence_seconds
        self._max_capture_seconds = max_capture_seconds
        self._ptt_pressed = ptt_pressed
        self._ptt_released = ptt_released
        self._session_id = session_id
        self._text_sink = text_sink
        self.state = LoopState.LISTENING

    # ── main loop ─────────────────────────────────────────────────────────────

    async def run(self) -> None:
        """Run the voice loop until the task is cancelled."""
        log.info("Voice loop started")
        while True:
            await self._drain_and_listen()

    async def _drain_and_listen(self) -> None:
        """Drain stale audio, then listen until triggered."""
        await self._capture.drain()
        self.state = LoopState.LISTENING

        # Inner loop: feed chunks to wake word until triggered.
        while True:
            chunk = await self._capture.read_chunk()
            wake = self._wakeword.process_chunk(chunk)
            ptt = self._ptt_pressed is not None and self._ptt_pressed.is_set()

            if wake or ptt:
                log.info("Triggered (wake=%s ptt=%s)", wake, ptt)
                self._wakeword.reset()
                if self._ptt_pressed is not None:
                    self._ptt_pressed.clear()
                break

        # Capture, process, speak — then the outer loop drains and repeats.
        self.state = LoopState.CAPTURING
        audio = await self._capture_utterance()

        self.state = LoopState.PROCESSING
        await self._handle_utterance(audio)

    # ── capture ───────────────────────────────────────────────────────────────

    async def _capture_utterance(self) -> bytes:
        """Accumulate audio until VAD silence, PTT release, or max duration."""
        chunks: list[bytes] = []
        chunk_dur = self._capture.chunk_samples / self._capture.sample_rate
        silence_needed = int(self._silence_seconds / chunk_dur)
        max_chunks = int(self._max_capture_seconds / chunk_dur)
        silent_streak = 0

        while len(chunks) < max_chunks:
            chunk = await self._capture.read_chunk()
            chunks.append(chunk)

            # PTT-release: minimum 1 chunk captured before honouring release.
            if self._ptt_released is not None and self._ptt_released.is_set():
                self._ptt_released.clear()
                log.debug("PTT released — ending capture")
                break

            if _rms(chunk) < self._silence_threshold:
                silent_streak += 1
                if silent_streak >= silence_needed:
                    log.debug("VAD silence — ending capture")
                    break
            else:
                silent_streak = 0

        raw = b"".join(chunks)
        return pcm_to_wav(raw, self._capture.sample_rate)

    # ── process + speak ───────────────────────────────────────────────────────

    async def _handle_utterance(self, wav: bytes) -> None:
        """Speaker verification → STT → orchestrator → TTS → playback."""

        # Speaker verification gate (only if a verifier is configured and enrolled).
        if self._verifier is not None and self._verifier.is_enrolled:
            try:
                result = await self._verifier.verify(wav)
            except Exception:
                log.exception("Speaker verification error — dropping utterance")
                return

            if not result.accepted:
                log.warning(
                    "Speaker rejected (score=%.3f consecutive_failures=%d)",
                    result.score,
                    self._verifier.consecutive_failures,
                )
                if self._verifier.consecutive_failures >= _MAX_FAILURES_BEFORE_DROP:
                    log.warning("Exceeded failure limit — dropping utterance")
                return

        # STT.
        try:
            transcription = await self._stt.transcribe(wav)
        except Exception:
            log.exception("STT failed — dropping utterance")
            return

        text = transcription.text.strip()
        if not text:
            log.debug("Empty transcription — skipping")
            return
        log.info("Transcribed: %r", text)

        # If a text_sink is registered (e.g. TUI), hand off the transcript and return.
        # The caller handles orchestrator routing + TTS on its side.
        if self._text_sink is not None:
            await self._text_sink(text)
            return

        if self._orchestrator is None:
            log.warning("No orchestrator and no text_sink — dropping utterance")
            return

        # Orchestrator.
        try:
            resp = await self._orchestrator.process_text(text, session_id=self._session_id)
        except Exception:
            log.exception("Orchestrator failed — dropping utterance")
            return

        # Persist session id for the next turn.
        self._session_id = resp.session_id
        reply = resp.immediate.strip()
        if not reply:
            return

        if self._tts is None:
            return

        # TTS + playback.
        self.state = LoopState.SPEAKING
        lang = (transcription.language or "es")[:2]
        try:
            wav_reply = await self._tts.synthesize(reply, language=lang)
            await self._player.play(wav_reply)
        except Exception:
            log.exception("TTS/playback failed")
