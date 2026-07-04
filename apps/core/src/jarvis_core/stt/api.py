"""FastAPI routes for STT: batch POST + WebSocket streaming."""

from __future__ import annotations

import contextlib
import json
import logging

from fastapi import APIRouter, Form, HTTPException, UploadFile, WebSocket
from fastapi import File as FastAPIFile
from starlette.websockets import WebSocketDisconnect

from .audio import TranscodeError, ensure_wav
from .base import STTEngine, Transcription, TranscriptionSegment
from .factory import make_stt_engine

log = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/stt", tags=["stt"])

# Module-level singleton — engine/model is lazy-built on first request.
_engine: STTEngine | None = None


def get_stt_engine() -> STTEngine:
    global _engine
    if _engine is None:
        _engine = make_stt_engine()
    return _engine


# ── batch endpoint ────────────────────────────────────────────────────────────


@router.post("/transcribe", response_model=Transcription)
async def transcribe(
    audio: UploadFile = FastAPIFile(..., description="Audio file (WAV, MP3, …)."),  # noqa: B008
    language: str | None = Form(default=None, description="BCP-47 code; omit to auto-detect."),
) -> Transcription:
    """Transcribe an audio file and return the full result."""
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio file.")
    try:
        audio_bytes = await ensure_wav(audio_bytes)
    except TranscodeError as exc:
        raise HTTPException(status_code=400, detail=f"Could not decode audio: {exc}") from exc
    engine = get_stt_engine()
    return await engine.transcribe(audio_bytes, language=language)


# ── WebSocket streaming endpoint ──────────────────────────────────────────────


@router.websocket("/stream")
async def stt_stream(websocket: WebSocket) -> None:
    """Stream audio for transcription.

    Protocol (client → server):
      - Optional first text message: JSON ``{"language": "es"}`` to pin language.
      - One or more binary messages: raw audio bytes (appended into a buffer).
      - Final text message: ``{"done": true}`` to signal end-of-audio.

    Protocol (server → client):
      - One JSON message per transcription segment as they are yielded.
      - Final text message: ``{"done": true}``.
      - On error: ``{"error": "<message>"}``.
    """
    await websocket.accept()
    engine = get_stt_engine()
    audio_buffer = bytearray()
    language: str | None = None

    try:
        while True:
            data = await websocket.receive()

            if data.get("type") == "websocket.disconnect":
                break

            raw_bytes: bytes | None = data.get("bytes")
            raw_text: str | None = data.get("text")

            if raw_bytes:
                audio_buffer.extend(raw_bytes)
                continue

            if raw_text:
                try:
                    msg = json.loads(raw_text)
                except json.JSONDecodeError:
                    msg_err = json.dumps({"error": "Invalid JSON control message."})
                    await websocket.send_text(msg_err)
                    continue

                if "language" in msg:
                    language = str(msg["language"])
                    continue

                if msg.get("done"):
                    if not audio_buffer:
                        await websocket.send_text(json.dumps({"error": "No audio received."}))
                    else:
                        result = await engine.transcribe(bytes(audio_buffer), language=language)
                        for seg in result.segments:
                            await websocket.send_text(_seg_to_json(seg))
                    await websocket.send_text(json.dumps({"done": True}))
                    break

    except WebSocketDisconnect:
        log.debug("STT WebSocket disconnected.")
    except Exception as exc:
        log.exception("STT WebSocket error: %s", exc)
        with contextlib.suppress(Exception):
            await websocket.send_text(json.dumps({"error": str(exc)}))
    finally:
        with contextlib.suppress(Exception):
            await websocket.close()


def _seg_to_json(seg: TranscriptionSegment) -> str:
    return seg.model_dump_json()
