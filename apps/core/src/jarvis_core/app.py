"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from jarvis_core import __version__, health


def create_app() -> FastAPI:
    """Build the FastAPI app. Phase 1.1: only health is wired up."""
    app = FastAPI(
        title="Jarvis Core",
        description="Orchestrator API for the Jarvis assistant.",
        version=__version__,
    )
    app.include_router(health.router)
    return app


app = create_app()
