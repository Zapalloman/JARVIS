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
from typing import TYPE_CHECKING

import numpy as np
from jarvis_core.orchestrator import Orchestrator
from jarvis_core.speaker.base import SpeakerVerifier
from jarvis_core.stt.base import STTEngine
from jarvis_core.tts.base import TTSEngine
from jarvis_core.wakeword.base import WakeWordDetector

from .capture import MicCapture, pcm_to_wav
from .player import AudioPlayer

if TYPE_CHECKING:
    from typing import Protocol

    class SpeechDetector(Protocol):
        """A VAD that yields a per-chunk speech probability (e.g. SileroVAD).

        Kept structural so ``loop.py`` stays testable without onnxruntime.
        """

        def speech_probability(self, chunk: bytes) -> float: ...

        def reset(self) -> None: ...

    class TurnDetector(Protocol):
        """A semantic end-of-turn model (e.g. SmartTurnV3).

        Given the utterance PCM so far, returns P(turn complete). Structural so
        ``loop.py`` stays testable without onnxruntime.
        """

        def completion_probability(self, pcm: bytes) -> float: ...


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
        silence_threshold: RMS below which a chunk counts as silent (fallback
                           endpointer when ``vad`` is absent/unavailable).
        silence_seconds:   Sustained silence seconds to end an utterance (applies
                           to both the RMS and Silero-VAD endpointers).
        max_capture_seconds: Hard cap on utterance length.
        ptt_events:        Queue[str] carrying "press"/"release" tokens for PTT.
        session_id:        Resume a prior memory session; None = create new.
        vad:               Optional Silero VAD; when present, end-of-turn is
                           decided by speech probability instead of RMS energy
                           (Fase C — stops cutting words on soft speech/pauses).
        vad_speech_threshold: Speech probability below which a chunk is silence.
        turn:              Optional Smart Turn v3 semantic end-of-turn model
                           (Fase C paso 2). Layered on top of the silence
                           detector: on a short candidate pause it judges whether
                           the utterance is semantically complete, ending early
                           when it is and holding through hesitation pauses when
                           it isn't. Falls back to the silence window if absent.
        turn_completion_threshold: P(complete) at/above which the turn ends.
        turn_eval_seconds: Candidate-silence duration before consulting the turn
                           detector (earliest possible endpoint when complete).
        turn_max_silence_seconds: Absolute cap on trailing silence while the turn
                           detector keeps judging the turn incomplete.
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
        vad: SpeechDetector | None = None,
        vad_speech_threshold: float = 0.5,
        turn: TurnDetector | None = None,
        turn_completion_threshold: float = 0.5,
        turn_eval_seconds: float = 0.25,
        turn_max_silence_seconds: float = 3.0,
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
        self._turn = turn
        self._turn_completion_threshold = turn_completion_threshold
        self._turn_eval_seconds = turn_eval_seconds
        self._turn_max_silence_seconds = turn_max_silence_seconds
        self.state = LoopState.LISTENING
        self._wakeword_broken = False
        # Flips to True on the first VAD error so we fall back to RMS for the
        # rest of the session instead of retrying a broken detector each chunk.
        self._vad_broken = False
        # Same pattern for Smart Turn: on the first error we drop back to the
        # silence-window endpointer for the rest of the session.
        self._turn_broken = False
        # Endpointing instrumentation (Fase C lever #0): which endpointer closed
        # the last turn and how long we waited in trailing silence — folded into
        # the TIMING log so the Hub can see if Smart Turn is actually firing and
        # how much it shaves off the fixed silence window.
        self._last_endpoint_reason = ""
        self._last_endpoint_wait_s = 0.0
        self._last_capture_s = 0.0
        # Monotonic timestamp of the end of user speech for the last captured
        # utterance (capture end minus the measured trailing silence). Public:
        # the TUI's end-to-end latency probe (lever #0) anchors on it to span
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
        """Decide whether *chunk* is silence for endpointing.

        Prefers Silero VAD (speech probability) when available; falls back to the
        RMS energy threshold if no VAD is configured or the VAD errors mid-turn.
        """
        if self._vad is not None and not self._vad_broken:
            try:
                return self._vad.speech_probability(chunk) < self._vad_speech_threshold
            except Exception:
                log.exception("Silero VAD failed — falling back to RMS endpointing")
                self._vad_broken = True
        return _rms(chunk) < self._silence_threshold

    def _turn_is_usable(self) -> bool:
        """True if a semantic turn detector is wired and hasn't errored out."""
        return self._turn is not None and not self._turn_broken

    def _turn_complete(self, pcm: bytes) -> bool:
        """Ask Smart Turn whether the utterance-so-far is a finished turn.

        On any error the detector is marked broken (so the rest of the session
        uses the silence window) and we report "not complete" — the caller then
        keeps waiting and the silence-window fallback ends the turn.
        """
        assert self._turn is not None  # guarded by _turn_is_usable()
        try:
            prob = self._turn.completion_probability(pcm)
        except Exception:
            log.exception("Smart Turn failed — falling back to silence-window endpointing")
            self._turn_broken = True
            return False
        return prob >= self._turn_completion_threshold

    async def _capture_utterance(self, *, prefix_chunks: list[bytes] | None = None) -> bytes:
        """Accumulate audio until end-of-turn, PTT release, or max duration.

        End-of-turn is decided by (in order of preference) the Smart Turn
        semantic detector, then the fixed silence window (VAD- or RMS-measured).
        """
        chunks: list[bytes] = list(prefix_chunks) if prefix_chunks else []

        chunk_dur = self._capture.chunk_samples / self._capture.sample_rate
        silence_needed = int(self._silence_seconds / chunk_dur)
        max_chunks = int(self._max_capture_seconds / chunk_dur)
        # Smart Turn (paso 2): consult after a short candidate pause (end early
        # when the turn reads complete), and cap trailing silence so a stubborn
        # "incomplete" verdict can't hold the turn open forever.
        turn_eval_needed = max(1, int(self._turn_eval_seconds / chunk_dur))
        turn_max_silence = max(1, int(self._turn_max_silence_seconds / chunk_dur))
        silent_streak = 0
        # Instrumentation: default to "max_capture"; each early exit overrides it.
        t_capture_start = time.monotonic()
        endpoint_reason = "max_capture"

        # Silero VAD is stateful per utterance: reset it and prime the recurrent
        # state with the trigger audio so it doesn't start cold on the first new
        # chunk (which would misread the tail of ongoing speech as silence).
        if self._vad is not None and not self._vad_broken:
            try:
                self._vad.reset()
                for c in chunks:
                    self._vad.speech_probability(c)
            except Exception:
                log.exception("Silero VAD reset failed — falling back to RMS endpointing")
                self._vad_broken = True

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
                        endpoint_reason = "ptt_release"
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
                        endpoint_reason = "ptt_release"
                        log.debug("PTT released — ending capture (%d total chunks)", len(chunks))
                        break
                    # discard stale "press" tokens that arrive during CAPTURING
                except asyncio.QueueEmpty:
                    pass

            if self._chunk_is_silent(chunk):
                silent_streak += 1
                if self._turn_is_usable():
                    # Semantic endpointing. During trailing silence, ask Smart
                    # Turn whether the utterance is complete: end as soon as it
                    # is (often before `silence_needed` → faster), keep waiting
                    # through hesitation pauses, and hard-stop at the cap.
                    if silent_streak >= turn_max_silence:
                        endpoint_reason = "max_silence"
                        log.debug("Smart Turn: max trailing silence — ending capture")
                        break
                    if silent_streak >= turn_eval_needed and self._turn_complete(b"".join(chunks)):
                        endpoint_reason = "smart_turn"
                        log.debug("Smart Turn: turn complete — ending capture")
                        break
                elif silent_streak >= silence_needed:
                    endpoint_reason = "silence_window"
                    log.debug("Silence window — ending capture")
                    break
            else:
                silent_streak = 0

        # Record endpointing metrics for the TIMING log (Fase C lever #0).
        self._last_endpoint_reason = endpoint_reason
        self._last_endpoint_wait_s = silent_streak * chunk_dur
        self._last_capture_s = time.monotonic() - t_capture_start
        # Speech actually ended one trailing-silence window before capture did.
        self.last_speech_end = time.monotonic() - self._last_endpoint_wait_s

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
            "TIMING endpoint=%s endpoint_wait=%.2fs capture=%.2fs "
            "stt=%.2fs audio=%.2fs (%.1fx realtime)",
            self._last_endpoint_reason or "—",
            self._last_endpoint_wait_s,
            self._last_capture_s,
            stt_secs,
            audio_secs,
            (audio_secs / stt_secs) if stt_secs > 0 else 0.0,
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
