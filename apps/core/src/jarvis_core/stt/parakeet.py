"""Parakeet-TDT STT engine — local, offline transcription via sherpa-onnx.

Fase B of the voice-stack plan (``docs/research/voice-stack-2026.md``):
replaces the Groq cloud STT (network latency, D4 egress) and the local
faster-whisper fallback ("texto parecido") with NVIDIA's Parakeet-TDT-0.6b-v3
— top-tier accuracy, 25 European languages incl. Spanish, and an int8 ONNX
export (~640 MB) that fits the Hub's 4 GB GPU or runs fast on CPU.

Runs through ``sherpa-onnx`` (a self-contained onnxruntime-based ASR runtime,
no torch/NeMo), matching the dependency-light ONNX pattern of Silero VAD and
Smart Turn v3 in ``apps/host-client``. The recognizer is injectable so unit
tests run without the library or the model; the real interface is validated by
a Hub-only integration test (same split as the turn detector).

Model: ``sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8`` from the sherpa-onnx
``asr-models`` GitHub releases (encoder/decoder/joiner .onnx + tokens.txt).
"""

from __future__ import annotations

import asyncio
import io
import logging
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .base import STTEngine, Transcription, TranscriptionSegment
from .language import guess_language_es_en

log = logging.getLogger(__name__)

_MODEL_STEMS = ("encoder", "decoder", "joiner")
_TOKENS_FILE = "tokens.txt"


def _find_model_file(model_dir: Path, stem: str) -> Path | None:
    """Resolve ``<stem>.int8.onnx`` (preferred) or ``<stem>.onnx`` in *model_dir*."""
    for name in (f"{stem}.int8.onnx", f"{stem}.onnx"):
        candidate = model_dir / name
        if candidate.exists():
            return candidate
    return None


def _decode_wav(data: bytes) -> tuple[np.ndarray, int]:
    """Decode WAV bytes to (float32 samples in [-1, 1], sample_rate).

    sherpa-onnx expects mono float32; stereo input is downmixed. Only 16-bit
    PCM is supported (what ``pcm_to_wav`` and every engine in this repo emit).
    """
    with io.BytesIO(data) as buf, wave.open(buf) as wf:
        if wf.getsampwidth() != 2:
            raise ValueError(
                f"Parakeet STT expects 16-bit PCM WAV, got {wf.getsampwidth() * 8}-bit"
            )
        rate = wf.getframerate()
        n_channels = wf.getnchannels()
        pcm = wf.readframes(wf.getnframes())
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32_768.0
    if n_channels > 1:
        samples = samples.reshape(-1, n_channels).mean(axis=1)
    return samples, rate


def _clean_language(lang: str) -> str:
    """Normalize a recognizer language tag ("<|es|>" → "es"); "" if unknown."""
    return lang.strip().removeprefix("<|").removesuffix("|>").strip()


class ParakeetSTTEngine(STTEngine):
    """STT engine backed by Parakeet-TDT via sherpa-onnx (offline transducer).

    The recognizer is lazy-loaded on first use (the int8 encoder is ~620 MB, a
    few seconds of load time) — call :meth:`load` off the hot path to prewarm.
    Transcription runs in a thread pool to keep the event loop unblocked.

    Args:
        model_dir:   Directory with encoder/decoder/joiner ``.onnx`` (int8 or
                     fp32) and ``tokens.txt``.
        provider:    onnxruntime execution provider ('cpu' or 'cuda').
        num_threads: CPU threads for inference.
        recognizer:  Injectable pre-built recognizer (tests).
    """

    def __init__(
        self,
        model_dir: str | Path,
        *,
        provider: str = "cpu",
        num_threads: int = 2,
        recognizer: Any = None,
    ) -> None:
        self._model_dir = Path(model_dir)
        self._provider = provider
        self._num_threads = num_threads
        self._recognizer = recognizer

    # ── internal ──────────────────────────────────────────────────────────────

    def _model_paths(self) -> dict[str, Path] | None:
        """Resolve all required model files, or None if any is missing."""
        paths: dict[str, Path] = {}
        for stem in _MODEL_STEMS:
            found = _find_model_file(self._model_dir, stem)
            if found is None:
                return None
            paths[stem] = found
        tokens = self._model_dir / _TOKENS_FILE
        if not tokens.exists():
            return None
        paths["tokens"] = tokens
        return paths

    def load(self) -> None:
        """Build the sherpa-onnx recognizer (idempotent). Raises if unavailable."""
        if self._recognizer is not None:
            return
        import sherpa_onnx

        paths = self._model_paths()
        if paths is None:
            raise FileNotFoundError(
                f"Parakeet model files not found under {self._model_dir} "
                f"(need encoder/decoder/joiner .onnx + {_TOKENS_FILE})"
            )
        log.info(
            "Loading Parakeet-TDT (sherpa-onnx) from %s (provider=%s, threads=%d)",
            self._model_dir,
            self._provider,
            self._num_threads,
        )
        self._recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(paths["encoder"]),
            decoder=str(paths["decoder"]),
            joiner=str(paths["joiner"]),
            tokens=str(paths["tokens"]),
            num_threads=self._num_threads,
            provider=self._provider,
            # NeMo TDT models need the explicit type — the default assumes a
            # zipformer transducer and fails to load.
            model_type="nemo_transducer",
            decoding_method="greedy_search",
        )

    def _transcribe_sync(self, audio: bytes, language: str | None) -> Transcription:
        samples, rate = _decode_wav(audio)
        duration = len(samples) / rate if rate else 0.0

        self.load()
        stream = self._recognizer.create_stream()
        stream.accept_waveform(rate, samples)
        self._recognizer.decode_stream(stream)
        result = stream.result

        text = str(getattr(result, "text", "") or "").strip()
        # Parakeet-TDT auto-detects among its 25 languages but the transducer
        # result usually carries no language tag — fall back to the caller's
        # hint (the forced JARVIS_STT_LANGUAGE) and finally to a stopword
        # guess over the transcript, so hint-less callers (the PWA) still get
        # the real language for TTS voice parity (ST-24 feedback #1).
        detected = _clean_language(str(getattr(result, "lang", "") or ""))
        lang = detected or language or guess_language_es_en(text)
        # Transducers emit no confidence signals (no_speech_prob/avg_logprob
        # stay None) — the hallucination gate in the voice loop ignores None,
        # and Parakeet doesn't share Whisper's silence-hallucination failure
        # mode, so nothing is lost.
        segments = [TranscriptionSegment(text=text, start=0.0, end=duration, language=lang)]
        return Transcription(text=text, segments=segments, language=lang, duration=duration)

    # ── STTEngine interface ────────────────────────────────────────────────────

    async def transcribe(
        self,
        audio: bytes,
        language: str | None = None,
    ) -> Transcription:
        return await asyncio.to_thread(self._transcribe_sync, audio, language)

    @property
    def is_available(self) -> bool:
        """True if a recognizer is injected, or sherpa-onnx + model files exist."""
        if self._recognizer is not None:
            return True
        try:
            import sherpa_onnx  # noqa: F401
        except Exception:
            return False
        return self._model_paths() is not None


def make_parakeet_stt(
    model_dir: str | Path,
    *,
    provider: str = "cpu",
    num_threads: int = 2,
) -> ParakeetSTTEngine | None:
    """Build a ready-to-use :class:`ParakeetSTTEngine`, or ``None`` if unavailable.

    Degrades gracefully (same contract as ``make_silero_vad``/``make_smart_turn``):
    returns ``None`` when sherpa-onnx is missing or the model files are absent,
    so callers fall back to the next STT backend in their chain.
    """
    engine = ParakeetSTTEngine(model_dir, provider=provider, num_threads=num_threads)
    if not engine.is_available:
        log.info(
            "Parakeet STT unavailable (sherpa-onnx or model missing at %s) — "
            "falling back to the next STT backend",
            model_dir,
        )
        return None
    return engine
