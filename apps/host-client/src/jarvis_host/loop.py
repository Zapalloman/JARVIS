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
import time
from collections.abc import Awaitable, Callable

import numpy as np
from jarvis_core.orchestrator import Orchestrator
from jarvis_core.speaker.base import SpeakerVerifier
from jarvis_core.stt.base import STTEngine
from jarvis_core.tts.base import TTSEngine
from jarvis_core.wakeword.base import WakeWordDetector

from .capture import MicCapture, pcm_to_wav
from .player import AudioPlayer
from .turn import SmartTurnDetector
from .vad import SileroVAD

log = logging.getLogger(__name__)

_MAX_FAILURES_BEFORE_DROP = 2


class LoopState(enum.StrEnum):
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
        vad:               Optional Silero VAD; when set, end-of-utterance is
                           decided by speech probability instead of RMS (which
                           cuts soft speech and never closes on noisy rooms).
                           On any VAD error the loop falls back to RMS.
        vad_speech_threshold: Silero probability below which a chunk is silent.
        turn_detector:     Optional Smart Turn v3; when set, a short pause
                           (turn_probe_seconds) triggers a prosody check that
                           can close the turn early — silence_seconds remains
                           the fallback for "still thinking" pauses.
        turn_probe_seconds: Pause length that triggers the Smart Turn probe.
        turn_threshold:    P(turn complete) needed to close the turn early.
        turn_min_audio:    Minimum captured-audio seconds before Smart Turn may
                           close early. The prosody model is noisy on short
                           audio (P=0.9+ on 0.5-1.0s where the speaker hasn't
                           finished); this guard forces short utterances to
                           wait the full silence_seconds fallback. 0 disables.
        max_capture_seconds: Hard cap on utterance length.
        ptt_events:        Queue[str] carrying "press"/"release" tokens for PTT.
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
        ptt_events: asyncio.Queue[str] | None = None,
        session_id: str | None = None,
        text_sink: Callable[[str], Awaitable[None]] | None = None,
        vad_trigger: bool = False,
        vad_threshold: float = 0.02,
        inhibit_listening: asyncio.Event | None = None,
        stt_language: str | None = "es",
        vad: SileroVAD | None = None,
        vad_speech_threshold: float = 0.5,
        turn_detector: SmartTurnDetector | None = None,
        turn_probe_seconds: float = 0.24,
        turn_threshold: float = 0.5,
        turn_min_audio: float = 1.5,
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
        self._ptt_events = ptt_events
        self._session_id = session_id
        self._text_sink = text_sink
        self._vad_trigger = vad_trigger
        self._vad_threshold = vad_threshold
        self._inhibit_listening = inhibit_listening
        self._stt_language = stt_language or None
        self._vad = vad
        self._vad_speech_threshold = vad_speech_threshold
        self._turn = turn_detector
        self._turn_probe_seconds = turn_probe_seconds
        self._turn_threshold = turn_threshold
        self._turn_min_audio = turn_min_audio
        self.state = LoopState.LISTENING
        self._wakeword_broken = False
        # Monotonic timestamp of the end of user speech for the last captured
        # utterance (capture end minus the trailing silence). Public: the TUI's
        # end-to-end latency probe (lever #0) anchors on it to span
        # speech-end → transcript → first LLM token → first TTS audio.
        self.last_speech_end: float | None = None

    # ── main loop ─────────────────────────────────────────────────────────────

    async def run(self) -> None:
        """Run the voice loop until the task is cancelled."""
        log.info("Voice loop started (vad_trigger=%s)", self._vad_trigger)
        while True:
            await self._drain_and_listen()

    async def _drain_and_listen(self) -> None:
        """Drain stale audio, then listen until triggered."""
        # Before draining, check whether PTT was pressed while we were processing
        # the previous utterance and the capture buffer also has audio.  If so,
        # skip the drain and fast-track to CAPTURING with the buffered audio.
        # We drain the event queue into a list to inspect it without reordering.
        fast_track = False
        prefix_from_buffer: list[bytes] = []
        if self._ptt_events is not None:
            pending: list[str] = []
            while True:
                try:
                    pending.append(self._ptt_events.get_nowait())
                except asyncio.QueueEmpty:
                    break

            if pending and pending[0] == "press":
                audio_buf = self._capture.pop_buffered()
                if audio_buf:
                    # Press + audio in buffer: fast-track.  Keep remaining events
                    # (e.g. a "release") in the queue for _capture_utterance.
                    fast_track = True
                    prefix_from_buffer = audio_buf
                    for e in pending[1:]:
                        self._ptt_events.put_nowait(e)
                    log.info(
                        "PTT pressed during processing — fast-tracking (%d buffered chunks)",
                        len(prefix_from_buffer),
                    )
                else:
                    # Press found but no buffered audio yet — put everything back.
                    for e in pending:
                        self._ptt_events.put_nowait(e)
            else:
                # No press (or other token): put everything back.
                for e in pending:
                    self._ptt_events.put_nowait(e)

        if not fast_track:
            log.info("Voice loop cycle start — draining stale audio")
            await self._capture.drain()

        self.state = LoopState.LISTENING

        if fast_track:
            # User pressed and spoke during the last processing cycle.
            trigger_chunks = prefix_from_buffer
            self._wakeword.reset()
        else:
            log.info("Listening for speech…")
            # Inner loop: feed chunks to wake word / VAD until triggered.
            trigger_chunks = []
            vad_streak = 0
            vad_confirm = 3  # Require N consecutive loud chunks to avoid noise spikes.
            while True:
                chunk = await self._capture.read_chunk()

                wake = False
                if not self._wakeword_broken:
                    try:
                        wake = self._wakeword.process_chunk(chunk)
                    except Exception:
                        log.exception("Wake-word detector failed — falling back to PTT/VAD")
                        self._wakeword_broken = True

                ptt = False
                if self._ptt_events is not None:
                    try:
                        evt = self._ptt_events.get_nowait()
                        if evt == "press":
                            ptt = True
                        # discard "release" tokens that arrive while LISTENING
                    except asyncio.QueueEmpty:
                        pass

                # VAD trigger: require N consecutive chunks above threshold.
                # While TTS is playing (inhibit_listening set), use a much
                # higher threshold so only deliberate user speech can barge in
                # — leakage from headphones / nearby speakers should not.
                tts_playing = (
                    self._inhibit_listening is not None and self._inhibit_listening.is_set()
                )
                effective_threshold = (
                    self._vad_threshold * 3.0 if tts_playing else self._vad_threshold
                )
                vad = False
                if self._vad_trigger:
                    if _rms(chunk) >= effective_threshold:
                        vad_streak += 1
                        trigger_chunks.append(chunk)
                        if vad_streak >= vad_confirm:
                            vad = True
                    else:
                        vad_streak = 0
                        trigger_chunks.clear()

                if wake or ptt or vad:
                    log.info(
                        "Triggered (wake=%s ptt=%s vad=%s barge_in=%s)",
                        wake,
                        ptt,
                        vad,
                        tts_playing,
                    )
                    self._wakeword.reset()
                    break

        # Capture, process, speak — then the outer loop drains and repeats.
        self.state = LoopState.CAPTURING
        log.info("Capturing utterance…")
        audio = await self._capture_utterance(
            prefix_chunks=trigger_chunks if trigger_chunks else None,
        )

        self.state = LoopState.PROCESSING
        log.info("Processing utterance (%d bytes)…", len(audio))

        # Quick energy check: if the captured audio is mostly silence, skip STT.
        raw_pcm = audio[44:]  # skip WAV header
        if raw_pcm:
            arr = np.frombuffer(raw_pcm, dtype=np.int16).astype(np.float32) / 32_768.0
            energy = float(np.sqrt(np.mean(arr**2)))
            log.info("Audio energy: %.4f (threshold %.4f)", energy, self._silence_threshold)
            if energy < self._silence_threshold:
                log.info("Captured audio is silence — skipping STT")
                if self._text_sink is not None:
                    await self._text_sink("__status__:warn:audio silencioso (sin voz detectada)")
                return

        await self._handle_utterance(audio)
        log.info("Utterance handled — cycling back")

    # ── capture ───────────────────────────────────────────────────────────────

    def _chunk_is_silent(self, chunk: bytes) -> bool:
        """Endpointing decision for one chunk: Silero probability, RMS fallback."""
        if self._vad is not None:
            try:
                return self._vad.probability(chunk) < self._vad_speech_threshold
            except Exception:
                log.exception("Silero VAD failed — falling back to RMS endpointing")
                self._vad = None
        return _rms(chunk) < self._silence_threshold

    async def _capture_utterance(self, *, prefix_chunks: list[bytes] | None = None) -> bytes:
        """Accumulate audio until VAD silence, PTT release, or max duration."""
        chunks: list[bytes] = list(prefix_chunks) if prefix_chunks else []

        chunk_dur = self._capture.chunk_samples / self._capture.sample_rate
        silence_needed = int(self._silence_seconds / chunk_dur)
        max_chunks = int(self._max_capture_seconds / chunk_dur)
        # Smart Turn probe point: a short pause where the prosody model gets to
        # close the turn early; the full silence_seconds stays as fallback.
        probe_needed = max(1, int(self._turn_probe_seconds / chunk_dur))
        silent_streak = 0

        # Fresh utterance: drop VAD state from the previous turn, then prime
        # the model's context with the trigger audio so the first in-loop
        # windows see continuous speech, not a cold start.
        if self._vad is not None:
            try:
                self._vad.reset()
                for c in chunks:
                    self._vad.probability(c)
            except Exception:
                log.exception("Silero VAD failed — falling back to RMS endpointing")
                self._vad = None

        while len(chunks) < max_chunks:
            # PTT-release: check before blocking read so a pre-queued release
            # (user already released while processing) doesn't stall on read.
            # Guard: require at least 1 chunk so we always capture something.
            if self._ptt_events is not None and chunks:
                try:
                    evt = self._ptt_events.get_nowait()
                    if evt == "release":
                        # Drain any remaining audio so fast speech isn't truncated.
                        chunks.extend(self._capture.pop_buffered())
                        log.debug(
                            "PTT released (pre-read) — ending capture (%d total chunks)",
                            len(chunks),
                        )
                        break
                    # discard stale "press" tokens that arrive during CAPTURING
                except asyncio.QueueEmpty:
                    pass

            chunk = await self._capture.read_chunk()
            chunks.append(chunk)

            # PTT-release: also check after reading (handles release during read).
            if self._ptt_events is not None:
                try:
                    evt = self._ptt_events.get_nowait()
                    if evt == "release":
                        # Drain any remaining audio so fast speech isn't truncated.
                        chunks.extend(self._capture.pop_buffered())
                        log.debug("PTT released — ending capture (%d total chunks)", len(chunks))
                        break
                    # discard stale "press" tokens that arrive during CAPTURING
                except asyncio.QueueEmpty:
                    pass

            if self._chunk_is_silent(chunk):
                silent_streak += 1
                if (
                    self._turn is not None
                    and silent_streak == probe_needed
                    and probe_needed < silence_needed
                ):
                    try:
                        t_probe = time.monotonic()
                        prob = self._turn.probability(b"".join(chunks))
                        complete = prob >= self._turn_threshold
                        # Guard: the prosody model is noisy on short audio — it
                        # gives P=0.9+ on 0.5-1.0s utterances where the speaker
                        # hasn't finished (live: half of early closes clipped
                        # speech). Force short utterances to wait the full
                        # silence_seconds fallback instead of being clipped.
                        audio_dur = len(chunks) * chunk_dur
                        clipped_by_guard = (
                            complete
                            and self._turn_min_audio > 0
                            and audio_dur < self._turn_min_audio
                        )
                        if clipped_by_guard:
                            log.info(
                                "TURN p=%.2f at %.2fs pause (probe %.0f ms) — "
                                "audio %.2fs < min %.2fs, waiting for fallback silence",
                                prob,
                                self._turn_probe_seconds,
                                (time.monotonic() - t_probe) * 1000,
                                audio_dur,
                                self._turn_min_audio,
                            )
                        else:
                            log.info(
                                "TURN p=%.2f at %.2fs pause (probe %.0f ms) — %s",
                                prob,
                                self._turn_probe_seconds,
                                (time.monotonic() - t_probe) * 1000,
                                "closing early" if complete else "waiting for fallback silence",
                            )
                        if complete and not clipped_by_guard:
                            break
                    except Exception:
                        log.exception("Smart Turn failed — disabling for this session")
                        self._turn = None
                if silent_streak >= silence_needed:
                    log.debug("VAD silence — ending capture")
                    break
            else:
                silent_streak = 0

        # Speech actually ended one trailing-silence window before capture did
        # (zero on PTT release / max-capture cuts mid-speech).
        self.last_speech_end = time.monotonic() - silent_streak * chunk_dur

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

        # STT — pass language hint so short utterances ("hola", "qué hora es")
        # don't get auto-detected as English and hallucinated.
        # Instrument STT latency vs audio length (Fase C lever #0 — voice-stack-2026):
        # tells us if STT is a real bottleneck or if the cost is endpointing/LLM.
        audio_secs = max(0.0, (len(wav) - 44) / (self._capture.sample_rate * 2))
        t_stt = time.monotonic()
        try:
            transcription = await self._stt.transcribe(wav, language=self._stt_language)
        except Exception as exc:
            log.exception("STT failed — dropping utterance")
            if self._text_sink is not None:
                await self._text_sink(f"__status__:error:STT falló: {exc}")
            return
        stt_secs = time.monotonic() - t_stt
        log.info(
            "TIMING stt=%.2fs audio=%.2fs (%.1fx realtime) endpoint_wait=%.2fs endpoint=%s",
            stt_secs,
            audio_secs,
            (audio_secs / stt_secs) if stt_secs > 0 else 0.0,
            self._silence_seconds,
            "silero" if self._vad is not None else "rms",
        )

        text = transcription.text.strip()
        if not text:
            log.info("Empty transcription — skipping")
            if self._text_sink is not None:
                await self._text_sink("__status__:warn:sin transcripción (Groq devolvió vacío)")
            return
        # Drop Whisper silence-hallucinations before they reach the
        # orchestrator. Two guards: (1) a confidence gate on the model's own
        # no_speech_prob / avg_logprob — phrase-independent, kills the whole
        # class; (2) the known-phrase deny-list as a cheap backstop. Without
        # these every silent recording becomes a wasted LLM turn.
        from jarvis_host.transcript_filter import is_low_confidence, is_whisper_hallucination

        # Worst-confidence segment drives the decision (any non-speech segment
        # is enough to distrust the utterance). Logged so thresholds can be
        # tuned from real data later.
        worst_nsp = max(
            (s.no_speech_prob for s in transcription.segments if s.no_speech_prob is not None),
            default=None,
        )
        worst_logprob = min(
            (s.avg_logprob for s in transcription.segments if s.avg_logprob is not None),
            default=None,
        )
        log.info(
            "STT confidence: no_speech_prob=%s avg_logprob=%s text=%r",
            f"{worst_nsp:.2f}" if worst_nsp is not None else "—",
            f"{worst_logprob:.2f}" if worst_logprob is not None else "—",
            text[:60],
        )
        if is_low_confidence(worst_nsp, worst_logprob) or is_whisper_hallucination(text):
            log.info("Dropping low-confidence/hallucinated transcription: %r", text[:60])
            if self._text_sink is not None:
                await self._text_sink(
                    "__status__:warn:transcripción descartada (silencio detectado)"
                )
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
