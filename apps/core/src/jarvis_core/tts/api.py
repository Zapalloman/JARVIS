"""FastAPI routes for TTS: POST /v1/tts/synthesize → audio/wav."""

from __future__ import annotations

import logging
import subprocess

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from starlette.responses import Response

from jarvis_core.config import get_settings

from .piper import PiperTTSEngine

log = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/tts", tags=["tts"])

_engine: PiperTTSEngine | None = None


def get_tts_engine() -> PiperTTSEngine:
    global _engine
    if _engine is None:
        cfg = get_settings()
        _engine = PiperTTSEngine(
            models_dir=cfg.tts_models_dir,
            voice_es=cfg.tts_voice_es,
            voice_en=cfg.tts_voice_en,
        )
    return _engine


class SynthesisRequest(BaseModel):
    text: str
    language: str = "es"


@router.post("/synthesize")
async def synthesize(req: SynthesisRequest) -> Response:
    """Synthesize text to WAV audio.

    Returns raw WAV bytes (``Content-Type: audio/wav``).
    """
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Text cannot be empty.")

    engine = get_tts_engine()
    if not engine.is_available:
        raise HTTPException(
            status_code=503,
            detail="TTS engine (piper) is not installed. Run: pip install piper-tts",
        )

    try:
        wav_bytes = await engine.synthesize(req.text, req.language)
    except subprocess.CalledProcessError as exc:
        log.error("piper subprocess failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"TTS synthesis failed: {exc}") from exc

    return Response(content=wav_bytes, media_type="audio/wav")
