"""Connections over HTTP for the PWA "Conexiones" screen (paired devices only).

GET    /v1/connections                → catalog + the owner's list (+ live "waiting")
POST   /v1/connections                → add {service, label, base_url}
DELETE /v1/connections/{id}           → remove
POST   /v1/connections/{id}/check     → check one session now (background tab)
POST   /v1/connections/{id}/sign-in   → open the sign-in page in BrowserOS on the Hub
                                        and wait for the owner in the background

Checks and sign-ins open their own tabs in the Hub's BrowserOS (tab opening is
serialised in jarvis_core.connections.browser). Jarvis only reads
URLs/snapshots; the owner signs in.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from jarvis_core.config import get_settings
from jarvis_core.connections import browser as conn_browser
from jarvis_core.connections.catalog import CATALOG, CUSTOM
from jarvis_core.connections.store import Connection, ConnectionStore

log = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/connections", tags=["connections"])


class AddRequest(BaseModel):
    service: str = Field(min_length=1, max_length=40)
    label: str = Field(default="", max_length=60)
    base_url: str = Field(default="", max_length=300)


class _State:
    def __init__(self, store: ConnectionStore) -> None:
        self.store = store
        self.waiting: dict[str, asyncio.Task[None]] = {}


def _state(request: Request) -> _State:
    state: _State | None = getattr(request.app.state, "connections", None)
    if state is None:
        state = _State(ConnectionStore(get_settings().data_dir / "connections.json"))
        request.app.state.connections = state
    return state


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _view(c: Connection, waiting: bool) -> dict[str, Any]:
    home, _ = c.template_urls
    return {
        "id": c.id,
        "service": c.service,
        "label": c.label,
        "host": _host(home),
        "status": "waiting" if waiting else c.status,
        "checked_at": c.checked_at,
    }


def _find(state: _State, connection_id: str) -> Connection:
    found = next((c for c in state.store.load() if c.id == connection_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail="Unknown connection.")
    return found


@router.get("")
async def list_connections(request: Request) -> dict[str, Any]:
    state = _state(request)
    catalog = [
        {
            "id": t.id,
            "name": t.name,
            "category": t.category,
            "needs_base_url": t.needs_base_url,
            "host": "" if t.needs_base_url else _host(t.urls()[0]),
        }
        for t in (*CATALOG, CUSTOM)
    ]
    connections = [
        _view(c, c.id in state.waiting and not state.waiting[c.id].done())
        for c in state.store.load()
    ]
    return {"catalog": catalog, "connections": connections}


@router.post("", status_code=201)
async def add_connection(req: AddRequest, request: Request) -> dict[str, Any]:
    state = _state(request)
    try:
        connection = state.store.add(req.service, req.label, req.base_url.strip())
    except KeyError as exc:
        raise HTTPException(status_code=422, detail="Unknown service.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _view(connection, False)


@router.delete("/{connection_id}", status_code=204)
async def remove_connection(connection_id: str, request: Request) -> None:
    state = _state(request)
    task = state.waiting.pop(connection_id, None)
    if task is not None:
        task.cancel()
    if not state.store.remove(connection_id):
        raise HTTPException(status_code=404, detail="Unknown connection.")


@router.post("/{connection_id}/check")
async def check_connection(connection_id: str, request: Request) -> dict[str, Any]:
    state = _state(request)
    connection = _find(state, connection_id)
    try:
        status = await conn_browser.check(connection)
    except Exception:
        log.exception("connection check failed")
        status = "unknown"
    state.store.update_status(connection_id, status)
    return _view(_find(state, connection_id), False)


@router.post("/{connection_id}/sign-in", status_code=202)
async def sign_in(connection_id: str, request: Request) -> dict[str, Any]:
    state = _state(request)
    connection = _find(state, connection_id)
    running = state.waiting.get(connection_id)
    if running is None or running.done():

        async def _run() -> None:
            try:
                status = await conn_browser.guide_sign_in(connection)
            except Exception:
                log.exception("guided sign-in failed")
                status = "unknown"
            state.store.update_status(connection_id, status)

        state.waiting[connection_id] = asyncio.create_task(_run())
    return _view(connection, True)
