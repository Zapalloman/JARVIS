"""VoiceController — manages the voice pipeline for the TUI.

Bridges the existing VoiceLoop (wake-word → STT pipeline) to the TUI via an
asyncio Queue.  The TUI reads transcribed text from ``text_queue``, runs the
LLM streaming path, and then calls ``play_response`` for TTS output.

All voice components (sounddevice, faster-whisper, piper, openwakeword) are
lazy-loaded at ``start()`` time so the TUI still imports cleanly when they are
absent.  If a component is unavailable, ``start()`` returns ``(False, reason)``
and the TUI can show the error without crashing.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Callable
from enum import StrEnum
from typing import Any

log = logging.getLogger(__name__)


# Slice a token stream into complete sentences for TTS. A `.` is only a
# sentence terminator when it is NOT between two digits — without this guard,
# Spanish numbers like "76.829,60" get split as "76." + "829,60." and EdgeTTS
# pauses awkwardly inside the number (reported 2026-05-23).
_SENTENCE_RE = re.compile(r"[^!?\n]*?(?:(?<!\d)\.(?!\d)|[!?\n])+")
_MARKDOWN_RE = re.compile(r"[`*_]+")

# Spanish thousands separator: digit.digit → digit-digit (silent). We strip it
# because EdgeTTS treats the `.` as a sentence boundary and pauses.
_THOUSANDS_DOT_RE = re.compile(r"(\d)\.(\d)")


def extract_sentences(buffer: str) -> tuple[list[str], str]:
    """Pull complete sentences from *buffer*. Returns (sentences, leftover).

    A `.` inside a number ("76.829") is treated as part of the number, not a
    sentence terminator — without this, streamed prices/dates fragment into
    half-sentences and TTS reads them with broken cadence.
    """
    sentences: list[str] = []
    pos = 0
    for m in _SENTENCE_RE.finditer(buffer):
        sentences.append(m.group(0).strip())
        pos = m.end()
    return [s for s in sentences if s], buffer[pos:]


def strip_for_tts(text: str) -> str:
    """Make `text` TTS-friendly: drop markdown noise and number formatting.

    Spanish numbers like "$76.829,60" trip EdgeTTS — the `.` sounds like
    a sentence boundary. We collapse digit.digit to digitdigit so the TTS
    reads "setenta y seis mil ochocientos veintinueve coma sesenta" smoothly.
    """
    text = _MARKDOWN_RE.sub("", text)
    # Apply the thousands-dot collapse repeatedly so "1.234.567" → "1234567".
    prev = None
    while text != prev:
        prev = text
        text = _THOUSANDS_DOT_RE.sub(r"\1\2", text)
    return text.strip()


class LatencyProbe:
    """End-to-end voice-latency marks for one turn (KI-34 lever #0).

    Spans the stretch the loop-side ``TIMING`` line can't see when the TUI owns
    LLM + TTS via ``text_sink``: speech-end (VoiceLoop) → transcript received →
    first LLM token → first TTS audio. Marks are idempotent within a turn;
    ``mark_first_audio`` returns the finished summary line exactly once so the
    caller can log it.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._speech_end: float | None = None
        self._transcript: float | None = None
        self._first_token: float | None = None
        self._first_audio: float | None = None

    def start_turn(self, speech_end: float | None) -> None:
        """Reset all marks for the turn a voice transcript just opened."""
        self._speech_end = speech_end
        self._transcript = self._clock()
        self._first_token = None
        self._first_audio = None

    def mark_first_token(self) -> None:
        """Record the first streamed LLM chunk (no-op after the first)."""
        if self._transcript is not None and self._first_token is None:
            self._first_token = self._clock()

    def mark_first_audio(self) -> str | None:
        """Record TTS playback start; return the TIMING summary line once.

        Ignored while no LLM token has been seen this turn — a still-draining
        TTS stream from a barged-in previous turn could otherwise stamp the new
        turn before it produced any audio.
        """
        if self._first_token is None or self._first_audio is not None:
            return None
        self._first_audio = self._clock()
        return self._summary()

    def _summary(self) -> str:
        def fmt(start: float | None, end: float | None) -> str:
            return f"{end - start:.2f}s" if start is not None and end is not None else "—"

        return (
            "TIMING e2e "
            f"speech_end→transcript={fmt(self._speech_end, self._transcript)} "
            f"transcript→first_token={fmt(self._transcript, self._first_token)} "
            f"first_token→first_audio={fmt(self._first_token, self._first_audio)} "
            f"speech_end→first_audio={fmt(self._speech_end, self._first_audio)}"
        )


class VoiceState(StrEnum):
    OFF = "off"
    LISTENING = "listening"
    CAPTURING = "capturing"
    PROCESSING = "processing"
    SPEAKING = "speaking"


class VoiceController:
    """Thin wrapper around VoiceLoop for TUI use.

    Lifecycle:
        1. Call ``await start()`` — loads all components, returns (ok, msg).
        2. Read transcripts from ``text_queue`` (asyncio.Queue[str]).
        3. After displaying the LLM response, call ``await play_response(text, lang)``.
        4. Call ``stop()`` to cancel the loop and release the microphone.

    The ``state`` property proxies VoiceLoop.state so the TUI can show a live
    indicator without touching the loop internals.
    """

    def __init__(self) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._loop_obj: Any = None
        self._capture: Any = None
        self._player: Any = None
        self._tts: Any = None
        # TTS language — mirrors the configured STT language so a bilingual
        # session speaks in the same tongue it listens in (e.g. JARVIS_STT_LANGUAGE=en
        # → English voice). Resolved in start(); "es" until then.
        self._tts_language: str = "es"
        self._inhibit: asyncio.Event = asyncio.Event()
        # Tracks the currently-speaking sentence stream so barge-in can cancel it.
        self._current_tts_task: asyncio.Task[None] | None = None
        # End-to-end latency marks (lever #0); the TUI drives it per voice turn.
        self.latency = LatencyProbe()

    # ── public API ────────────────────────────────────────────────────────────

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def state(self) -> VoiceState:
        if not self.running or self._loop_obj is None:
            return VoiceState.OFF
        loop_state = str(self._loop_obj.state.value)
        try:
            return VoiceState(loop_state)
        except ValueError:
            return VoiceState.LISTENING

    @property
    def text_queue(self) -> asyncio.Queue[str]:
        return self._queue

    def begin_latency_turn(self) -> None:
        """Start the e2e latency probe for the turn a transcript just opened.

        Anchors on the VoiceLoop's speech-end timestamp when available (absent
        on text-typed turns or if the loop is gone).
        """
        self.latency.start_turn(getattr(self._loop_obj, "last_speech_end", None))

    async def start(self, *, continuous: bool = False) -> tuple[bool, str]:
        """Initialise all voice components and start the loop.

        Args:
            continuous: When True, enable VAD-triggered capture without needing PTT.
                        Speech is detected automatically; silence ends the utterance.

        Returns (True, version_info) on success or (False, error_message) on failure.
        Components that are optional (TTS, wake-word) degrade gracefully — the loop
        still starts in push-to-talk-only mode if wake-word fails to load.
        """
        # Import host-client components (require sounddevice).
        try:
            from jarvis_host.capture import MicCapture
            from jarvis_host.loop import VoiceLoop
            from jarvis_host.player import AudioPlayer
        except ImportError as exc:
            return False, (
                f"jarvis-host no disponible ({exc}).  "
                "Instala con: cd apps/host-client && uv pip install -e ."
            )

        # Import STT — backend chain: Parakeet (local, offline, Fase B) when
        # configured and present, then Groq (cloud, ~300ms), then local Whisper.
        stt: Any = None
        _stt_is_local = False
        _stt_is_parakeet = False
        try:
            from jarvis_core.config import get_settings as _get_settings

            _cfg = _get_settings()
            if _cfg.stt_backend == "parakeet":
                from jarvis_core.stt.parakeet import make_parakeet_stt

                stt = make_parakeet_stt(
                    _cfg.resolved_parakeet_model_dir(),
                    provider=_cfg.parakeet_provider,
                    num_threads=_cfg.parakeet_num_threads,
                )
                if stt is not None:
                    _stt_is_parakeet = True
                    log.info("STT: Parakeet-TDT local (sherpa-onnx, %s)", _cfg.parakeet_provider)
            if stt is None and _cfg.stt_backend in ("groq", "parakeet") and _cfg.groq_api_key:
                from jarvis_core.stt.groq_engine import GroqSTTEngine

                stt = GroqSTTEngine(api_key=_cfg.groq_api_key)
                log.info("STT: Groq %s", stt._model)
            if stt is None:
                from jarvis_core.stt.whisper import WhisperSTTEngine

                stt = WhisperSTTEngine(model_size="small", device="cpu", compute_type="int8")
                _stt_is_local = True
                log.info("STT: local faster-whisper (small/cpu)")
        except Exception as exc:
            return False, f"STT no disponible: {exc}"

        # Import wake-word detector (optional — falls back to PTT-only).
        try:
            from jarvis_core.wakeword.openwakeword import OpenWakeWordDetector

            wakeword: Any = OpenWakeWordDetector()
        except Exception as exc:
            log.warning("Wake-word no disponible (%s) — modo PTT-only", exc)
            from jarvis_core.wakeword.base import WakeWordDetector

            class _NeverFires(WakeWordDetector):
                def process_chunk(self, _: bytes) -> bool:
                    return False

                def reset(self) -> None:
                    pass

                @property
                def is_available(self) -> bool:
                    return False

            wakeword = _NeverFires()

        # Import TTS — prefer Kokoro (local, neural, best quality), then Piper
        # (local, robotic fallback), then EdgeTTS (cloud, free). All local-first
        # for D4. See docs/research/voice-stack-2026.md.
        from jarvis_core.config import get_settings

        settings = get_settings()
        tts_dir = settings.data_dir / "tts_models"
        try:
            from jarvis_core.tts.kokoro_engine import KokoroTTSEngine

            kokoro = KokoroTTSEngine(models_dir=tts_dir / "kokoro")
            if kokoro.is_available:
                self._tts = kokoro
                log.info("TTS: Kokoro (local neural)")
            else:
                raise RuntimeError("Kokoro models not found")
        except Exception as kokoro_exc:
            log.info("TTS: Kokoro unavailable (%s) — falling back", kokoro_exc)
            try:
                from jarvis_core.tts.piper import PiperTTSEngine

                if tts_dir.exists() and any(tts_dir.glob("*.onnx")):
                    self._tts = PiperTTSEngine(models_dir=tts_dir)
                    log.info("TTS: Piper (local fallback)")
                else:
                    raise RuntimeError("Piper models not found")
            except Exception:
                try:
                    from jarvis_core.tts.edge_tts_engine import EdgeTTSEngine

                    engine = EdgeTTSEngine()
                    if engine.is_available:
                        self._tts = engine
                        log.info("TTS: EdgeTTS (Microsoft neural, cloud)")
                    else:
                        log.warning("TTS: EdgeTTS requires ffmpeg — voice output disabled")
                except Exception as exc:
                    log.warning("TTS no disponible (%s) — sin voz de respuesta", exc)

        # Read audio device + STT config from .env.
        try:
            from jarvis_host.config import get_host_config

            host_cfg = get_host_config()
            mic_device = host_cfg.mic_device
            speaker_device = host_cfg.speaker_device
            sample_rate = host_cfg.sample_rate
            chunk_samples = host_cfg.chunk_samples
            stt_language = host_cfg.stt_language or None
            silence_seconds = host_cfg.silence_seconds
            silence_threshold = host_cfg.silence_threshold
            vad_backend = host_cfg.vad_backend
            vad_speech_threshold = host_cfg.vad_speech_threshold
            vad_model_path: Any = host_cfg.vad_model_path
            turn_backend = host_cfg.turn_detector
            turn_probe_seconds = host_cfg.turn_probe_seconds
            turn_threshold = host_cfg.turn_threshold
            turn_min_audio = host_cfg.turn_min_audio
            turn_model_path: Any = host_cfg.turn_model_path
        except Exception:
            mic_device = None
            speaker_device = None
            sample_rate = 16_000
            chunk_samples = 1_280
            stt_language = "es"
            silence_seconds = 0.8
            silence_threshold = 0.01
            vad_backend = "rms"
            vad_speech_threshold = 0.5
            vad_model_path = None
            turn_backend = "off"
            turn_probe_seconds = 0.24
            turn_threshold = 0.5
            turn_min_audio = 1.5
            turn_model_path = None

        # Endpointing: Silero VAD (speech probability) closes the turn instead
        # of the fixed RMS threshold that cuts soft speech (KI-34 Fase C).
        # Missing model / onnxruntime → RMS, same behaviour as before.
        vad = None
        if vad_backend == "silero" and vad_model_path is not None:
            try:
                from jarvis_host.vad import SileroVAD

                candidate = SileroVAD(vad_model_path)
                if candidate.is_available:
                    vad = candidate
                    log.info("Endpointing: Silero VAD (threshold %.2f)", vad_speech_threshold)
                else:
                    log.info("Endpointing: Silero model not found — using RMS")
            except Exception as exc:
                log.warning("Endpointing: Silero VAD unavailable (%s) — using RMS", exc)

        # Smart Turn v3 (KI-34 Fase C.2): prosody model that closes the turn on
        # a short pause when the speaker sounds done — silence_seconds stays as
        # the fallback. Missing model → previous behaviour.
        turn_detector = None
        if turn_backend == "smart" and turn_model_path is not None:
            try:
                from jarvis_host.turn import SmartTurnDetector

                turn_candidate = SmartTurnDetector(turn_model_path)
                if turn_candidate.is_available:
                    turn_detector = turn_candidate
                    log.info(
                        "Turn detector: Smart Turn v3 (probe %.2fs, threshold %.2f)",
                        turn_probe_seconds,
                        turn_threshold,
                    )
                else:
                    log.info("Turn detector: model not found — fixed-silence endpointing")
            except Exception as exc:
                log.warning("Turn detector unavailable (%s) — fixed-silence endpointing", exc)

        # Speak in the language we listen in. When STT is forced (e.g. 'en'),
        # the reply mirrors it, so the TTS voice must match — otherwise the
        # default 'es' voice reads English replies (the KI-34 "wrong voice" bug).
        # When auto-detect (None), fall back to 'es'.
        self._tts_language = stt_language or "es"

        self._capture = MicCapture(
            device=mic_device,
            sample_rate=sample_rate,
            chunk_samples=chunk_samples,
        )
        self._player = AudioPlayer(device=speaker_device)

        async def _text_sink(text: str) -> None:
            await self._queue.put(text)

        # PTT event queue exposed so the TUI can signal press/release in order.
        self.ptt_events: asyncio.Queue[str] = asyncio.Queue()

        # VAD: enabled in continuous mode or when wake-word is working.
        # In pure PTT mode, VAD is disabled to avoid ambient noise triggers.
        vad_trigger = continuous or wakeword.is_available

        self._loop_obj = VoiceLoop(
            wakeword=wakeword,
            stt=stt,
            tts=self._tts,
            capture=self._capture,
            player=self._player,
            text_sink=_text_sink,
            ptt_events=self.ptt_events,
            vad_trigger=vad_trigger,
            inhibit_listening=self._inhibit,
            stt_language=stt_language,
            silence_seconds=silence_seconds,
            silence_threshold=silence_threshold,
            vad=vad,
            vad_speech_threshold=vad_speech_threshold,
            turn_detector=turn_detector,
            turn_probe_seconds=turn_probe_seconds,
            turn_threshold=turn_threshold,
            turn_min_audio=turn_min_audio,
        )

        # Pre-warm: load Whisper model in background (not needed for Groq).
        # Stored on self so the task is not garbage-collected mid-load.
        if _stt_is_local:
            self._prewarm_task: asyncio.Task[Any] = asyncio.ensure_future(
                asyncio.to_thread(stt._get_model)
            )
        elif _stt_is_parakeet:
            # Parakeet's int8 encoder is ~620 MB — load it off the hot path so
            # the first utterance doesn't pay it. On failure the first
            # transcription retries and surfaces the error.
            async def _prewarm_parakeet(engine: Any = stt) -> None:
                try:
                    await asyncio.to_thread(engine.load)
                except Exception:
                    log.exception("Parakeet prewarm failed — first transcription will retry")

            self._prewarm_task = asyncio.ensure_future(_prewarm_parakeet())

        # Pre-warm Kokoro (~310 MB model) off the hot path so the first spoken
        # reply isn't delayed by model load.
        if hasattr(self._tts, "prewarm"):
            self._tts_prewarm_task: asyncio.Task[Any] = asyncio.ensure_future(self._tts.prewarm())

        self._task = asyncio.ensure_future(self._run())
        return True, "ok"

    def stop(self) -> None:
        """Cancel the voice loop (fire-and-forget). For clean teardown at
        process exit use ``await shutdown()`` instead, which waits for the
        mic stream to close before returning.
        """
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._loop_obj = None

    async def shutdown(self) -> None:
        """Cancel the loop and wait for the mic stream to close cleanly.

        Required at process exit so PortAudio releases its mutex before the
        ``atexit`` teardown runs (otherwise ``PaUnixMutex_Terminate`` asserts).
        """
        task = self._task
        self._task = None
        self._loop_obj = None
        if task is None or task.done():
            return
        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=2.0)
        except (TimeoutError, asyncio.CancelledError):
            pass
        except Exception:
            log.exception("Error while shutting down voice task")
        # Belt and suspenders: stop any outstanding playback too. Signals the
        # playing thread instead of closing its stream from here — cross-thread
        # sd.stop() corrupts the heap in snd_pcm_close (KI-37).
        if self._player is not None:
            with contextlib.suppress(Exception):
                self._player.stop()

    async def play_response(self, text: str, language: str | None = None) -> None:
        """Synthesise *text* via TTS and play it through the speaker.

        *language* defaults to the configured session language (``_tts_language``).
        No-op if TTS is not available (models not installed).
        Inhibits the VoiceLoop trigger detection while audio is playing to
        prevent acoustic feedback (mic picking up TTS output as new input).
        """
        if self._tts is None or self._player is None:
            return
        language = language or self._tts_language
        self._inhibit.set()
        try:
            wav = await self._tts.synthesize(text, language=language)
            await self._player.play(wav)
        except Exception:
            log.exception("TTS/playback failed")
        finally:
            self._inhibit.clear()

    async def speak_sentences(
        self,
        queue: asyncio.Queue[str | None],
        language: str | None = None,
    ) -> None:
        """Drain *queue* (``None`` ends the stream) and speak sentences in order.

        *language* defaults to the configured session language (``_tts_language``),
        so an English-first session uses the English voice.
        Keeps the mic in "barge-in" mode while playing (higher VAD threshold,
        not full suppress) so the user can interrupt by speaking loudly.
        """
        if self._tts is None or self._player is None:
            # Drain queue so the producer is not blocked, then exit.
            while await queue.get() is not None:
                pass
            return
        language = language or self._tts_language
        self._current_tts_task = asyncio.current_task()
        self._inhibit.set()
        try:
            while True:
                sentence = await queue.get()
                if sentence is None:
                    return
                cleaned = strip_for_tts(sentence)
                if not cleaned:
                    continue
                try:
                    wav = await self._tts.synthesize(cleaned, language=language)
                    timing = self.latency.mark_first_audio()
                    if timing:
                        log.info(timing)
                    await self._player.play(wav)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("TTS/playback failed for sentence")
        except asyncio.CancelledError:
            log.info("TTS stream interrupted (barge-in)")
        finally:
            self._inhibit.clear()
            self._current_tts_task = None

    def interrupt(self) -> None:
        """Cancel any in-flight TTS stream and stop audio playback immediately.

        Called by the TUI when a new user transcript arrives mid-response.
        Playback stops via the player's abort signal (the playing thread closes
        its own stream); calling sd.stop() from this thread instead races the
        player thread inside ALSA and aborts the whole process with
        ``free(): invalid pointer`` (KI-37).
        """
        if self._current_tts_task is not None and not self._current_tts_task.done():
            self._current_tts_task.cancel()
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                log.debug("player.stop() failed", exc_info=True)

    # ── internals ─────────────────────────────────────────────────────────────

    async def _run(self) -> None:
        """Enter the mic context manager and run the loop."""
        try:
            async with self._capture:
                await self._loop_obj.run()
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            log.exception("Voice loop crashed")
            # Surface the crash to the UI — otherwise voice just goes silently
            # OFF and retoggling (F5) fails with no visible reason (the stale
            # audio-device-index bug went unnoticed exactly this way).
            with contextlib.suppress(Exception):
                self._queue.put_nowait(
                    f"__status__:error:loop de voz murió: {exc} — detalle en /tmp/jarvis-tui.log"
                )
