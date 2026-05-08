"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from jarvis_core import __version__, health
from jarvis_core.stt.api import router as stt_router


def create_app() -> FastAPI:
    """Build the FastAPI app."""
    app = FastAPI(
        title="Jarvis Core",
        description="Orchestrator API for the Jarvis assistant.",
        version=__version__,
    )
    app.include_router(health.router)
    app.include_router(stt_router)
    return app


app = create_app()
