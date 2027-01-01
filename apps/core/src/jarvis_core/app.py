"""FastAPI application factory (server mode — the Hub gateway, Phase 4.1).

Every endpoint except ``/healthz`` and ``POST /v1/pair`` requires a paired
device's bearer token (ADR 0007). The orchestrator is built in the lifespan
(best-effort) so remote nodes can chat over ``WS /v1/chat``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from jarvis_core import __version__, health
from jarvis_core.config import REPO_ROOT, get_settings
from jarvis_core.gateway.api import router as gateway_router
from jarvis_core.gateway.auth import require_device
from jarvis_core.gateway.connections_api import router as connections_router
from jarvis_core.gateway.devices import DeviceStore, PairingCodes
from jarvis_core.gateway.media import MediaCache
from jarvis_core.gateway.media import router as media_router
from jarvis_core.gateway.reminders_api import router as reminders_router
from jarvis_core.stt.api import router as stt_router
from jarvis_core.tts.api import router as tts_router

log = logging.getLogger(__name__)


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    app.state.device_store = DeviceStore(settings.data_dir / "devices.json")
    app.state.media_cache = MediaCache()
    app.state.pairing_codes = PairingCodes(
        settings.data_dir / "pairing_code.json",
        ttl_seconds=settings.pairing_ttl_seconds,
    )
    # Tests may pre-inject a fake orchestrator on app.state before startup.
    runtime = None
    if getattr(app.state, "orchestrator", None) is None:
        from jarvis_core.gateway.runtime import build_runtime

        try:
            runtime = await build_runtime()
        except Exception:
            log.exception("gateway runtime build failed — /v1/chat disabled")
        app.state.orchestrator = runtime.orchestrator if runtime else None
    reminder_loop = None
    if runtime is not None:
        # Fire "recuérdame …" reminders while the service runs (not in tests,
        # which inject their own orchestrator).
        from jarvis_core.reminders import conversation as reminders
        from jarvis_core.reminders import scheduler

        remove_notifier = scheduler.register_notifier(scheduler.desktop_notifier)
        reminder_loop = asyncio.create_task(
            scheduler.run(reminders.default_store(), settings.timezone)
        )
    yield
    if reminder_loop is not None:
        reminder_loop.cancel()
        remove_notifier()
    if runtime is not None:
        await runtime.aclose()


def create_app() -> FastAPI:
    """Build the FastAPI app."""
    app = FastAPI(
        title="Jarvis Core",
        description="Orchestrator API for the Jarvis assistant.",
        version=__version__,
        lifespan=_lifespan,
    )
    app.include_router(health.router)
    app.include_router(gateway_router)
    # STT/TTS carry voice audio — paired devices only. require_device works on
    # HTTP and WS routes alike (HTTPConnection), so it covers /v1/stt/stream too.
    app.include_router(stt_router, dependencies=[Depends(require_device)])
    app.include_router(tts_router, dependencies=[Depends(require_device)])
    # Browser-action screenshots (4.2.3) — same paired-device gate as voice.
    app.include_router(media_router, dependencies=[Depends(require_device)])
    # Connections (PWA "Conexiones"): the owner's service list and sign-in status.
    app.include_router(connections_router, dependencies=[Depends(require_device)])
    app.include_router(reminders_router, dependencies=[Depends(require_device)])
    # Mobile PWA (4.2, ADR 0006): static Next.js export served at /app when
    # built (`npm run build` in apps/mobile-pwa). Unauthenticated on purpose —
    # it IS the pairing screen; the gateway is tailnet-only (ADR 0007) and
    # every API call the shell makes still requires a device token.
    pwa_dir = REPO_ROOT / "apps" / "mobile-pwa" / "out"
    if pwa_dir.is_dir():
        app.mount("/app", PwaStaticFiles(directory=pwa_dir, html=True), name="pwa")
    return app


class PwaStaticFiles(StaticFiles):
    """StaticFiles with cache headers so a rebuilt PWA shows up on next load.

    Without Cache-Control, Safari applies heuristic freshness to index.html
    (10 % of its age) and keeps serving an old build for days. Content-hashed
    Next.js assets never change, so they can be cached forever.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if path.startswith("_next/static/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


app = create_app()
