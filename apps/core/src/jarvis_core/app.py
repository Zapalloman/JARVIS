"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from jarvis_core import __version__, health
from jarvis_core.stt.api import router as stt_router
from jarvis_core.tts.api import router as tts_router


def create_app() -> FastAPI:
    """Build the FastAPI app."""
    app = FastAPI(
        title="Jarvis Core",
        description="Orchestrator API for the Jarvis assistant.",
        version=__version__,
    )
    app.include_router(health.router)
    app.include_router(stt_router)
    app.include_router(tts_router)
    return app


app = create_app()
