"""Piper TTS engine — wraps the `piper` CLI binary via subprocess."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

from .base import TTSEngine

log = logging.getLogger(__name__)

_DEFAULT_SAMPLE_RATE = 22050
_DEFAULT_VOICE_ES = "es_ES-davefx-medium"
_DEFAULT_VOICE_EN = "en_US-lessac-medium"


class PiperTTSEngine(TTSEngine):
    """TTS engine backed by Piper (ONNX voices, CPU-only).

    Piper is invoked as a subprocess: text → stdin, raw PCM → stdout.
    The PCM is then wrapped in a WAV container and returned as bytes.

    Models (.onnx + .onnx.json) must be present in *models_dir*.
    Download with: ``piper --download-dir <dir> --update-voices``
    or manually from https://huggingface.co/rhasspy/piper-voices.
    """

    def __init__(
        self,
        models_dir: Path,
        voice_es: str = _DEFAULT_VOICE_ES,
        voice_en: str = _DEFAULT_VOICE_EN,
    ) -> None:
        self._models_dir = models_dir
        self._voice_map: dict[str, str] = {
            "es": voice_es,
            "en": voice_en,
        }

    # ── helpers ───────────────────────────────────────────────────────────────

    def _voice_for(self, language: str) -> str:
        """Map a BCP-47 code to the configured voice name."""
        lang = language[:2].lower()
        return self._voice_map.get(lang, self._voice_map["es"])

    def _resolve_model_path(self, language: str) -> Path:
        return self._models_dir / f"{self._voice_for(language)}.onnx"

    def _read_sample_rate(self, config_path: Path) -> int:
        """Return sample rate from the Piper model JSON config, or the default."""
        if not config_path.exists():
            return _DEFAULT_SAMPLE_RATE
        try:
            raw: Any = json.loads(config_path.read_text())
            return int(raw.get("audio", {}).get("sample_rate", _DEFAULT_SAMPLE_RATE))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            return _DEFAULT_SAMPLE_RATE

    def _build_wav(self, raw_pcm: bytes, sample_rate: int) -> bytes:
        """Wrap raw 16-bit mono PCM into a WAV container."""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit
            wf.setframerate(sample_rate)
            wf.writeframes(raw_pcm)
        return buf.getvalue()

    def _synthesize_sync(self, text: str, language: str) -> bytes:
        model_path = self._resolve_model_path(language)
        config_path = model_path.with_suffix(".onnx.json")
        sample_rate = self._read_sample_rate(config_path)

        piper_bin = shutil.which("piper") or "piper"
        log.debug("piper: model=%s lang=%s", model_path.name, language)

        result = subprocess.run(
            [piper_bin, "--model", str(model_path), "--output_raw"],
            input=text.encode("utf-8"),
            capture_output=True,
            check=True,
        )
        return self._build_wav(result.stdout, sample_rate)

    # ── TTSEngine interface ────────────────────────────────────────────────────

    async def synthesize(self, text: str, language: str = "es") -> bytes:
        if not text.strip():
            raise ValueError("Text must not be empty.")
        return await asyncio.to_thread(self._synthesize_sync, text, language)

    @property
    def is_available(self) -> bool:
        return shutil.which("piper") is not None
