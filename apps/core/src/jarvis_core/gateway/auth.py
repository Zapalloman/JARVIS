"""Bearer-token auth for gateway endpoints (HTTP and WebSocket)."""

from __future__ import annotations

import logging

from fastapi import HTTPException, WebSocketException
from starlette.requests import HTTPConnection

from .devices import Device, DeviceStore

log = logging.getLogger(__name__)


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token.strip()


async def require_device(conn: HTTPConnection) -> Device:
    """FastAPI dependency: reject the request unless a paired device's token
    is presented.

    Works on both HTTP and WebSocket routes (``HTTPConnection`` is the common
    base). The token comes from ``Authorization: Bearer`` or, for clients
    that can't set WS headers (browsers — the PWA in 4.2), from a ``?token=``
    query parameter. Rejection: 401 on HTTP, close 1008 on WS (before accept,
    so nothing leaks).
    """
    store: DeviceStore = conn.app.state.device_store
    token = _bearer_token(conn.headers.get("authorization"))
    if token is None:
        token = conn.query_params.get("token") or None
    device = store.verify(token) if token else None
    if device is not None:
        return device
    if conn.scope["type"] == "websocket":
        raise WebSocketException(code=1008, reason="Unauthorized")
    raise HTTPException(
        status_code=401,
        detail="Missing or invalid device token. Pair with the Hub first (`jarvis pair`).",
        headers={"WWW-Authenticate": "Bearer"},
    )
