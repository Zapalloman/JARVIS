"""Config-driven STT engine selection.

Single source of truth for the production backend chain (mirrors the TUI
voice loop): Parakeet-TDT (local, offline, D4-clean) when configured and
present → Groq (cloud, ~300 ms) → local faster-whisper as last resort.
"""

from __future__ import annotations

import logging

from jarvis_core.config import Settings, get_settings

from .base import STTEngine

log = logging.getLogger(__name__)


def make_stt_engine(settings: Settings | None = None) -> STTEngine:
    """Build the best available STT engine for the current config."""
    cfg = settings or get_settings()

    if cfg.stt_backend == "parakeet":
        from .parakeet import make_parakeet_stt

        parakeet = make_parakeet_stt(
            cfg.resolved_parakeet_model_dir(),
            provider=cfg.parakeet_provider,
            num_threads=cfg.parakeet_num_threads,
        )
        if parakeet is not None:
            log.info("STT: Parakeet-TDT local (sherpa-onnx, %s)", cfg.parakeet_provider)
            return parakeet

    if cfg.stt_backend in ("groq", "parakeet") and cfg.groq_api_key:
        from .groq_engine import GroqSTTEngine

        engine = GroqSTTEngine(api_key=cfg.groq_api_key)
        log.info("STT: Groq (cloud fallback)")
        return engine

    from .whisper import WhisperSTTEngine

    log.info("STT: local faster-whisper (%s/%s)", cfg.stt_model_size, cfg.stt_device)
    return WhisperSTTEngine(
        model_size=cfg.stt_model_size,
        device=cfg.stt_device,
        compute_type=cfg.stt_compute_type,
    )
