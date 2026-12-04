"""Guided sign-ins running in the background, shared by the PWA API and chat.

A sign-in opens the service's page in the Hub's BrowserOS and waits for the
owner (``browser.guide_sign_in``); its result is saved to the owner's list.
Whichever surface started it, the other one sees it as "waiting".
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from jarvis_core.config import get_settings
from jarvis_core.connections import browser as conn_browser
from jarvis_core.connections.store import Connection, ConnectionStore

log = logging.getLogger(__name__)

_waiting: dict[tuple[Path, str], asyncio.Task[None]] = {}


def default_store() -> ConnectionStore:
    return ConnectionStore(get_settings().data_dir / "connections.json")


def is_waiting(store: ConnectionStore, connection_id: str) -> bool:
    task = _waiting.get((store.path, connection_id))
    return task is not None and not task.done()


def start_sign_in(store: ConnectionStore, connection: Connection) -> bool:
    """Start a guided sign-in unless one is already waiting. True when started now."""
    if is_waiting(store, connection.id):
        return False

    async def _run() -> None:
        try:
            status = await conn_browser.guide_sign_in(connection)
        except Exception:
            log.exception("guided sign-in failed")
            status = "unknown"
        store.update_status(connection.id, status)

    _waiting[(store.path, connection.id)] = asyncio.create_task(_run())
    return True


def cancel(store: ConnectionStore, connection_id: str) -> None:
    task = _waiting.pop((store.path, connection_id), None)
    if task is not None:
        task.cancel()
