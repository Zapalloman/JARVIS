"""Kokoro TTS engine — local, high-quality neural voices via kokoro-onnx.

Kokoro-82M (Apache-2.0) topped the TTS Arena leaderboard in early 2026 and runs
faster-than-realtime on CPU (~4-5x here), which keeps the GPU free for STT.
It replaces Piper as the primary local TTS — see docs/research/voice-stack-2026.md.

Two model files are required in *models_dir* (gitignored, downloaded once):
  - ``kokoro-v1.0.onnx``  (~310 MB)
  - ``voices-v1.0.bin``   (voice embeddings)
from https://github.com/thewh1teagle/kokoro-onnx/releases.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .base import TTSEngine

log = logging.getLogger(__name__)

_MODEL_FILE = "kokoro-v1.0.onnx"
_VOICES_FILE = "voices-v1.0.bin"

# English is the meanwhile-default (Javier is bilingual; Spanish/Chilean STT is
# deferred — see project_voice_stack_target). bm_daniel = British male, picked by
# Javier as the Jarvis voice. ES voices are Kokoro's weak point (placeholder until
# XTTS-v2 voice cloning). Override via env.
_DEFAULT_VOICE_ES = "em_alex"
_DEFAULT_VOICE_EN = "bm_daniel"


class KokoroTTSEngine(TTSEngine):
    """TTS engine backed by Kokoro-82M (ONNX, CPU).

    The ~310 MB ONNX model is lazy-loaded on first synthesis (or via
    :meth:`prewarm`) so construction stays cheap and import-light.
    """

    def __init__(
        self,
        models_dir: Path,
        voice_es: str | None = None,
        voice_en: str | None = None,
    ) -> None:
        self._models_dir = models_dir
        self._model_path = models_dir / _MODEL_FILE
        self._voices_path = models_dir / _VOICES_FILE
        self._voice_map: dict[str, str] = {
            "es": voice_es or os.getenv("JARVIS_KOKORO_VOICE_ES") or _DEFAULT_VOICE_ES,
            "en": voice_en or os.getenv("JARVIS_KOKORO_VOICE_EN") or _DEFAULT_VOICE_EN,
        }
        self._kokoro: Any | None = None
        # kokoro-onnx's espeak phonemizer keeps global state and is NOT
        # thread-safe: concurrent create() calls fail stochastically with
        # "number of lines in input and output must be equal" (seen live when
        # the PWA started synthesizing sentences in parallel, 4.2.1 #2).
        # Serialize synthesis; sentence-vs-playback pipelining still overlaps.
        self._synth_lock = asyncio.Lock()

    # ── helpers ───────────────────────────────────────────────────────────────

    def _lang_for(self, language: str) -> str:
        return language[:2].lower()

    def _voice_for(self, language: str) -> str:
        return self._voice_map.get(self._lang_for(language), self._voice_map["es"])

    def _kokoro_lang(self, language: str) -> str:
        """Map our 2-letter code to a kokoro-onnx language tag."""
        return "es" if self._lang_for(language) == "es" else "en-us"

    def _load(self) -> Any:
        if self._kokoro is None:
            from kokoro_onnx import Kokoro

            log.info("Kokoro: loading %s", self._model_path.name)
            self._kokoro = Kokoro(str(self._model_path), str(self._voices_path))
        return self._kokoro

    def _float_to_wav(self, samples: np.ndarray, sample_rate: int) -> bytes:
        """Convert float32 [-1, 1] samples to 16-bit mono WAV bytes."""
        pcm = np.clip(np.asarray(samples), -1.0, 1.0)
        pcm16 = (pcm * 32767.0).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm16.tobytes())
        return buf.getvalue()

    def _synthesize_sync(self, text: str, language: str) -> bytes:
        kokoro = self._load()
        voice = self._voice_for(language)
        samples, sample_rate = kokoro.create(
            text, voice=voice, speed=1.0, lang=self._kokoro_lang(language)
        )
        log.debug("kokoro: voice=%s lang=%s sr=%s", voice, language, sample_rate)
        return self._float_to_wav(samples, sample_rate)

    # ── TTSEngine interface ────────────────────────────────────────────────────

    async def prewarm(self) -> None:
        """Load the model off the hot path (call at startup)."""
        await asyncio.to_thread(self._load)

    async def synthesize(self, text: str, language: str = "es") -> bytes:
        if not text.strip():
            raise ValueError("Text must not be empty.")
        async with self._synth_lock:
            return await asyncio.to_thread(self._synthesize_sync, text, language)

    @property
    def is_available(self) -> bool:
        if not (self._model_path.exists() and self._voices_path.exists()):
            return False
        try:
            import kokoro_onnx  # noqa: F401
        except ImportError:
            return False
        return True
