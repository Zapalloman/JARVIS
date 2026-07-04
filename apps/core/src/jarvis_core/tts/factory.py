"""Config-driven TTS engine selection.

Single source of truth for the production chain (mirrors the TUI voice
loop): Kokoro (local neural, best quality) → Piper (local fallback) →
EdgeTTS (cloud, free). All local-first per D4.

The last resort is always returned even when unavailable so HTTP callers
can surface a clean 503 via ``engine.is_available``.
"""

from __future__ import annotations

import logging
from pathlib import Path

from jarvis_core.config import Settings, get_settings

from .base import TTSEngine

log = logging.getLogger(__name__)


def _models_dir(cfg: Settings) -> Path:
    # JARVIS_TTS_MODELS_DIR wins when it exists; otherwise the validated
    # on-disk layout is <data_dir>/tts_models (kokoro/ subdir + piper .onnx).
    if cfg.tts_models_dir.is_dir():
        return cfg.tts_models_dir
    return cfg.data_dir / "tts_models"


def make_tts_engine(settings: Settings | None = None) -> TTSEngine:
    """Build the best available TTS engine for the current config."""
    cfg = settings or get_settings()
    models_dir = _models_dir(cfg)

    try:
        from .kokoro_engine import KokoroTTSEngine

        kokoro = KokoroTTSEngine(models_dir=models_dir / "kokoro")
        if kokoro.is_available:
            log.info("TTS: Kokoro (local neural)")
            return kokoro
    except Exception as exc:
        log.info("TTS: Kokoro unavailable (%s) — falling back", exc)

    from .piper import PiperTTSEngine

    piper = PiperTTSEngine(
        models_dir=models_dir,
        voice_es=cfg.tts_voice_es,
        voice_en=cfg.tts_voice_en,
    )
    if models_dir.is_dir() and any(models_dir.glob("*.onnx")) and piper.is_available:
        log.info("TTS: Piper (local fallback)")
        return piper

    try:
        from .edge_tts_engine import EdgeTTSEngine

        edge = EdgeTTSEngine()
        if edge.is_available:
            log.info("TTS: EdgeTTS (cloud fallback)")
            return edge
    except Exception as exc:
        log.info("TTS: EdgeTTS unavailable (%s)", exc)

    log.warning("TTS: no engine available — synthesize will report 503")
    return piper
