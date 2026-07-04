"""FastAPI routes for TTS: POST /v1/tts/synthesize → audio/wav."""

from __future__ import annotations

import logging
import subprocess

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from starlette.responses import Response

from .base import TTSEngine
from .factory import make_tts_engine

log = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/tts", tags=["tts"])

_engine: TTSEngine | None = None


def get_tts_engine() -> TTSEngine:
    global _engine
    if _engine is None:
        _engine = make_tts_engine()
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
            detail="No TTS engine available (kokoro/piper models missing).",
        )

    try:
        wav_bytes = await engine.synthesize(req.text, req.language)
    except (subprocess.CalledProcessError, RuntimeError) as exc:
        log.error("TTS synthesis failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"TTS synthesis failed: {exc}") from exc

    return Response(content=wav_bytes, media_type="audio/wav")
